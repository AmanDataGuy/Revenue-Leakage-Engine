# Data Dictionary

Column types below are as SQLite stores them (`PRAGMA table_info`), verified against the live
`revenue_leakage.db` produced by `load.py` / `extract_contracts.py`.

## `transactions`

One row per order line. Built by `load.py` from the UCI Online Retail II dataset (cancellations
and non-positive Quantity/Price already removed).

| Column | Type | Description |
| --- | --- | --- |
| `Invoice` | TEXT | Invoice/order number. Cancelled invoices (prefixed `C`) are dropped before load. |
| `StockCode` | TEXT | Product identifier. |
| `Description` | TEXT | Free-text product description (not cleaned/categorized in this project). |
| `Quantity` | INTEGER | Units sold on this line. Always > 0 (non-positive rows dropped). |
| `InvoiceDate` | TIMESTAMP | Date/time of the order line. |
| `Price` | REAL | Unit price actually billed. Always > 0. |
| `CustomerID` | REAL | Customer identifier. Nullable (guest/unregistered checkouts have no ID); stored as REAL because the source column contains nulls. |
| `Country` | TEXT | Customer's country. |
| `order_size` | TEXT | Quartile bucket of `Quantity` (e.g. `"(3.0, 10.0]"`), computed once in `load.py` via `pd.qcut` so every downstream script uses identical buckets. |

## `contract_terms`

One row per customer with an extracted contract (top 15 by revenue, optional step). Built by
`extract_contracts.py` from LLM-extracted, Pydantic-validated fields.

| Column | Type | Description |
| --- | --- | --- |
| `customer_id` | TEXT (primary key) | Matches `transactions.CustomerID` (cast to int then text for the join, since `CustomerID` is stored as REAL). |
| `standard_discount_pct` | REAL | Contracted discount off the size-aware benchmark price, as a decimal fraction (0.15 = 15%). |
| `exception_min_qty` | INTEGER | Nullable. Quantity threshold above which an extra volume discount applies. |
| `exception_extra_discount_pct` | REAL | Nullable. Additional discount fraction applied when `Quantity >= exception_min_qty`. |

## Other generated tables (for reference, not requested in detail here)

`price_reference` (product/order-size benchmark), `leakage` (transactions + expected_price +
leaked flag/$), and `order_size_bins` (the qcut bin edges, so `api.py` can bucket a new quantity
consistently) are all derived from the two tables above — see `reconcile.py` for how each is built.
