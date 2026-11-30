from database import fetch_all

STORE_REVENUE = """
    SELECT r.sale_date, r.store_id, s.name AS store_name,
           r.revenue, r.items_sold, r.tickets_count
    FROM mart.daily_store_revenue r
    JOIN ref.stores s USING (store_id)
    WHERE (%(sale_date)s::date IS NULL OR r.sale_date = %(sale_date)s::date)
      AND (%(store_id)s::text IS NULL OR r.store_id = %(store_id)s::text)
    ORDER BY r.sale_date DESC, r.revenue DESC, r.store_id
    LIMIT %(limit)s OFFSET %(offset)s
"""

PRODUCT_REVENUE = """
    SELECT sale_date, product_id, revenue, items_sold
    FROM mart.daily_product_revenue
    WHERE (%(sale_date)s::date IS NULL OR sale_date = %(sale_date)s::date)
      AND (%(product_id)s::text IS NULL OR product_id = %(product_id)s::text)
    ORDER BY sale_date DESC, revenue DESC, product_id
    LIMIT %(limit)s OFFSET %(offset)s
"""


def ping():
    fetch_all("SELECT 1")


def get_store_revenue(sale_date, store_id, limit, offset):
    return fetch_all(
        STORE_REVENUE,
        {"sale_date": sale_date, "store_id": store_id, "limit": limit, "offset": offset},
    )


def get_product_revenue(sale_date, product_id, limit, offset):
    return fetch_all(
        PRODUCT_REVENUE,
        {
            "sale_date": sale_date,
            "product_id": product_id,
            "limit": limit,
            "offset": offset,
        },
    )
