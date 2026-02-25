"""
generate_data.py

Generates synthetic payment reconciliation test data:
  - data/transactions.csv  (300 rows)
  - data/settlements.csv   (280+ clean + injected anomalies)

Anomalies injected:
  - 10 duplicate settlements
  -  7 amount mismatches
  -  5 timing anomalies
  -  5 orphaned settlements (no matching transaction)

Run from project root:
    python data/generate_data.py
"""

import random
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker

# ---------------------------------------------------------------------------
# Seeding
# ---------------------------------------------------------------------------
random.seed(42)
np.random.seed(42)
fake = Faker()
fake.seed_instance(42)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
OUTPUT_DIR = Path(__file__).parent

END_DATE = datetime(2026, 2, 25, 23, 59, 59)
START_DATE = END_DATE - timedelta(days=14)

NUM_TRANSACTIONS = 300
NUM_MERCHANTS = 12

CURRENCIES = ["USD", "PHP", "SGD"]
PAYMENT_METHODS = ["visa", "mastercard", "gcash", "grab_pay", "bank_transfer"]
PROCESSORS = ["GlobalPay", "AsiaPay", "LocalProcessor"]

# Settlement timing windows (hours)
TIMING_WINDOWS = {
    "visa":          (24, 96),
    "mastercard":    (24, 96),
    "gcash":         (0,  24),
    "grab_pay":      (0,  24),
    "bank_transfer": (0,  72),
}

# ---------------------------------------------------------------------------
# Build consistent merchant table
# ---------------------------------------------------------------------------
merchant_ids = [f"MERCH-{i:02d}" for i in range(1, NUM_MERCHANTS + 1)]
merchant_names = {mid: fake.company() for mid in merchant_ids}

# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------

def random_datetime(start: datetime, end: datetime) -> datetime:
    """Return a random datetime between start and end."""
    delta_seconds = int((end - start).total_seconds())
    return start + timedelta(seconds=random.randint(0, delta_seconds))


def fmt_dt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def settlement_datetime(captured_at: datetime, min_h: float, max_h: float) -> datetime:
    hours = random.uniform(min_h, max_h)
    return captured_at + timedelta(hours=hours)


# ---------------------------------------------------------------------------
# 1. Generate transactions
# ---------------------------------------------------------------------------
transactions = []
for i in range(1, NUM_TRANSACTIONS + 1):
    merchant_id = random.choice(merchant_ids)
    currency = random.choice(CURRENCIES)
    payment_method = random.choice(PAYMENT_METHODS)
    processor = random.choice(PROCESSORS)
    amount = round(random.uniform(5.0, 5000.0), 2)
    captured_at = random_datetime(START_DATE, END_DATE)
    status = "refunded" if random.random() < 0.10 else "captured"

    transactions.append({
        "transaction_id":  f"TXN-{i:06d}",
        "merchant_id":     merchant_id,
        "merchant_name":   merchant_names[merchant_id],
        "amount":          amount,
        "currency":        currency,
        "payment_method":  payment_method,
        "processor":       processor,
        "captured_at":     fmt_dt(captured_at),
        "status":          status,
    })

txn_df = pd.DataFrame(transactions)

# ---------------------------------------------------------------------------
# 2. Decide which transaction_ids get anomaly settlements
# ---------------------------------------------------------------------------
all_txn_ids = list(txn_df["transaction_id"])

# Shuffle a copy for anomaly selection (use random, already seeded)
shuffled = all_txn_ids[:]
random.shuffle(shuffled)

dup_txn_ids    = shuffled[0:10]   # 10 duplicates
amt_txn_ids    = shuffled[10:17]  # 7 amount mismatches
timing_txn_ids = shuffled[17:22]  # 5 timing anomalies

anomaly_txn_ids = set(dup_txn_ids + amt_txn_ids + timing_txn_ids)
clean_txn_ids   = [tid for tid in all_txn_ids if tid not in anomaly_txn_ids]

# ---------------------------------------------------------------------------
# 3. Build clean settlements
# ---------------------------------------------------------------------------
settlements = []

