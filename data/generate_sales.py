#!/usr/bin/env python3
"""Générateur de ventes fictives pour un réseau de magasins.

Produit un fichier CSV par magasin et par jour, avec des anomalies injectées
volontairement. Aucune donnée personnelle n'est générée.

Exemples (depuis la racine du projet) :
    python3 data/generate_sales.py                       # 7 jours, profil normal
    python3 data/generate_sales.py --days 1 --profile corrupted

À paramètres identiques (dont --end-date et --seed), les fichiers produits sont
identiques. Un fichier existant de même nom est remplacé.
"""

import argparse
import csv
import random
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path

COLUMNS = [
    "ticket_id",
    "line_no",
    "store_id",
    "sold_at",
    "product_id",
    "quantity",
    "unit_price",
]

# Doit rester identique au contenu de ref.stores (database/init/02_sales_schema.sql).
STORE_IDS = [f"S{number:03d}" for number in range(1, 11)]
UNKNOWN_STORE_ID = "S999"

PRODUCT_COUNT = 200
CATALOG_SEED = "catalog"  # indépendant de --seed : les prix restent stables

# Part de lignes invalides dans chaque fichier.
PROFILES = {
    "normal": 0.015,
    "corrupted": 0.20,
}

ANOMALIES = [
    "missing_value",
    "duplicate",
    "out_of_range",
    "unknown_store",
    "future_date",
]

OPENING_HOUR = 8
CLOSING_HOUR = 21
MAX_LINES_PER_TICKET = 6


def build_catalog():
    """Retourne le catalogue fictif : {product_id: prix unitaire}."""
    rng = random.Random(CATALOG_SEED)
    return {
        f"P{number:04d}": f"{rng.randint(50, 15000) / 100:.2f}"
        for number in range(1, PRODUCT_COUNT + 1)
    }


def build_valid_rows(rng, catalog, store_id, day, count):
    """Construit exactement `count` lignes valides, regroupées en tickets."""
    ticket_sizes = []
    remaining = count
    while remaining > 0:
        size = min(rng.randint(1, MAX_LINES_PER_TICKET), remaining)
        ticket_sizes.append(size)
        remaining -= size

    opening = datetime.combine(day, time(OPENING_HOUR))
    open_seconds = (CLOSING_HOUR - OPENING_HOUR) * 3600
    sale_times = sorted(rng.randrange(open_seconds) for _ in ticket_sizes)

    product_ids = list(catalog)
    rows = []
    for ticket_number, (size, offset) in enumerate(zip(ticket_sizes, sale_times), 1):
        ticket_id = f"T-{store_id}-{day:%Y%m%d}-{ticket_number:05d}"
        sold_at = (opening + timedelta(seconds=offset)).strftime("%Y-%m-%d %H:%M:%S")
        for line_no in range(1, size + 1):
            product_id = rng.choice(product_ids)
            rows.append(
                {
                    "ticket_id": ticket_id,
                    "line_no": str(line_no),
                    "store_id": store_id,
                    "sold_at": sold_at,
                    "product_id": product_id,
                    "quantity": str(rng.choices([1, 2, 3, 4, 5], [60, 20, 10, 6, 4])[0]),
                    "unit_price": catalog[product_id],
                }
            )
    return rows


def corrupt_row(rng, row, anomaly):
    """Rend une ligne invalide en violant une règle du cadrage."""
    if anomaly == "missing_value":
        row[rng.choice(COLUMNS)] = ""
    elif anomaly == "out_of_range":
        column, value = rng.choice(
            [
                ("quantity", "0"),
                ("quantity", "-3"),
                ("quantity", "500"),
                ("unit_price", "0.00"),
                ("unit_price", "-9.99"),
                ("unit_price", "25000.00"),
            ]
        )
        row[column] = value
    elif anomaly == "unknown_store":
        row["store_id"] = UNKNOWN_STORE_ID
    elif anomaly == "future_date":
        sold_at = datetime.strptime(row["sold_at"], "%Y-%m-%d %H:%M:%S")
        row["sold_at"] = (sold_at + timedelta(days=3650)).strftime("%Y-%m-%d %H:%M:%S")
    else:
        raise ValueError(f"Anomalie inconnue : {anomaly}")


