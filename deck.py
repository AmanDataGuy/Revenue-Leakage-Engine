"""
5-slide client-facing summary (deck.pdf), built from the same numbers as memo.md.
Landscape A4 pages via fpdf2 (already a dependency for the synthetic contracts), so no new
library is needed just to produce a presentation-shaped artifact.
"""
import sqlite3
from pathlib import Path

from fpdf import FPDF

DB_PATH = "revenue_leakage.db"
FIGURES_DIR = Path("figures")

with sqlite3.connect(DB_PATH) as conn:
    total_revenue, total_leaked = conn.execute(
        "SELECT SUM(Price * Quantity), SUM(CASE WHEN leaked = 1 THEN leaked_amount ELSE 0 END) FROM leakage"
    ).fetchone()
pct_leaked = 100 * total_leaked / total_revenue

pdf = FPDF(orientation="L", format="A4")
pdf.set_auto_page_break(auto=False)


def title_slide(title: str):
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 28)
    pdf.set_y(30)
    pdf.multi_cell(0, 14, title, align="C")


def body_text(lines: list[str], y: int = 70):
    pdf.set_y(y)
    pdf.set_font("Helvetica", size=16)
    for line in lines:
        pdf.multi_cell(0, 10, line)
        pdf.ln(2)


# 1. Title
title_slide("Revenue Leakage & Price Reconciliation")
body_text(
    [
        "UK online-retail transactions, 2009-2011 (UCI Online Retail II, ~1M order lines)",
        "",
        f"GBP {total_leaked:,.0f} in under-billed revenue identified ({pct_leaked:.1f}% of revenue)",
    ],
    y=90,
)

# 2. Data & method
title_slide("Data & Method")
body_text(
    [
        "Reconciled billed price against each product's expected price, benchmarked",
        "per order-size bucket (not a flat average) so legitimate bulk discounts",
        "aren't mistaken for errors.",
        "",
        "A line is flagged as leaked if billed more than 5% below its expected price.",
    ]
)

# 3. Findings
title_slide("Findings")
body_text(
    [
        f"GBP {total_leaked:,.0f} leaked ({pct_leaked:.1f}% of revenue),",
        "95% confidence interval: GBP 1,371,998 - GBP 1,581,193",
        "",
        "Top driver: Country -- Japan, Netherlands, Sweden, and Denmark show",
        "3-10x higher leakage odds than the baseline, after controlling for month",
        "and order size.",
    ]
)
pdf.image(str(FIGURES_DIR / "leakage_by_driver.png"), x=180, y=25, w=100)

# 4. Recoverable $
title_slide("Recoverable $")
body_text(
    [
        "Best case (90% recovery):  GBP 1,324,701 net",
        "Base case (70% recovery):  GBP 1,029,212 net",
        "Worst case (40% recovery): GBP 585,978 net",
        "",
        "(net of GBP 5,000 estimated remediation cost; live model in recovery_model.xlsx)",
    ]
)
pdf.image(str(FIGURES_DIR / "recovery_scenarios.png"), x=180, y=25, w=100)

# 5. Recommendation
title_slide("Recommendation")
body_text(
    [
        "Audit pricing configuration for Japan, Netherlands, Sweden, and Denmark first --",
        "leakage concentrates there, not in large orders generally.",
        "",
        "Re-run this reconciliation monthly to track recovery over time.",
    ]
)

pdf.output("deck.pdf")
print("Wrote deck.pdf")