def make_clean_settlement(setl_id: str, txn_row: pd.Series) -> dict:
    min_h, max_h = TIMING_WINDOWS[txn_row["payment_method"]]
    captured_at = datetime.strptime(txn_row["captured_at"], "%Y-%m-%d %H:%M:%S")
    settled_at = settlement_datetime(captured_at, min_h, max_h)
    return {
        "settlement_id":  setl_id,
        "transaction_id": txn_row["transaction_id"],
        "settled_amount": txn_row["amount"],
        "currency":       txn_row["currency"],
        "processor":      txn_row["processor"],
        "settled_at":     fmt_dt(settled_at),
    }

# Clean settlements for non-anomaly transactions
setl_counter = 1
for tid in clean_txn_ids:
    txn_row = txn_df[txn_df["transaction_id"] == tid].iloc[0]
    setl_id = f"SETL-{setl_counter:06d}"
    settlements.append(make_clean_settlement(setl_id, txn_row))
    setl_counter += 1

# Clean settlements for amount-mismatch transactions (the settlement itself is anomalous)
# — tracked separately below; same for timing; for duplicates we need the clean base first.

# We'll track base settlements for anomaly txns so we can reference them later.
base_settlements = {}  # txn_id -> settlement dict (for dup + timing refs)

# Clean base settlements for duplicate transactions
for tid in dup_txn_ids:
    txn_row = txn_df[txn_df["transaction_id"] == tid].iloc[0]
    setl_id = f"SETL-{setl_counter:06d}"
    base = make_clean_settlement(setl_id, txn_row)
    settlements.append(base)
    base_settlements[tid] = base
    setl_counter += 1

# Clean-amount (but timing-wrong) settlements for timing anomaly transactions
for tid in timing_txn_ids:
    # stored here — will not add to settlements yet, generate special timing below
    txn_row = txn_df[txn_df["transaction_id"] == tid].iloc[0]
    # Build a placeholder so we have settled_at from timing window for later reference
    min_h, max_h = TIMING_WINDOWS[txn_row["payment_method"]]
    captured_at = datetime.strptime(txn_row["captured_at"], "%Y-%m-%d %H:%M:%S")
    # We won't add these clean ones; the anomaly settlement replaces them
    base_settlements[tid] = {
        "transaction_id": tid,
        "captured_at":    txn_row["captured_at"],
        "payment_method": txn_row["payment_method"],
    }

clean_count = len(settlements)

# ---------------------------------------------------------------------------
# 4. Inject anomalies
# ---------------------------------------------------------------------------

# --- 4a. Duplicate settlements ---
for i, tid in enumerate(dup_txn_ids, start=1):
    base = base_settlements[tid]
    original_settled_at = datetime.strptime(base["settled_at"], "%Y-%m-%d %H:%M:%S")
    dup_settled_at = original_settled_at + timedelta(hours=random.uniform(1, 6))
    settlements.append({
        "settlement_id":  f"SETL-DUP-{i:06d}",
        "transaction_id": tid,
        "settled_amount": base["settled_amount"],
        "currency":       base["currency"],
        "processor":      base["processor"],
        "settled_at":     fmt_dt(dup_settled_at),
    })

# --- 4b. Amount mismatch settlements ---
# At least 3 HIGH (1.5%–5%), at least 2 MEDIUM (0.6%–0.99%)
# 7 total → use 3 HIGH + 4 MEDIUM (satisfies both constraints, keeps it varied)
amt_severities = ["HIGH"] * 3 + ["MEDIUM"] * 4
random.shuffle(amt_severities)

for i, (tid, severity) in enumerate(zip(amt_txn_ids, amt_severities), start=1):
    txn_row = txn_df[txn_df["transaction_id"] == tid].iloc[0]
    captured_at = datetime.strptime(txn_row["captured_at"], "%Y-%m-%d %H:%M:%S")
    min_h, max_h = TIMING_WINDOWS[txn_row["payment_method"]]
    settled_at = settlement_datetime(captured_at, min_h, max_h)

    if severity == "HIGH":
        pct = random.uniform(0.015, 0.05)
    else:
        pct = random.uniform(0.006, 0.0099)

    # Randomly over- or under-settle
    direction = random.choice([1, -1])
    settled_amount = round(txn_row["amount"] * (1 + direction * pct), 2)

    settlements.append({
        "settlement_id":  f"SETL-AMT-{i:06d}",
        "transaction_id": tid,
        "settled_amount": settled_amount,
        "currency":       txn_row["currency"],
        "processor":      txn_row["processor"],
        "settled_at":     fmt_dt(settled_at),
    })

