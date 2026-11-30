from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class StoreRevenue(BaseModel):
    sale_date: date
    store_id: str
    store_name: str
    revenue: Decimal
    items_sold: int
    tickets_count: int


class ProductRevenue(BaseModel):
    sale_date: date
    product_id: str
    revenue: Decimal
    items_sold: int
