-- Schéma de la base métier "sales".
\set ON_ERROR_STOP on
\connect sales

BEGIN;

CREATE SCHEMA ref;      -- référentiels
CREATE SCHEMA staging;  -- zone tampon
CREATE SCHEMA core;     -- ventes validées et rejets
CREATE SCHEMA mart;     -- agrégats exposés par l'API
CREATE SCHEMA ops;      -- suivi des exécutions et des fichiers

-- ---------------------------------------------------------------------------
-- Référentiel
-- ---------------------------------------------------------------------------

CREATE TABLE ref.stores (
    store_id text PRIMARY KEY,
    name     text NOT NULL
);

-- Doit rester identique à STORE_IDS dans data/generate_sales.py.
INSERT INTO ref.stores (store_id, name) VALUES
    ('S001', 'Magasin 01'),
    ('S002', 'Magasin 02'),
    ('S003', 'Magasin 03'),
    ('S004', 'Magasin 04'),
    ('S005', 'Magasin 05'),
    ('S006', 'Magasin 06'),
    ('S007', 'Magasin 07'),
    ('S008', 'Magasin 08'),
    ('S009', 'Magasin 09'),
    ('S010', 'Magasin 10');

-- ---------------------------------------------------------------------------
-- Suivi des exécutions et des fichiers
-- ---------------------------------------------------------------------------

CREATE TABLE ops.pipeline_runs (
    run_id        text        PRIMARY KEY,  -- identifiant d'exécution Airflow
    status        text        NOT NULL DEFAULT 'running'
                  CHECK (status IN ('running', 'success', 'failed')),
    started_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz,
    files_count   integer     NOT NULL DEFAULT 0 CHECK (files_count >= 0),
    rows_read     integer     NOT NULL DEFAULT 0 CHECK (rows_read >= 0),
    rows_valid    integer     NOT NULL DEFAULT 0 CHECK (rows_valid >= 0),
    rows_rejected integer     NOT NULL DEFAULT 0 CHECK (rows_rejected >= 0),
    rows_loaded   integer     NOT NULL DEFAULT 0 CHECK (rows_loaded >= 0),
    error_task    text,
    error_message text
);

-- L'empreinte permet de traiter à nouveau un fichier de même nom dont le
-- contenu a changé.
CREATE TABLE ops.ingested_files (
    file_name       text        NOT NULL,
    checksum_sha256 text        NOT NULL,
    status          text        NOT NULL DEFAULT 'processing'
                    CHECK (status IN ('processing', 'loaded', 'rejected')),
    run_id          text        NOT NULL REFERENCES ops.pipeline_runs (run_id),
    detected_at     timestamptz NOT NULL DEFAULT now(),
    processed_at    timestamptz,
    PRIMARY KEY (file_name, checksum_sha256)
);

-- ---------------------------------------------------------------------------
-- Zone tampon
-- ---------------------------------------------------------------------------

-- Tout est en texte et sans contrainte : une valeur invalide doit pouvoir être
-- chargée pour être ensuite rejetée avec son motif.
CREATE TABLE staging.sales_raw (
    run_id      text    NOT NULL,
    source_file text    NOT NULL,
    source_line integer NOT NULL,  -- numéro de ligne dans le CSV, en-tête = 1
    ticket_id   text,
    line_no     text,
    store_id    text,
    sold_at     text,
    product_id  text,
    quantity    text,
    unit_price  text
);

-- Données typées. Volontairement sans contrainte métier ni clé unique : c'est
-- la tâche quality_check qui doit détecter les doublons et les valeurs hors
-- plage avant publication.
CREATE TABLE staging.sales_clean (
    run_id      text    NOT NULL,
    source_file text    NOT NULL,
    source_line integer NOT NULL,
    ticket_id   text,
    line_no     integer,
    store_id    text,
    sold_at     timestamp,
    product_id  text,
    quantity    integer,
    unit_price  numeric(12, 2)
);

-- ---------------------------------------------------------------------------
-- Ventes validées et rejets
-- ---------------------------------------------------------------------------

-- Les contraintes constituent un dernier filet de sécurité après quality_check.
-- La règle "date non future" dépend de l'heure courante : elle reste dans le
-- pipeline.
CREATE TABLE core.sales (
    store_id    text           NOT NULL REFERENCES ref.stores (store_id),
    ticket_id   text           NOT NULL CHECK (ticket_id <> ''),
    line_no     integer        NOT NULL CHECK (line_no >= 1),
    sold_at     timestamp      NOT NULL,  -- heure locale du magasin
    sale_date   date           GENERATED ALWAYS AS (sold_at::date) STORED,
    product_id  text           NOT NULL CHECK (product_id <> ''),
    quantity    integer        NOT NULL CHECK (quantity BETWEEN 1 AND 100),
    unit_price  numeric(10, 2) NOT NULL CHECK (unit_price > 0 AND unit_price <= 10000),
    source_file text           NOT NULL,
    run_id      text           NOT NULL,
    loaded_at   timestamptz    NOT NULL DEFAULT now(),
    PRIMARY KEY (store_id, ticket_id, line_no)
);

-- L'index (sale_date, store_id) n'est volontairement pas créé ici : son effet
-- doit être mesuré avant et après (optimisation).

CREATE TABLE core.sales_rejects (
    reject_id   bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id      text        NOT NULL,
    source_file text        NOT NULL,
    source_line integer     NOT NULL,
    reason      text        NOT NULL,
    ticket_id   text,
    line_no     text,
    store_id    text,
    sold_at     text,
    product_id  text,
    quantity    text,
    unit_price  text,
    rejected_at timestamptz NOT NULL DEFAULT now(),
    -- Une reprise de la même exécution ne doit pas dupliquer les rejets.
    UNIQUE (run_id, source_file, source_line)
);

-- ---------------------------------------------------------------------------
-- Agrégats
-- ---------------------------------------------------------------------------

CREATE TABLE mart.daily_store_revenue (
    sale_date     date           NOT NULL,
    store_id      text           NOT NULL REFERENCES ref.stores (store_id),
    revenue       numeric(14, 2) NOT NULL,
    items_sold    bigint         NOT NULL,
    tickets_count integer        NOT NULL,
    run_id        text           NOT NULL,
    updated_at    timestamptz    NOT NULL DEFAULT now(),
    PRIMARY KEY (sale_date, store_id)
);

CREATE TABLE mart.daily_product_revenue (
    sale_date  date           NOT NULL,
    product_id text           NOT NULL,
    revenue    numeric(14, 2) NOT NULL,
    items_sold bigint         NOT NULL,
    run_id     text           NOT NULL,
    updated_at timestamptz    NOT NULL DEFAULT now(),
    PRIMARY KEY (sale_date, product_id)
);

COMMIT;
