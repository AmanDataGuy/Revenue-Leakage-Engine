"""
Build recovery_model.xlsx: an Assumptions tab (toggleable inputs), a Scenario
tab (best/base/worst, computed with live formulas off the assumptions), and
a Summary tab. Change a number in Assumptions and the rest recalculates.
"""
import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt
from openpyxl import Workbook

DB_PATH = "revenue_leakage.db"
FIGURES_DIR = Path("figures")
FIGURES_DIR.mkdir(exist_ok=True)

RECOVERY_RATES = {"Best": 0.90, "Base": 0.70, "Worst": 0.40}
REMEDIATION_COST = 5000

with sqlite3.connect(DB_PATH) as conn:
    total_revenue, total_leaked = conn.execute(
        "SELECT SUM(Price * Quantity), SUM(CASE WHEN leaked = 1 THEN leaked_amount ELSE 0 END) FROM leakage"
    ).fetchone()

wb = Workbook()

# Assumptions tab: the only numbers a reader should ever need to change.
assumptions = wb.active
assumptions.title = "Assumptions"
assumptions.append(["Assumption", "Value"])
assumptions.append(["Total revenue", total_revenue])
assumptions.append(["Total leaked", total_leaked])
assumptions.append(["Recovery rate - best", RECOVERY_RATES["Best"]])
assumptions.append(["Recovery rate - base", RECOVERY_RATES["Base"]])
assumptions.append(["Recovery rate - worst", RECOVERY_RATES["Worst"]])
assumptions.append(["Remediation cost", REMEDIATION_COST])

# Scenario tab: live formulas referencing Assumptions, not pasted numbers.
scenario = wb.create_sheet("Scenario")
scenario.append(["Scenario", "Recovery rate", "Gross recovery", "Remediation cost", "Net recovery"])
scenario.append(["Best", "=Assumptions!B4", "=Assumptions!B3*B2", "=Assumptions!B7", "=C2-D2"])
scenario.append(["Base", "=Assumptions!B5", "=Assumptions!B3*B3", "=Assumptions!B7", "=C3-D3"])
scenario.append(["Worst", "=Assumptions!B6", "=Assumptions!B3*B4", "=Assumptions!B7", "=C4-D4"])

# Summary tab: the headline numbers a client actually reads.
summary = wb.create_sheet("Summary")
summary.append(["Metric", "Value"])
summary.append(["Total revenue", "=Assumptions!B2"])
summary.append(["Total leaked", "=Assumptions!B3"])
summary.append(["% of revenue leaked", "=B3/B2"])
summary.append(["Best-case net recovery", "=Scenario!E2"])
summary.append(["Base-case net recovery", "=Scenario!E3"])
summary.append(["Worst-case net recovery", "=Scenario!E4"])

wb.save("recovery_model.xlsx")
print("Wrote recovery_model.xlsx")

# Chart 2 of 2 for the memo: best/base/worst net recovery.
net = {name: total_leaked * rate - REMEDIATION_COST for name, rate in RECOVERY_RATES.items()}
fig, ax = plt.subplots()
ax.bar(net.keys(), net.values())
ax.set_ylabel("Net recovery (£)")
ax.set_title("Recovery scenarios")
fig.tight_layout()
fig.savefig(FIGURES_DIR / "recovery_scenarios.png")
