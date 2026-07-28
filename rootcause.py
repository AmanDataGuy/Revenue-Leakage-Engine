"""
Which factors actually drive leakage?
1. Logistic regression: leaked ~ Country + month + order_size -> odds ratios, CIs, p-values.
2. Chi-square test per factor, with a Benjamini-Hochberg correction (we're testing 3
   factors at once, so we correct for multiple comparisons instead of trusting raw p-values).
"""
import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy.stats import chi2_contingency
from statsmodels.stats.multitest import multipletests

DB_PATH = "revenue_leakage.db"
FIGURES_DIR = Path("figures")
FIGURES_DIR.mkdir(exist_ok=True)

with sqlite3.connect(DB_PATH) as conn:
    df = pd.read_sql("SELECT * FROM leakage", conn, parse_dates=["InvoiceDate"])

df["month"] = df["InvoiceDate"].dt.month.astype(str)
# order_size comes straight from the leakage table -- it's the same bucket reconcile.py already
# used to build the size-aware price benchmark, not recomputed here (keeps both scripts in sync).

# A country category that is ALL-leaked or ALL-not-leaked makes its regression coefficient blow
# up to +/-infinity (quasi-complete separation) -- there's no effect to estimate for a category
# with zero within-category variance. Grouping rare countries into "Other" doesn't reliably fix
# this: if every rare country individually has a 0% (or 100%) leak rate, their union still does.
# The standard fix is to exclude degenerate categories from the regression itself (they contribute
# no information to a *between-category* comparison anyway); the chi-square test below doesn't
# have this problem, so it still runs on the full, unfiltered data.
country_stats = df.groupby("Country")["leaked"].agg(["mean", "count"])
degenerate_countries = country_stats[(country_stats["count"] < 30) | (country_stats["mean"].isin([0, 1]))].index
df_regression = df[~df["Country"].isin(degenerate_countries)]
print(
    f"Excluded {len(degenerate_countries)} countries ({df['Country'].isin(degenerate_countries).sum()} rows) "
    "from the regression: too few rows or zero variance in leak rate to estimate a stable effect.\n"
)

# 1. Logistic regression -> odds ratio = exp(coefficient).
model = smf.logit("leaked ~ C(Country) + C(month) + C(order_size)", data=df_regression).fit(disp=False)
ci = model.conf_int()
logit_summary = pd.DataFrame(
    {"odds_ratio": np.exp(model.params), "ci_low": np.exp(ci[0]), "ci_high": np.exp(ci[1]), "p_value": model.pvalues}
).round(3)

# 2. Chi-square test per factor (is leakage rate different across its categories?).
factors = ["Country", "month", "order_size"]
rows = []
for factor in factors:
    chi2, p, _, _ = chi2_contingency(pd.crosstab(df[factor], df["leaked"]))
    rows.append({"factor": factor, "chi2": chi2, "p_value": p})
chi_summary = pd.DataFrame(rows)
chi_summary["p_adj_bh"] = multipletests(chi_summary["p_value"], method="fdr_bh")[1]
chi_summary["significant"] = chi_summary["p_adj_bh"] < 0.05
chi_summary = chi_summary.sort_values("p_adj_bh")

print("=== Logistic regression: leaked ~ Country + month + order_size ===")
print(logit_summary.to_string())
print("\n=== Chi-square drivers (Benjamini-Hochberg corrected) ===")
print(chi_summary.to_string(index=False))

# Chart 1 of 2 for the memo: which driver matters most.
# Adjusted p-values can underflow to exactly 0.0 with this much data; floor them so -log10 stays finite.
p_floor = np.clip(chi_summary["p_adj_bh"], 1e-300, None)
fig, ax = plt.subplots()
ax.barh(chi_summary["factor"], -np.log10(p_floor))
ax.set_xlabel("-log10(adjusted p-value)")
ax.set_title("Leakage drivers (higher = stronger signal)")
fig.tight_layout()
fig.savefig(FIGURES_DIR / "leakage_by_driver.png")