def build_file_rows(rng, catalog, store_id, day, total, rate):
    """Retourne (lignes, compteur d'anomalies) pour un fichier de `total` lignes.

    Chaque anomalie produit exactement une ligne à rejeter. Pour un doublon,
    c'est la copie : l'original reste valide.
    """
    invalid_count = round(total * rate)
    anomalies = [ANOMALIES[i % len(ANOMALIES)] for i in range(invalid_count)]
    duplicate_count = anomalies.count("duplicate")

    rows = build_valid_rows(rng, catalog, store_id, day, total - duplicate_count)

    # Des lignes toutes distinctes : une ligne ne cumule jamais deux anomalies.
    targets = rng.sample(range(len(rows)), invalid_count)
    duplicate_sources = []
    for index, anomaly in zip(targets, anomalies):
        if anomaly == "duplicate":
            duplicate_sources.append(index)
        else:
            corrupt_row(rng, rows[index], anomaly)

    # Insertion en partant de la fin pour ne pas décaler les index restants.
    # La copie est toujours placée après son original.
    for index in sorted(duplicate_sources, reverse=True):
        copy = dict(rows[index])
        rows.insert(rng.randint(index + 1, len(rows)), copy)

    return rows, Counter(anomalies)


def write_csv(path, rows):
    """Écrit le fichier puis le renomme, pour qu'il n'apparaisse que complet."""
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("la valeur doit être supérieure ou égale à 1")
    return number


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Génère des ventes fictives en CSV.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "incoming",
        help="dossier de sortie (défaut : data/incoming)",
    )
    parser.add_argument("--days", type=positive_int, default=7, help="nombre de jours (défaut : 7)")
    parser.add_argument(
        "--end-date",
        type=date.fromisoformat,
        default=date.today() - timedelta(days=1),
        help="dernier jour généré, AAAA-MM-JJ (défaut : hier)",
    )
    parser.add_argument(
        "--lines-per-file",
        type=positive_int,
        default=1000,
        help="lignes par fichier, anomalies comprises (défaut : 1000)",
    )
    parser.add_argument("--profile", choices=PROFILES, default="normal")
    parser.add_argument("--seed", type=int, default=42, help="graine aléatoire (défaut : 42)")
    args = parser.parse_args(argv)

    # Les ventes du jour pourraient être postérieures à l'heure du traitement.
    if args.end_date >= date.today():
        parser.error("--end-date doit être antérieure à aujourd'hui")
    return args


def main(argv=None):
    args = parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    catalog = build_catalog()
    rate = PROFILES[args.profile]
    anomaly_totals = Counter()
    file_count = 0

    for day_offset in range(args.days - 1, -1, -1):
        day = args.end_date - timedelta(days=day_offset)
        for store_id in STORE_IDS:
            # Une graine par fichier : un jour donné ne dépend pas de --days.
            rng = random.Random(f"{args.seed}:{args.profile}:{store_id}:{day.isoformat()}")
            rows, anomalies = build_file_rows(
                rng, catalog, store_id, day, args.lines_per_file, rate
            )
            write_csv(args.output_dir / f"sales_{store_id}_{day.isoformat()}.csv", rows)
            anomaly_totals.update(anomalies)
            file_count += 1

    total_rows = file_count * args.lines_per_file
    invalid_rows = sum(anomaly_totals.values())
    print(f"Dossier            : {args.output_dir}")
    print(f"Profil             : {args.profile} (graine {args.seed})")
    print(f"Fichiers           : {file_count}")
    print(f"Lignes             : {total_rows}")
    print(f"Lignes valides     : {total_rows - invalid_rows}")
    print(f"Lignes à rejeter   : {invalid_rows} ({invalid_rows / total_rows:.2%})")
    for anomaly in ANOMALIES:
        print(f"  - {anomaly:<15}: {anomaly_totals[anomaly]}")


if __name__ == "__main__":
    main()
