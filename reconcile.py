"""
Step A: work out the "expected" (list) price per product = the median price it sells at
within its own order-size bucket (small/medium/large orders, per load.py's `order_size`
column) -- NOT a flat median across all order sizes. A flat per-product median would be
pulled down by legitimate bulk-order discounts, making large orders look "leaked" against
a benchmark that was never a fair comparison for them in the first place. Product/bucket
cells with too few sales (<5) fall back to the flat per-product median.
Step B: SQL-join transactions to that expected price and flag any line sold too far below
it as "leaked", with the leaked $ amount.

If extract_contracts.py has been run, a customer's actual *contracted* rate (off this
benchmark) is used as their expected price instead -- this is more accurate because a
customer's volume-exception discount is a legitimate discount, not leakage.
"""
import sqlite3

import pandas as pd

DB_PATH = "revenue_leakage.db"
TOLERANCE = 0.05  # a line "leaked" if Price is more than 5% below expected_price
MIN_CELL_SIZE = 5  # (product, order_size) cells smaller than this fall back to the flat median


def leaked_amount(expected_price: float, price: float, quantity: float) -> float:
    """$ under-billed on one line. Never negative (over-charged lines aren't leakage)."""
    return max(0.0, expected_price - price) * quantity


def get_expected_price(conn: sqlite3.Connection, stock_code: str, quantity: float, contract_rate: float | None = None) -> float:
    """Expected price for a single order line -- the same benchmark the batch reconciliation
    (this file's __main__ block) builds into price_reference, exposed as a function so api.py's
    real-time endpoint can reuse it instead of duplicating the pricing logic."""
    if contract_rate is not None:
        return contract_rate

    bin_edges = pd.read_sql("SELECT edge FROM order_size_bins ORDER BY rowid", conn)["edge"].tolist()
    order_size = str(pd.cut([quantity], bins=bin_edges, include_lowest=True)[0])

    row = conn.execute(
        "SELECT expected_price FROM price_reference WHERE StockCode = ? AND order_size = ?",
        (stock_code, order_size),
    ).fetchone()
    if row is None:
        # No (product, order-size) benchmark for this combination -- fall back to the product's
        # overall median across whichever order-size buckets it does have data for.
        row = conn.execute("SELECT AVG(expected_price) FROM price_reference WHERE StockCode = ?", (stock_code,)).fetchone()
    if row is None or row[0] is None:
        raise ValueError(f"Unknown product: {stock_code}")
    return row[0]


if __name__ == "__main__":
    with sqlite3.connect(DB_PATH) as conn:
        # A. expected price per (product, order-size bucket), with a flat-median fallback
        # for cells too small to trust.
        tx = pd.read_sql("SELECT StockCode, order_size, Price FROM transactions", conn)
        cell_price = tx.groupby(["StockCode", "order_size"])["Price"].median().rename("cell_price")
        cell_count = tx.groupby(["StockCode", "order_size"])["Price"].size().rename("cell_count")
        flat_price = tx.groupby("StockCode")["Price"].median().rename("flat_price")

        price_reference = cell_price.to_frame().join(cell_count).reset_index()
        price_reference = price_reference.join(flat_price, on="StockCode")
        price_reference["expected_price"] = price_reference["cell_price"].where(
            price_reference["cell_count"] >= MIN_CELL_SIZE, price_reference["flat_price"]
        )
        price_reference = price_reference[["StockCode", "order_size", "expected_price"]]
        price_reference.to_sql("price_reference", conn, if_exists="replace", index=False)

        # B. the reconciliation join: every transaction line vs. its expected price.
        # Expected price = the customer's contracted rate if we extracted one from their
        # contract PDF, else the size-aware product benchmark (COALESCE picks the first non-null).
        has_contracts = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='contract_terms'"
        ).fetchone()
        contract_join = (
            "LEFT JOIN contract_terms c ON CAST(CAST(t.CustomerID AS INTEGER) AS TEXT) = c.customer_id"
            if has_contracts
            else ""
        )
        contract_price_expr = (
            """
            COALESCE(
                p.expected_price * (1 - c.standard_discount_pct) * CASE
                    WHEN c.exception_min_qty IS NOT NULL AND t.Quantity >= c.exception_min_qty
                    THEN (1 - c.exception_extra_discount_pct) ELSE 1 END,
                p.expected_price
            )
            """
            if has_contracts
            else "p.expected_price"
        )

        conn.execute("DROP TABLE IF EXISTS leakage")
        conn.execute(
            f"""
            CREATE TABLE leakage AS
            WITH priced AS (
                SELECT t.*, {contract_price_expr} AS expected_price
                FROM transactions t
                JOIN price_reference p ON t.StockCode = p.StockCode AND t.order_size = p.order_size
                {contract_join}
            )
            SELECT
                *,
                CASE WHEN Price < expected_price * (1 - ?) THEN 1 ELSE 0 END AS leaked,
                MAX(0, expected_price - Price) * Quantity AS leaked_amount
            FROM priced
            """,
            (TOLERANCE,),
        )

        total_revenue, total_leaked = conn.execute(
            "SELECT SUM(Price * Quantity), SUM(CASE WHEN leaked = 1 THEN leaked_amount ELSE 0 END) FROM leakage"
        ).fetchone()

    print(f"Total revenue: GBP {total_revenue:,.2f}")
    print(f"Total leaked:  GBP {total_leaked:,.2f}  ({100 * total_leaked / total_revenue:.2f}% of revenue)")
