import csv
import hashlib
import io
from pathlib import Path

from sales_etl import rules


class InvalidFileError(Exception):
    pass


class DataQualityError(Exception):
    pass


def _checksum(content):
    return hashlib.sha256(content).hexdigest()


def _pending_files(cur, run_id):
    cur.execute(
        "SELECT file_name, checksum_sha256 FROM ops.ingested_files "
        "WHERE run_id = %s AND status = 'processing' ORDER BY file_name",
        (run_id,),
    )
    return dict(cur.fetchall())


def _copy_rows(cur, table, columns, rows):
    # Avec COPY au format CSV, None et la chaîne vide deviennent NULL.
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    buffer.seek(0)
    cur.copy_expert(
        f"COPY {table} ({', '.join(columns)}) FROM STDIN WITH (FORMAT csv)", buffer
    )


def _reject_files(cur, run_id, file_names):
    cur.execute(
        "UPDATE ops.ingested_files SET status = 'rejected', processed_at = now() "
        "WHERE run_id = %s AND file_name = ANY(%s)",
        (run_id, list(file_names)),
    )


def _parse_file(content):
    text = content.decode("utf-8")  # UnicodeDecodeError hérite de ValueError
    if "\x00" in text:
        raise ValueError("caractère nul dans le fichier")
    try:
        lines = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error as error:
        raise ValueError(f"CSV mal formé : {error}") from error

    if not lines or tuple(lines[0]) != rules.COLUMNS:
        raise ValueError("en-tête inattendu")
    if len(lines) == 1:
        raise ValueError("aucune ligne de données")
    for number, values in enumerate(lines[1:], start=2):
        if len(values) != len(rules.COLUMNS):
            raise ValueError(f"nombre de colonnes incorrect à la ligne {number}")
    return lines[1:]


