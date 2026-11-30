import logging
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from airflow.exceptions import AirflowFailException
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.sdk import dag, get_current_context, task

from sales_etl import steps

log = logging.getLogger(__name__)

# Définie par la variable AIRFLOW_CONN_SALES_DB dans docker-compose.yml.
SALES_CONN_ID = "sales_db"
INCOMING_DIR = os.environ.get("SALES_INCOMING_DIR", "/opt/airflow/data/incoming")


@contextmanager
def sales_connection():
    conn = PostgresHook(postgres_conn_id=SALES_CONN_ID).get_conn()
    try:
        yield conn
    finally:
        conn.close()


def current_run_id():
    return get_current_context()["run_id"]


def report_failure(context):
    """Appelé quand une tâche échoue définitivement, après ses reprises."""
    run_id = context["run_id"]
    task_id = context["task_instance"].task_id
    message = str(context.get("exception") or "erreur non précisée")
    log.error(
        "INCIDENT pipeline des ventes | exécution=%s | tâche=%s | %s",
        run_id,
        task_id,
        message,
    )
    try:
        with sales_connection() as conn:
            steps.record_failure(conn, run_id, task_id, message)
    except Exception:
        # La base peut être la cause de la panne : l'incident reste dans les logs.
        log.exception("Impossible d'enregistrer l'incident en base")


@dag(
    dag_id="sales_pipeline",
    description="Ventes des magasins : contrôle, chargement et agrégats",
    # Cadence de démonstration. En production : une fois par jour.
    schedule="*/10 * * * *",
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    # Indispensable : les exécutions se partagent le même dossier d'arrivée.
    max_active_runs=1,
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=1),
        "execution_timeout": timedelta(minutes=10),
        "on_failure_callback": report_failure,
    },
    tags=["ventes"],
)
def sales_pipeline():
    @task
    def detect_files():
        with sales_connection() as conn:
            count = steps.detect_files(conn, current_run_id(), INCOMING_DIR)
        log.info("%s nouveau(x) fichier(s) à traiter", count)

    @task
    def load_staging():
        # AirflowFailException : échec sans reprise, car rejouer le même
        # contenu donnerait le même résultat.
        try:
            with sales_connection() as conn:
                count = steps.load_staging(conn, current_run_id(), INCOMING_DIR)
        except steps.InvalidFileError as error:
            raise AirflowFailException(str(error)) from error
        log.info("%s ligne(s) chargée(s) en zone tampon", count)

    @task
    def clean_transform():
        with sales_connection() as conn:
            counts = steps.clean_transform(conn, current_run_id())
        log.info(
            "Lignes lues : %(read)s | valides : %(valid)s | rejetées : %(rejected)s",
            counts,
        )

    @task
    def quality_check():
        try:
            with sales_connection() as conn:
                count = steps.check_quality(conn, current_run_id())
        except steps.DataQualityError as error:
            raise AirflowFailException(str(error)) from error
        log.info("%s fichier(s) conforme(s)", count)

    @task
    def load_sales():
        with sales_connection() as conn:
            dates = steps.load_sales(conn, current_run_id())
        log.info("Dates à recalculer : %s", dates or "aucune")
        return dates

    @task
    def aggregate_by_store(dates):
        with sales_connection() as conn:
            count = steps.aggregate_by_store(conn, current_run_id(), dates)
        log.info("%s agrégat(s) par magasin", count)

    @task
    def aggregate_by_product(dates):
        with sales_connection() as conn:
            count = steps.aggregate_by_product(conn, current_run_id(), dates)
        log.info("%s agrégat(s) par produit", count)

    @task
    def finalize_run():
        with sales_connection() as conn:
            steps.finalize_run(conn, current_run_id())

    dates = load_sales()
    detect_files() >> load_staging() >> clean_transform() >> quality_check() >> dates
    [aggregate_by_store(dates), aggregate_by_product(dates)] >> finalize_run()


sales_pipeline()
