"""
run_pipeline.py — entrypoint

Loads transaction and settlement CSV data, runs all anomaly detectors,
and writes results to output/anomalies.json and output/anomalies.csv.

Usage (from project root):
    python run_pipeline.py
"""

import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------------------
# Path constants
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).parent
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_DIR = PROJECT_ROOT / "output"

TRANSACTIONS_CSV = DATA_DIR / "transactions.csv"
SETTLEMENTS_CSV = DATA_DIR / "settlements.csv"
OUTPUT_JSON = OUTPUT_DIR / "anomalies.json"
OUTPUT_CSV = OUTPUT_DIR / "anomalies.csv"


def load_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load and lightly parse transactions and settlements CSVs."""
    transactions_df = pd.read_csv(TRANSACTIONS_CSV, parse_dates=["captured_at"])
    settlements_df = pd.read_csv(SETTLEMENTS_CSV, parse_dates=["settled_at"])
    return transactions_df, settlements_df


def write_json(anomaly_dicts: list[dict]) -> None:
    """Write anomalies to a pretty-printed JSON file."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with OUTPUT_JSON.open("w", encoding="utf-8") as fh:
        json.dump(anomaly_dicts, fh, indent=2, default=str)


def write_csv(anomaly_dicts: list[dict]) -> None:
    """Write anomalies to a flat CSV file, serialising the details dict as a JSON string."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    rows = []
    for d in anomaly_dicts:
        row = {k: v for k, v in d.items() if k != "details"}
        row["details"] = json.dumps(d.get("details", {}), default=str)
        rows.append(row)

    df = pd.DataFrame(rows)
    df.to_csv(OUTPUT_CSV, index=False)


def print_summary(anomaly_dicts: list[dict]) -> None:
    """Print a human-readable summary of detected anomalies."""
    n = len(anomaly_dicts)

    severity_counts: Counter = Counter(d["severity"] for d in anomaly_dicts)
    type_counts: Counter = Counter(d["anomaly_type"] for d in anomaly_dicts)

    print("=== Pipeline Complete ===")
    print(f"Total anomalies: {n}")
    print(f"  CRITICAL: {severity_counts.get('CRITICAL', 0)}")
    print(f"  HIGH:     {severity_counts.get('HIGH', 0)}")
    print(f"  MEDIUM:   {severity_counts.get('MEDIUM', 0)}")
    print(f"  LOW:      {severity_counts.get('LOW', 0)}")
    print()
    print("By type:")
    print(f"  DUPLICATE_SETTLEMENT: {type_counts.get('DUPLICATE_SETTLEMENT', 0)}")
    print(f"  AMOUNT_MISMATCH:      {type_counts.get('AMOUNT_MISMATCH', 0)}")
    print(f"  TIMING_ANOMALY:       {type_counts.get('TIMING_ANOMALY', 0)}")
    print(f"  ORPHANED_SETTLEMENT:  {type_counts.get('ORPHANED_SETTLEMENT', 0)}")
    print()
    print("Output written to:")
    print(f"  {OUTPUT_JSON}")
    print(f"  {OUTPUT_CSV}")

    if n < 20:
        print()
        print(f"WARNING: Only {n} anomalies detected. Expected 20+. "
              "Verify that data/transactions.csv and data/settlements.csv "
              "contain injected anomalies.")


def main() -> None:
    # --- Load ---
    if not TRANSACTIONS_CSV.exists():
        print(f"ERROR: {TRANSACTIONS_CSV} not found. Run: python data/generate_data.py")
        sys.exit(1)
    if not SETTLEMENTS_CSV.exists():
        print(f"ERROR: {SETTLEMENTS_CSV} not found. Run: python data/generate_data.py")
        sys.exit(1)

    transactions_df, settlements_df = load_data()

    # --- Detect ---
    # Import here so module-level imports in pipeline/ don't cause side effects
    from pipeline.detector import run_all_detectors

    anomalies = run_all_detectors(transactions_df, settlements_df, include_zscore=False)

    # --- Serialise ---
    anomaly_dicts = [a.to_dict() for a in anomalies]

    # --- Write output ---
    write_json(anomaly_dicts)
    write_csv(anomaly_dicts)

    # --- Report ---
    print_summary(anomaly_dicts)


if __name__ == "__main__":
    main()