def detect_files(conn, run_id, incoming_dir):
    incoming = Path(incoming_dir)
    if not incoming.is_dir():
        raise FileNotFoundError(f"Dossier d'arrivée introuvable : {incoming}")
    found = {
        path.name: _checksum(path.read_bytes())
        for path in sorted(incoming.glob("*.csv"))
    }

    with conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ops.pipeline_runs (run_id) VALUES (%s)
            ON CONFLICT (run_id) DO UPDATE SET
                status = 'running', started_at = now(), finished_at = NULL,
                files_count = 0, rows_read = 0, rows_valid = 0,
                rows_rejected = 0, rows_loaded = 0,
                error_task = NULL, error_message = NULL
            """,
            (run_id,),
        )
        # Avec une seule exécution active à la fois, toute autre exécution
        # encore "running" a été interrompue.
        cur.execute(
            """
            UPDATE ops.pipeline_runs
            SET status = 'failed', finished_at = now(),
                error_message = coalesce(error_message, 'exécution interrompue')
            WHERE status = 'running' AND run_id <> %s
            """,
            (run_id,),
        )
        # Les fichiers restés "processing" après un échec technique sont repris.
        cur.execute("DELETE FROM ops.ingested_files WHERE status = 'processing'")

        # Un couple (nom, empreinte) déjà chargé ou refusé est ignoré.
        for file_name, checksum in found.items():
            cur.execute(
                """
                INSERT INTO ops.ingested_files (file_name, checksum_sha256, run_id)
                VALUES (%s, %s, %s)
                ON CONFLICT (file_name, checksum_sha256) DO NOTHING
                """,
                (file_name, checksum, run_id),
            )

        count = len(_pending_files(cur, run_id))
        cur.execute(
            "UPDATE ops.pipeline_runs SET files_count = %s WHERE run_id = %s",
            (count, run_id),
        )
    return count


def load_staging(conn, run_id, incoming_dir):
    with conn, conn.cursor() as cur:
        pending = _pending_files(cur, run_id)

    rows, invalid = [], {}
    for file_name, expected_checksum in pending.items():
        content = (Path(incoming_dir) / file_name).read_bytes()
        if _checksum(content) != expected_checksum:
            # L'exécution suivante traitera la nouvelle version.
            raise RuntimeError(f"{file_name} a été modifié pendant le traitement")
        try:
            lines = _parse_file(content)
        except ValueError as error:
            invalid[file_name] = str(error)
            continue
        rows.extend(
            (run_id, file_name, number, *values)
            for number, values in enumerate(lines, start=2)
        )

    if invalid:
        # Refus enregistré avant l'exception, pour ne pas bloquer les
        # exécutions suivantes sur le même fichier.
        with conn, conn.cursor() as cur:
            _reject_files(cur, run_id, invalid)
        details = " ; ".join(f"{name} : {reason}" for name, reason in invalid.items())
        raise InvalidFileError(f"Fichier(s) refusé(s) : {details}")

    with conn, conn.cursor() as cur:
        cur.execute("DELETE FROM staging.sales_raw WHERE run_id = %s", (run_id,))
        _copy_rows(
            cur,
            "staging.sales_raw",
            ("run_id", "source_file", "source_line", *rules.COLUMNS),
            rows,
        )
    return len(rows)


def clean_transform(conn, run_id):
    columns = ", ".join(rules.COLUMNS)
    with conn, conn.cursor() as cur:
        cur.execute("SELECT store_id FROM ref.stores")
        known_stores = {row[0] for row in cur.fetchall()}

        cur.execute(
            f"SELECT source_file, source_line, {columns} FROM staging.sales_raw "
            "WHERE run_id = %s ORDER BY source_file, source_line",
            (run_id,),
        )
        raw_rows = cur.fetchall()
        valid, rejects = rules.split_rows(raw_rows, known_stores, rules.store_now())

        cur.execute("DELETE FROM staging.sales_clean WHERE run_id = %s", (run_id,))
        cur.execute("DELETE FROM core.sales_rejects WHERE run_id = %s", (run_id,))
        _copy_rows(
            cur,
            "staging.sales_clean",
            ("run_id", "source_file", "source_line", *rules.COLUMNS),
            ((run_id, *row) for row in valid),
        )
        _copy_rows(
            cur,
            "core.sales_rejects",
            ("run_id", "source_file", "source_line", "reason", *rules.COLUMNS),
            ((run_id, *row) for row in rejects),
        )

        # Les compteurs sont enregistrés avant le contrôle de qualité, pour
        # rester visibles même si celui-ci échoue.
        cur.execute(
            "UPDATE ops.pipeline_runs SET rows_read = %s, rows_valid = %s, "
            "rows_rejected = %s WHERE run_id = %s",
            (len(raw_rows), len(valid), len(rejects), run_id),
        )
    return {"read": len(raw_rows), "valid": len(valid), "rejected": len(rejects)}


def check_quality(conn, run_id):
    # Le taux est contrôlé par fichier, pour qu'un fichier corrompu ne soit pas
    # dilué. Seuls les fautifs sont refusés : les fichiers sains sont repris par
    # l'exécution suivante.
    problems = {}
    with conn, conn.cursor() as cur:
        file_names = list(_pending_files(cur, run_id))

        cur.execute(
            "SELECT source_file, count(*) FROM staging.sales_raw "
            "WHERE run_id = %s GROUP BY source_file",
            (run_id,),
        )
        read = dict(cur.fetchall())
        cur.execute(
            "SELECT source_file, count(*) FROM core.sales_rejects "
            "WHERE run_id = %s GROUP BY source_file",
            (run_id,),
        )
        rejected = dict(cur.fetchall())

        for name in file_names:
            if not read.get(name):
                problems[name] = "aucune ligne chargée"
                continue
            rate = rejected.get(name, 0) / read[name]
            if rate > rules.MAX_REJECT_RATE:
                problems[name] = f"taux de rejet de {rate:.2%}"

        cur.execute(
            """
            SELECT DISTINCT source_file FROM staging.sales_clean
            WHERE run_id = %(run_id)s AND source_file = ANY(%(files)s)
              AND (store_id, ticket_id, line_no) IN (
                  SELECT store_id, ticket_id, line_no FROM staging.sales_clean
                  WHERE run_id = %(run_id)s AND source_file = ANY(%(files)s)
                  GROUP BY store_id, ticket_id, line_no
                  HAVING count(*) > 1)
            """,
            {"run_id": run_id, "files": file_names},
        )
        for (name,) in cur.fetchall():
            problems.setdefault(name, "doublons après nettoyage")

        cur.execute(
            """
            SELECT DISTINCT c.source_file FROM staging.sales_clean c
            WHERE c.run_id = %(run_id)s AND c.source_file = ANY(%(files)s)
              AND (c.ticket_id IS NULL OR c.line_no IS NULL OR c.store_id IS NULL
                   OR c.sold_at IS NULL OR c.product_id IS NULL
                   OR c.quantity IS NULL OR c.unit_price IS NULL
                   OR c.line_no < 1
                   OR c.quantity NOT BETWEEN %(min_quantity)s AND %(max_quantity)s
                   OR c.unit_price <= 0 OR c.unit_price > %(max_price)s
                   OR c.sold_at > %(now)s
                   OR NOT EXISTS (SELECT 1 FROM ref.stores s
                                  WHERE s.store_id = c.store_id))
            """,
            {
                "run_id": run_id,
                "files": file_names,
                "min_quantity": rules.MIN_QUANTITY,
                "max_quantity": rules.MAX_QUANTITY,
                "max_price": rules.MAX_UNIT_PRICE,
                "now": rules.store_now(),
            },
        )
        for (name,) in cur.fetchall():
            problems.setdefault(name, "valeurs manquantes ou hors plage après nettoyage")

        if problems:
            _reject_files(cur, run_id, problems)

    # Levée après la transaction, pour que le refus des fichiers soit conservé.
    if problems:
        details = " ; ".join(f"{n} : {r}" for n, r in sorted(problems.items()))
        raise DataQualityError(f"{len(problems)} fichier(s) non conforme(s) : {details}")
    return len(file_names)


def load_sales(conn, run_id):
    columns = ", ".join(rules.COLUMNS)
    with conn, conn.cursor() as cur:
        file_names = list(_pending_files(cur, run_id))

        # Une nouvelle version d'un fichier remplace entièrement l'ancienne.
        cur.execute(
            "DELETE FROM core.sales WHERE source_file = ANY(%s) RETURNING sale_date",
            (file_names,),
        )
        dates = {row[0] for row in cur.fetchall()}

        cur.execute(
            f"""
            INSERT INTO core.sales ({columns}, source_file, run_id)
            SELECT {columns}, source_file, run_id FROM staging.sales_clean
            WHERE run_id = %s AND source_file = ANY(%s)
            ON CONFLICT (store_id, ticket_id, line_no) DO UPDATE SET
                sold_at = EXCLUDED.sold_at, product_id = EXCLUDED.product_id,
                quantity = EXCLUDED.quantity, unit_price = EXCLUDED.unit_price,
                source_file = EXCLUDED.source_file, run_id = EXCLUDED.run_id,
                loaded_at = now()
            RETURNING sale_date
            """,
            (run_id, file_names),
        )
        inserted = cur.fetchall()
        dates.update(row[0] for row in inserted)

        cur.execute(
            "UPDATE ops.pipeline_runs SET rows_loaded = %s WHERE run_id = %s",
            (len(inserted), run_id),
        )
    return sorted(day.isoformat() for day in dates)


def aggregate_by_store(conn, run_id, dates):
    with conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM mart.daily_store_revenue WHERE sale_date = ANY(%s::date[])",
            (dates,),
        )
        cur.execute(
            """
            INSERT INTO mart.daily_store_revenue
                (sale_date, store_id, revenue, items_sold, tickets_count, run_id)
            SELECT sale_date, store_id, sum(quantity * unit_price), sum(quantity),
                   count(DISTINCT ticket_id), %s
            FROM core.sales
            WHERE sale_date = ANY(%s::date[])
            GROUP BY sale_date, store_id
            """,
            (run_id, dates),
        )
        return cur.rowcount


def aggregate_by_product(conn, run_id, dates):
    with conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM mart.daily_product_revenue WHERE sale_date = ANY(%s::date[])",
            (dates,),
        )
        cur.execute(
            """
            INSERT INTO mart.daily_product_revenue
                (sale_date, product_id, revenue, items_sold, run_id)
            SELECT sale_date, product_id, sum(quantity * unit_price), sum(quantity), %s
            FROM core.sales
            WHERE sale_date = ANY(%s::date[])
            GROUP BY sale_date, product_id
            """,
            (run_id, dates),
        )
        return cur.rowcount


def finalize_run(conn, run_id):
    with conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE ops.ingested_files SET status = 'loaded', processed_at = now() "
            "WHERE run_id = %s AND status = 'processing'",
            (run_id,),
        )
        cur.execute(
            "UPDATE ops.pipeline_runs SET status = 'success', finished_at = now(), "
            "error_task = NULL, error_message = NULL WHERE run_id = %s",
            (run_id,),
        )


def record_failure(conn, run_id, task_id, message):
    with conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ops.pipeline_runs
                (run_id, status, finished_at, error_task, error_message)
            VALUES (%s, 'failed', now(), %s, %s)
            ON CONFLICT (run_id) DO UPDATE SET
                status = 'failed', finished_at = now(),
                error_task = EXCLUDED.error_task,
                error_message = EXCLUDED.error_message
            """,
            (run_id, task_id, message[:2000]),
        )