# --- 4c. Timing anomaly settlements ---
# At least 2 HIGH (>2x max window), rest MEDIUM (10–20% over max window)
# 5 total → 2 HIGH + 3 MEDIUM
timing_severities = ["HIGH"] * 2 + ["MEDIUM"] * 3
random.shuffle(timing_severities)

for i, (tid, severity) in enumerate(zip(timing_txn_ids, timing_severities), start=1):
    txn_row = txn_df[txn_df["transaction_id"] == tid].iloc[0]
    captured_at = datetime.strptime(txn_row["captured_at"], "%Y-%m-%d %H:%M:%S")
    _, max_h = TIMING_WINDOWS[txn_row["payment_method"]]

    if severity == "HIGH":
        # > 2x the max window, add some spread
        hours = random.uniform(max_h * 2.1, max_h * 3.5)
    else:
        # MEDIUM: 10–20% over the max window
        hours = max_h * random.uniform(1.10, 1.20)

    settled_at = captured_at + timedelta(hours=hours)

    settlements.append({
        "settlement_id":  f"SETL-TIM-{i:06d}",
        "transaction_id": tid,
        "settled_amount": txn_row["amount"],      # correct amount
        "currency":       txn_row["currency"],
        "processor":      txn_row["processor"],
        "settled_at":     fmt_dt(settled_at),
    })

# --- 4d. Orphaned settlements ---
orphan_currencies  = [random.choice(CURRENCIES)  for _ in range(5)]
orphan_processors  = [random.choice(PROCESSORS)  for _ in range(5)]
orphan_amounts     = [round(random.uniform(5.0, 5000.0), 2) for _ in range(5)]
orphan_settled_ats = [random_datetime(START_DATE, END_DATE) for _ in range(5)]

for i in range(1, 6):
    settlements.append({
        "settlement_id":  f"SETL-ORP-{i:06d}",
        "transaction_id": f"TXN-ORPHAN-{i:05d}",
        "settled_amount": orphan_amounts[i - 1],
        "currency":       orphan_currencies[i - 1],
        "processor":      orphan_processors[i - 1],
        "settled_at":     fmt_dt(orphan_settled_ats[i - 1]),
    })

# ---------------------------------------------------------------------------
# 5. Write CSVs
# ---------------------------------------------------------------------------
txn_df.to_csv(OUTPUT_DIR / "transactions.csv", index=False)

setl_df = pd.DataFrame(settlements, columns=[
    "settlement_id", "transaction_id", "settled_amount",
    "currency", "processor", "settled_at",
])
setl_df.to_csv(OUTPUT_DIR / "settlements.csv", index=False)

# ---------------------------------------------------------------------------
# 6. Print summary
# ---------------------------------------------------------------------------
total_setl = len(setl_df)

# Currency counts from transactions
currency_counts = txn_df["currency"].value_counts()
usd_count = currency_counts.get("USD", 0)
php_count = currency_counts.get("PHP", 0)
sgd_count = currency_counts.get("SGD", 0)

# Processor counts from transactions
proc_counts = txn_df["processor"].value_counts()
gp_count    = proc_counts.get("GlobalPay",     0)
ap_count    = proc_counts.get("AsiaPay",        0)
lp_count    = proc_counts.get("LocalProcessor", 0)

print("=== Data Generation Complete ===")
print(f"Transactions:     {len(txn_df)}")
print(f"Settlements:      {total_setl}")
print(f"  Clean:          {clean_count}")
print(f"  Duplicates:     10")
print(f"  Amt mismatches: 7")
print(f"  Timing anomaly: 5")
print(f"  Orphaned:       5")
print(f"Currencies: USD={usd_count}, PHP={php_count}, SGD={sgd_count}")
print(f"Processors: GlobalPay={gp_count}, AsiaPay={ap_count}, LocalProcessor={lp_count}")
