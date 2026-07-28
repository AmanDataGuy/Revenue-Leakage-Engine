"""
Extract structured pricing terms from the contract PDFs in contracts/.

Reads each contract PDF in contracts/, asks a Groq-hosted LLM to extract
the rate terms into a structured, Pydantic-validated shape, and writes
them to a `contract_terms` table. reconcile.py then uses a customer's
contracted rate (if one exists) instead of the plain median price --
this is the "unstructured PDF -> structured field -> feeds the SQL
reconciliation" step. Reports measured accuracy against the known
synthetic ground truth.

Reads GROQ_API_KEY, GROQ_API_KEY_2, GROQ_API_KEY_3 from a .env file (see .env in this repo) or the
environment. When one key runs out of credit / hits a rate limit, the next key is used automatically.
"""
import itertools
import json
import os
import sqlite3
from pathlib import Path

from dotenv import load_dotenv
from groq import APIStatusError, Groq, RateLimitError
from pydantic import BaseModel, Field
from pypdf import PdfReader

DB_PATH = "revenue_leakage.db"
CONTRACTS_DIR = Path("contracts")
MODEL = "llama-3.3-70b-versatile"  # Groq model with reliable tool-calling support


class ContractTerms(BaseModel):
    customer_id: str
    standard_discount_pct: float = Field(description="Decimal fraction, e.g. 15% -> 0.15, NOT 15")
    exception_min_qty: int | None = None
    exception_extra_discount_pct: float | None = Field(
        default=None, description="Decimal fraction, e.g. 15% -> 0.15, NOT 15"
    )


EXTRACTION_TOOL = {
    "type": "function",
    "function": {
        "name": "record_contract_terms",
        "description": "Record the pricing terms extracted from a customer contract.",
        "parameters": ContractTerms.model_json_schema(),
    },
}


def normalize_discount_pct(value: float | None) -> float | None:
    """A discount fraction can't exceed 1, so if the model returns a whole-number percentage
    ("15" instead of "0.15"), correct it. This is the fix for a real bug hit during development:
    the LLM initially returned percentages as whole numbers despite the schema/prompt."""
    if value is not None and value > 1:
        return value / 100
    return value


def build_key_rotating_client():
    """Cycle through GROQ_API_KEY(_2/_3): if one is out of credit / rate-limited, the next is
    used automatically instead of the whole extraction run failing."""
    load_dotenv()
    api_keys = [
        key
        for key in (os.environ.get("GROQ_API_KEY"), os.environ.get("GROQ_API_KEY_2"), os.environ.get("GROQ_API_KEY_3"))
        if key
    ]
    if not api_keys:
        raise RuntimeError("Set GROQ_API_KEY (and optionally GROQ_API_KEY_2/_3) in .env")
    clients = itertools.cycle(Groq(api_key=key) for key in api_keys)
    state = {"client": next(clients), "keys_remaining": len(api_keys)}

    def ask_groq(contract_text: str):
        for _ in range(state["keys_remaining"]):
            try:
                return state["client"].chat.completions.create(
                    model=MODEL,
                    tools=[EXTRACTION_TOOL],
                    tool_choice={"type": "function", "function": {"name": "record_contract_terms"}},
                    messages=[
                        {
                            "role": "user",
                            "content": (
                                "Extract the pricing terms from this contract. Express every discount as a "
                                f"decimal fraction between 0 and 1 (15% must be 0.15, not 15):\n\n{contract_text}"
                            ),
                        }
                    ],
                )
            except (RateLimitError, APIStatusError) as e:
                if getattr(e, "status_code", None) in (429, 402):
                    state["client"] = next(clients)
                    continue
                raise
        raise RuntimeError("All Groq API keys are rate-limited or out of credit.")

    return ask_groq


if __name__ == "__main__":
    ask_groq = build_key_rotating_client()
    rows = []

    for pdf_path in sorted(CONTRACTS_DIR.glob("*.pdf")):
        text = "\n".join(page.extract_text() for page in PdfReader(pdf_path).pages)

        response = ask_groq(text)
        tool_call = response.choices[0].message.tool_calls[0]
        terms = ContractTerms.model_validate(json.loads(tool_call.function.arguments))
        row = terms.model_dump()
        row["standard_discount_pct"] = normalize_discount_pct(row["standard_discount_pct"])
        row["exception_extra_discount_pct"] = normalize_discount_pct(row["exception_extra_discount_pct"])
        rows.append(row)

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DROP TABLE IF EXISTS contract_terms")
        conn.execute(
            """
            CREATE TABLE contract_terms (
                customer_id TEXT PRIMARY KEY,
                standard_discount_pct REAL,
                exception_min_qty INTEGER,
                exception_extra_discount_pct REAL
            )
            """
        )
        conn.executemany(
            "INSERT INTO contract_terms VALUES (:customer_id, :standard_discount_pct, :exception_min_qty, "
            ":exception_extra_discount_pct)",
            rows,
        )

    # Measure extraction accuracy against the synthetic ground truth.
    ground_truth = json.loads((CONTRACTS_DIR / "ground_truth.json").read_text())
    correct = sum(
        1 for r in rows if ground_truth.get(r["customer_id"]) == {k: v for k, v in r.items() if k != "customer_id"}
    )
    print(f"Extracted {len(rows)} contracts into contract_terms.")
    print(f"Extraction accuracy vs. synthetic ground truth: {correct}/{len(rows)} exact matches ({100 * correct / len(rows):.0f}%)")
