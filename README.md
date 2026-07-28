# Revenue Leakage & Price Reconciliation

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-data-150458?logo=pandas&logoColor=white)
![statsmodels](https://img.shields.io/badge/statsmodels-inference-8CAAE6)
![SQLite](https://img.shields.io/badge/SQLite-storage-003B57?logo=sqlite&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-real--time-009688?logo=fastapi&logoColor=white)
![Groq](https://img.shields.io/badge/Groq-Llama%203.3%2070B-F55036)
![tests](https://github.com/AmanDataGuy/Revenue-Leakage-Engine/actions/workflows/ci.yml/badge.svg)
![License](https://img.shields.io/badge/license-MIT-green)

Finds order lines billed below their contracted/normal price, proves *statistically* why it
happens, and turns the answer into a recoverable dollar figure — the same shape of problem as
FischerJordan's case study, ["Minimizing Revenue Leakage"](https://fischerjordan.com/revenue-leakage-causes/)
(>90% leakage cut). Real ~1M-row transactional data, SQL-first, LLM used only where it belongs
(unstructured contract extraction) — not a chatbot bolted onto a spreadsheet.

## The business question

Of ~1M order lines, **which ones were under-billed**, **how confident** can we be that a reported
driver is real signal and not an artifact of how "expected price" was defined, and **what is
actually recoverable** in dollars once remediation cost is netted out?

## Results at a glance

*Fact-checked directly against `revenue_leakage.db` after a full pipeline run — every number below
was regenerated end-to-end, not carried over by hand.*

| Metric | Value |
| --- | --- |
| Dataset | UCI Online Retail II — 1,041,670 order lines, 4,917 products, 2009–2011 UK online retail, post-cleaning |
| Total revenue | GBP 20,972,594.57 |
| Total leaked | **GBP 1,477,446.16** (7.04% of revenue), 100,932 leaked lines |
| 95% bootstrap CI on total leaked | GBP 1,371,998 – 1,581,193 (1,000 resamples) — reported as a range, not one precise number |
| Top leakage driver | **Country** — Japan 9.6x baseline odds, Netherlands 6.2x, Sweden 4.1x, Denmark 4.1x (logistic regression, controlling for month + order size) |
| Order-size confound check | naive flat-benchmark chi² 63,315 → size-aware benchmark chi² 9,686 (**-85%**) — "order size drives leakage" was mostly a benchmark artifact, not a real effect |
| Net recoverable (best / base / worst) | GBP 1,324,701.54 / 1,029,212.31 / 585,978.46 |
| Contract terms LLM-extracted (Groq, Llama 3.3 70B) | 15 / 15 (**100%**) vs. synthetic ground truth — see caveat below |
| Tests | 7/7 passing (`pytest -q`), all pure-function/mocked — no dataset or API key needed, CI-gated on every push |

**Bottom line**: GBP 1.48M leaked (7.04% of revenue), concentrated in specific countries, not in
large orders as an earlier version of this analysis initially — and incorrectly — concluded.

## Visualizations

| | |
| --- | --- |
| ![Leakage drivers](figures/leakage_by_driver.png) | **Leakage drivers** — chi-square signal strength (−log10 adjusted p-value) per factor, under the corrected size-aware benchmark. Country dominates. |
| ![Recovery scenarios](figures/recovery_scenarios.png) | **Recovery scenarios** — net $ recoverable under best/base/worst recovery-rate assumptions, straight from the live Excel model. |

`deck.pdf` (5-slide client summary) and `recovery_model.xlsx` (live formulas, not pasted values)
are the two deliverables these charts feed into.

## Pipeline

```text
data/online_retail_II.xlsx  (UCI Online Retail II, ~1M rows)
        │
        ▼
   load.py  ──────────────────────▶  revenue_leakage.db :: transactions
   download + clean                   (+ order_size bucket, order_size_bins)
                                                │
                                                ▼
                                        reconcile.py (SQL)
                                        price per (product, order_size) -> price_reference
                                        + contract_terms (optional, see below)
                                                │
                                                ▼
                                        revenue_leakage.db :: leakage
                      ┌─────────────────────────┼─────────────────────────┐
                      ▼                         ▼                         ▼
              rootcause.py             robustness_check.py          build_excel.py
              logistic + chi2 + BH      confound check + CI          recovery_model.xlsx
                      │                         │                         │
                      ▼                         ▼                         ▼
      figures/leakage_by_driver.png    (stdout → memo.md)     figures/recovery_scenarios.png
                      └───────────────────────┬─────────────────────────┘
                                               ▼
                                memo.md  +  deck.py → deck.pdf   (client deliverables)

   real-time path:  api.py ── POST /check-order-line ── reuses reconcile.py's pricing logic directly

   optional GenAI preprocessing (feeds contract_terms above):
   generate_contracts.py → contracts/*.pdf → extract_contracts.py → Groq LLM (tool calling) → contract_terms
```

The LLM only ever touches the *optional* contract-extraction step. The reconciliation, statistics,
and Excel model are pure SQL/Python — no model output feeds into a number without a human-readable
formula behind it.

## Setup & run

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Data: **UCI Online Retail II** — [archive.ics.uci.edu/dataset/502](https://archive.ics.uci.edu/dataset/502/online+retail+ii)
(mirrored on [Kaggle](https://www.kaggle.com/datasets/mashlyn/online-retail-ii-uci)). `python load.py`
downloads it automatically to `data/online_retail_II.xlsx`; if your network blocks it, download the
zip manually and place the `.xlsx` at that path — `load.py` skips downloading when it already exists.

```bash
python load.py                    # 1. download + clean + load to SQLite
python generate_contracts.py      # 2. optional: synthetic contract PDFs -> contracts/
python extract_contracts.py       # 3. optional: LLM extracts contract terms -> contract_terms
python reconcile.py               # 4. size-aware expected price (+ contract rate) -> total leaked $
python rootcause.py               # 5. logistic regression + chi-square (BH corrected) -> figures/
python robustness_check.py        # 6. order-size confound check + bootstrap 95% CI
python build_excel.py             # 7. recovery_model.xlsx + figures/
python deck.py                    # 8. deck.pdf -- 5-slide client summary
pytest -q                         # 7 tests

uvicorn api:app --reload          # real-time check: POST /check-order-line
```

Steps 2–3 are optional — skip them and `reconcile.py` falls back to plain size-aware reconciliation
without contract adjustments. If you use them, put Groq key(s) in `.env` (free key at
[console.groq.com/keys](https://console.groq.com/keys)):

```text
GROQ_API_KEY=...
GROQ_API_KEY_2=...   # optional -- used if the first key hits a rate limit / runs out of credit
GROQ_API_KEY_3=...   # optional
```

## Repo structure

```text
├── load.py                  # download, clean, load to SQLite, add order_size bucket
├── reconcile.py              # size-aware expected price + SQL leakage join
├── rootcause.py               # logistic regression + chi-square (BH corrected)
├── robustness_check.py         # order-size confound check + bootstrap 95% CI
├── build_excel.py               # recovery_model.xlsx
├── deck.py                       # deck.pdf, 5-slide client summary
├── api.py                         # FastAPI real-time check, POST /check-order-line
├── generate_contracts.py           # optional: synthetic contract PDFs
├── extract_contracts.py             # optional: Groq LLM -> structured contract terms
├── memo.md                           # 1-page client deliverable
├── DATA_DICTIONARY.md                 # transactions + contract_terms schema reference
├── requirements.txt                    # pinned exact versions
├── .github/workflows/ci.yml             # pytest on every push/PR
├── tests/                                 # test_reconcile.py, test_extract_contracts.py, test_api.py
├── figures/                                # leakage_by_driver.png, recovery_scenarios.png (tracked)
├── recovery_model.xlsx                      # live-formula Excel model (tracked)
├── deck.pdf                                  # client deck (tracked)
├── contracts/                                 # generated synthetic PDFs + ground truth (gitignored)
├── data/                                       # downloaded dataset (gitignored)
└── revenue_leakage.db                           # generated SQLite database (gitignored)
```

## Testing & CI

`pytest -q` runs 7 tests, all pure-function or mocked — none needs the 1M-row dataset, a live
database, or a Groq API key:

- `test_reconcile.py` — `leaked_amount()` math (under-charge and over-charge cases)
- `test_extract_contracts.py` — the LLM-output unit-normalization fix (a real bug hit during
  development: the model returned whole-number percentages instead of fractions)
- `test_api.py` — `/check-order-line` via FastAPI's `TestClient`, with `get_expected_price()`
  monkeypatched so the test doesn't depend on the pipeline having been run first

`.github/workflows/ci.yml` runs this suite on every push and pull request.

## Engineering rigor (what a senior reviewer checks)

- **Caught and fixed a real methodological flaw, not just modeled around it.** The original price
  benchmark was a flat median across all order sizes, which unfairly penalizes legitimate bulk
  discounts. `robustness_check.py` quantifies exactly how much that mattered (an 85% chi² shrink)
  and the corrected pipeline reports **Country**, not order size, as the true top driver.
- **Confidence interval, not a bare point estimate.** `robustness_check.py` bootstraps a 95% CI on
  the headline leakage number (1,000 resamples) instead of presenting one precise-looking figure.
- **Multiple-testing correction.** Chi-square drivers are Benjamini-Hochberg corrected — three
  factors tested at once, not cherry-picked on raw p-values.
- **Quasi-complete separation handled properly.** A country category with zero variance in the
  outcome (all-leaked or all-not-leaked) makes its regression coefficient blow up to infinity.
  Fixed by excluding degenerate categories from the regression, not by papering over it with an
  arbitrary row-count threshold (which failed once already during development — see `rootcause.py`).
- **Reproducible.** `requirements.txt` pins exact versions; CI proves the test suite passes on a
  clean environment, not just "on my machine."
- **The LLM claim is honestly caveated.** 15/15 (100%) contract-extraction accuracy is measured
  against **synthetic ground truth generated by this same project**, not independently sourced real
  contracts — stated plainly in `memo.md`, not left as an implied claim about real-world accuracy.
- **Batch and real-time can't silently diverge.** `api.py`'s endpoint calls `reconcile.py`'s
  `get_expected_price()` directly — the exact same pricing function the monthly batch job uses, not
  a re-implementation that could quietly drift out of sync.

## JD skills demonstrated

| Skill | Where |
| --- | --- |
| Python | whole pipeline, 8 scripts, no duplicated pricing logic |
| SQL | reconciliation join + CTE, `reconcile.py` |
| Database structures & data dictionaries | 5-table SQLite schema; [DATA_DICTIONARY.md](DATA_DICTIONARY.md) |
| Multi-source extraction / validation / combination | `load.py` clean + `reconcile.py`'s 3-way join (transactions, price_reference, contract_terms) |
| Predictive modeling / quantitative rigor | `rootcause.py` (logistic regression, chi-square, Benjamini-Hochberg) + `robustness_check.py` (confound check, bootstrap CI) |
| Excel/Sheets financial modeling | `build_excel.py` — live formulas, 3 scenarios |
| Client-ready deliverables | `memo.md`, `deck.pdf`, 2 charts |
| GenAI/LLM for a real bottleneck | `generate_contracts.py` + `extract_contracts.py` — unstructured PDF → Groq (Llama 3.3 70B) → Pydantic-validated structured terms |
| APIs (real-time, not just batch) | `api.py` — FastAPI endpoint reusing `reconcile.py`'s pricing logic directly, tested with `TestClient` |

## Deliverables

[`memo.md`](memo.md) · [`recovery_model.xlsx`](recovery_model.xlsx) · [`deck.pdf`](deck.pdf) ·
[`DATA_DICTIONARY.md`](DATA_DICTIONARY.md) · charts in [`figures/`](figures/)

## License

MIT — see [LICENSE](LICENSE).
