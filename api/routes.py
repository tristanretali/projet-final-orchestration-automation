from datetime import date

from fastapi import APIRouter, Query

import queries
from models import ProductRevenue, StoreRevenue

router = APIRouter()


@router.get("/health")
def health():
    queries.ping()
    return {"status": "ok"}


@router.get("/revenue/stores", response_model=list[StoreRevenue])
def revenue_by_store(
    sale_date: date | None = Query(None, alias="date"),
    store_id: str | None = Query(None, max_length=20),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    return queries.get_store_revenue(sale_date, store_id, limit, offset)


@router.get("/revenue/products", response_model=list[ProductRevenue])
def revenue_by_product(
    sale_date: date | None = Query(None, alias="date"),
    product_id: str | None = Query(None, max_length=20),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    return queries.get_product_revenue(sale_date, product_id, limit, offset)
