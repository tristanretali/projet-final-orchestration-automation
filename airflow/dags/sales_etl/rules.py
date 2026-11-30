import re
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

COLUMNS = (
    "ticket_id",
    "line_no",
    "store_id",
    "sold_at",
    "product_id",
    "quantity",
    "unit_price",
)

MAX_REJECT_RATE = 0.05

MIN_QUANTITY = 1
MAX_QUANTITY = 100
MAX_UNIT_PRICE = Decimal("10000")

# sold_at est exprimé en heure locale des magasins, alors que les conteneurs
# sont en UTC.
STORE_TIMEZONE = ZoneInfo("Europe/Paris")

INTEGER_PATTERN = re.compile(r"-?[0-9]{1,9}")
PRICE_PATTERN = re.compile(r"-?[0-9]{1,9}(\.[0-9]{1,2})?")
SOLD_AT_FORMAT = "%Y-%m-%d %H:%M:%S"


def store_now():
    return datetime.now(STORE_TIMEZONE).replace(tzinfo=None)


def validate_row(row, known_stores, now):
    """Retourne (ligne typée, None) ou (None, motif). Ignore les doublons."""
    if any(row[column] is None or not row[column].strip() for column in COLUMNS):
        return None, "missing_value"

    if not (
        INTEGER_PATTERN.fullmatch(row["line_no"])
        and INTEGER_PATTERN.fullmatch(row["quantity"])
        and PRICE_PATTERN.fullmatch(row["unit_price"])
    ):
        return None, "invalid_format"
    try:
        sold_at = datetime.strptime(row["sold_at"], SOLD_AT_FORMAT)
    except ValueError:
        return None, "invalid_format"

    if row["store_id"] not in known_stores:
        return None, "unknown_store"

    if sold_at > now:
        return None, "future_date"

    line_no = int(row["line_no"])
    quantity = int(row["quantity"])
    unit_price = Decimal(row["unit_price"])
    if not (
        line_no >= 1
        and MIN_QUANTITY <= quantity <= MAX_QUANTITY
        and 0 < unit_price <= MAX_UNIT_PRICE
    ):
        return None, "out_of_range"

    typed = {
        "ticket_id": row["ticket_id"],
        "line_no": line_no,
        "store_id": row["store_id"],
        "sold_at": sold_at,
        "product_id": row["product_id"],
        "quantity": quantity,
        "unit_price": unit_price,
    }
    return typed, None


def split_rows(raw_rows, known_stores, now):
    # raw_rows doit être trié par fichier puis par ligne : pour un doublon,
    # la première occurrence est gardée.
    valid, rejects = [], []
    seen_keys = set()

    for source_file, source_line, *values in raw_rows:
        typed, reason = validate_row(dict(zip(COLUMNS, values)), known_stores, now)

        if reason is None:
            key = (typed["store_id"], typed["ticket_id"], typed["line_no"])
            if key in seen_keys:
                reason = "duplicate"
            else:
                seen_keys.add(key)

        if reason is None:
            valid.append((source_file, source_line, *(typed[c] for c in COLUMNS)))
        else:
            rejects.append((source_file, source_line, reason, *values))

    return valid, rejects
