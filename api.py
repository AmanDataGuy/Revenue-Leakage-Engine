"""
Real-time leakage check: "would this order line be under-billed?" -- catches it before the
invoice goes out, instead of finding it after the fact in the monthly batch reconciliation
(reconcile.py). Reuses reconcile.py's leaked_amount() and get_expected_price(); no pricing
logic is duplicated here.

Run: uvicorn api:app --reload
"""
import sqlite3

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from reconcile import TOLERANCE, get_expected_price, leaked_amount

DB_PATH = "revenue_leakage.db"
app = FastAPI(title="Revenue Leakage Check")


class OrderLine(BaseModel):
    product: str
    quantity: float
    billed_price: float
    contract_rate: float | None = None


class LeakageResult(BaseModel):
    leaked: bool
    expected_price: float
    leaked_amount: float


@app.post("/check-order-line", response_model=LeakageResult)
def check_order_line(line: OrderLine) -> LeakageResult:
    with sqlite3.connect(DB_PATH) as conn:
        try:
            expected_price = get_expected_price(conn, line.product, line.quantity, line.contract_rate)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e

    leaked = line.billed_price < expected_price * (1 - TOLERANCE)
    amount = leaked_amount(expected_price, line.billed_price, line.quantity) if leaked else 0.0
    return LeakageResult(leaked=leaked, expected_price=expected_price, leaked_amount=amount)
