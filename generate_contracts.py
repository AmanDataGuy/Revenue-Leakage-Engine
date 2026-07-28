"""
Generate synthetic contract PDFs for the top customers by revenue.

Real revenue-leakage engagements reconcile billed price against the
*contracted* rate, which usually lives in unstructured PDF contracts,
not a database. We don't have real contracts, so we generate synthetic
ones for the top customers by revenue -- each with a standard discount
off list price, and some with a volume exception clause (extra discount
above a quantity threshold, which is a legitimate discount, not leakage).

Ground truth is saved alongside so extract_contracts.py can report how
accurate the LLM extraction actually was.
"""
import json
import random
import sqlite3
from pathlib import Path

from fpdf import FPDF

DB_PATH = "revenue_leakage.db"
CONTRACTS_DIR = Path("contracts")
TOP_N_CUSTOMERS = 15
random.seed(42)

with sqlite3.connect(DB_PATH) as conn:
    top_customers = conn.execute(
        """
        SELECT CustomerID, SUM(Price * Quantity) AS revenue
        FROM transactions
        WHERE CustomerID IS NOT NULL
        GROUP BY CustomerID
        ORDER BY revenue DESC
        LIMIT ?
        """,
        (TOP_N_CUSTOMERS,),
    ).fetchall()

CONTRACTS_DIR.mkdir(exist_ok=True)
ground_truth = {}

for customer_id, _revenue in top_customers:
    customer_id = str(int(customer_id))
    standard_discount_pct = round(random.uniform(0.05, 0.20), 2)
    has_exception = random.random() < 0.5
    exception_min_qty = random.choice([25, 50, 100]) if has_exception else None
    exception_extra_discount_pct = round(random.uniform(0.05, 0.15), 2) if has_exception else None

    ground_truth[customer_id] = {
        "standard_discount_pct": standard_discount_pct,
        "exception_min_qty": exception_min_qty,
        "exception_extra_discount_pct": exception_extra_discount_pct,
    }

    text = (
        f"PRICING AGREEMENT\n\nCustomer ID: {customer_id}\n\n"
        f"Standard terms: Customer receives a {standard_discount_pct:.0%} discount off list price "
        f"on all products.\n"
    )
    if has_exception:
        text += (
            f"\nVolume exception: For any single order line of {exception_min_qty} units or more, "
            f"Customer receives an additional {exception_extra_discount_pct:.0%} discount off list price."
        )

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    for line in text.split("\n"):
        pdf.multi_cell(0, 8, line) if line else pdf.ln(8)
    pdf.output(str(CONTRACTS_DIR / f"{customer_id}.pdf"))

(CONTRACTS_DIR / "ground_truth.json").write_text(json.dumps(ground_truth, indent=2))
print(f"Wrote {len(ground_truth)} synthetic contract PDFs to {CONTRACTS_DIR}/")
