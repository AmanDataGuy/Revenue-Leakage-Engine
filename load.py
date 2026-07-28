"""
Download the UCI "Online Retail II" dataset, clean it, and load it into
a SQLite table called `transactions`. This is the raw data everything
else in the project reads from.
"""
import io
import sqlite3
import zipfile
from pathlib import Path

import pandas as pd
import requests

URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
XLSX_PATH = Path("data/online_retail_II.xlsx")
DB_PATH = "revenue_leakage.db"

# 1. Download the zip and pull out the one xlsx file inside it (skip if we already have it).
XLSX_PATH.parent.mkdir(exist_ok=True)
if not XLSX_PATH.exists():
    resp = requests.get(URL, timeout=60)
    resp.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        xlsx_name = next(name for name in zf.namelist() if name.endswith(".xlsx"))
        XLSX_PATH.write_bytes(zf.read(xlsx_name))

# 2. Read both year sheets (2009-2010 and 2010-2011) and stack them into one table.
sheets = pd.read_excel(XLSX_PATH, sheet_name=None)
df = pd.concat(sheets.values(), ignore_index=True)
df = df.rename(columns={"Customer ID": "CustomerID"})

# 3. Clean: drop cancelled orders (Invoice starts with "C") and bad rows (Quantity/Price <= 0).
df = df[~df["Invoice"].astype(str).str.startswith("C")]
df = df[(df["Quantity"] > 0) & (df["Price"] > 0)]
df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])

# 4. Order-size bucket (quartile of Quantity), computed once here so every downstream script
# (reconcile.py's per-size-bucket pricing, rootcause.py's driver analysis, api.py's real-time
# check) uses the same buckets. The bin edges are persisted too, so api.py can bucket a brand
# new quantity value the exact same way without recomputing qcut over the whole dataset.
order_size, bin_edges = pd.qcut(df["Quantity"], 4, duplicates="drop", retbins=True)
df["order_size"] = order_size.astype(str)

# 5. Load into SQLite.
with sqlite3.connect(DB_PATH) as conn:
    df.to_sql("transactions", conn, if_exists="replace", index=False)
    pd.DataFrame({"edge": bin_edges}).to_sql("order_size_bins", conn, if_exists="replace", index=False)

print(f"Loaded {len(df):,} clean rows into {DB_PATH}::transactions")
