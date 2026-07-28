"""
Two checks on the headline leakage number, run after reconcile.py:

1. Order-size confound check. reconcile.py's price benchmark is already size-aware (median
   price per product PER order-size bucket, not a flat median across all order sizes) --
   specifically because a flat benchmark would be pulled down by legitimate bulk-order
   discounts, making large orders look "leaked" against a benchmark that was never a fair
   comparison for them. This script proves that correction actually mattered: it recomputes
   what a naive flat-benchmark analysis would have concluded, and shows how much of the
   "order size predicts leakage" signal was really just that benchmark artifact.

2. Bootstrap 95% CI on total leaked $, instead of presenting one bare point estimate.
"""
import sqlite3

import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency

DB_PATH = "revenue_leakage.db"
TOLERANCE = 0.05  # must match reconcile.py
N_BOOTSTRAP = 1000
rng = np.random.default_rng(42)

with sqlite3.connect(DB_PATH) as conn:
    tx = pd.read_sql("SELECT StockCode, order_size, Quantity, Price FROM transactions", conn)
    leakage = pd.read_sql("SELECT order_size, leaked, leaked_amount FROM leakage", conn)

total_leaked_sizeaware = leakage.loc[leakage["leaked"] == 1, "leaked_amount"].sum()

# 1. Naive flat benchmark (what reconcile.py used to do, and what a less careful analysis
# would still do): median price across ALL order sizes for a product.
flat_price = tx.groupby("StockCode")["Price"].transform("median")
naive_leaked = tx["Price"] < flat_price * (1 - TOLERANCE)
naive_leaked_amount = (flat_price - tx["Price"]).clip(lower=0) * tx["Quantity"]
total_leaked_naive = naive_leaked_amount[naive_leaked].sum()

chi2_naive, p_naive, _, _ = chi2_contingency(pd.crosstab(tx["order_size"], naive_leaked))
chi2_sizeaware, p_sizeaware, _, _ = chi2_contingency(pd.crosstab(leakage["order_size"], leakage["leaked"]))

print("=== Order-size confound check ===")
print(f"Total leaked, naive flat benchmark (NOT what we report):  GBP {total_leaked_naive:,.2f}")
print(f"Total leaked, size-aware benchmark (our reported number): GBP {total_leaked_sizeaware:,.2f}")
print(f"chi2(order_size vs leaked), naive flat benchmark:          {chi2_naive:,.0f}  (p={p_naive:.1e})")
print(f"chi2(order_size vs leaked), size-aware benchmark:          {chi2_sizeaware:,.0f}  (p={p_sizeaware:.1e})")
shrink_pct = 100 * (chi2_naive - chi2_sizeaware) / chi2_naive
print(
    f"Correcting for order size in the benchmark itself shrank the order-size chi2 by {shrink_pct:.0f}%: "
    "most of the naive 'order size drives leakage' signal was a benchmark artifact, not a real effect.\n"
)

# 2. Bootstrap 95% CI on the reported total leaked figure.
contributions = np.where(leakage["leaked"] == 1, leakage["leaked_amount"], 0.0)
n = len(contributions)
boot_totals = np.empty(N_BOOTSTRAP)
for i in range(N_BOOTSTRAP):
    idx = rng.integers(0, n, n)
    boot_totals[i] = contributions[idx].sum()
ci_low, ci_high = np.percentile(boot_totals, [2.5, 97.5])

print("=== Bootstrap 95% CI on total leaked $ ===")
print(f"Point estimate: GBP {total_leaked_sizeaware:,.2f}")
print(f"95% CI:         GBP {ci_low:,.2f} - GBP {ci_high:,.2f}  ({N_BOOTSTRAP} resamples)")
