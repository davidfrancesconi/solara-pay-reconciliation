"""
pipeline/detector.py

Core anomaly detection logic for the Solara Pay reconciliation pipeline.
Each detector function accepts pandas DataFrames and returns a list[Anomaly].
"""

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from pipeline.models import Anomaly, AnomalyType, Severity, SEVERITY_SORT_ORDER
from pipeline.rules import (
    TIMING_WINDOWS,
    TIMING_HIGH_MULTIPLIER,
    AMOUNT_MISMATCH_HIGH_PCT,
    AMOUNT_MISMATCH_MEDIUM_PCT,
    AMOUNT_ROUNDING_THRESHOLD,
    SEVERITY_ORDER,
    ZSCORE_THRESHOLD,
)


def _now_iso() -> str:
    """Return the current UTC time as an ISO 8601 string."""
    return datetime.now(tz=timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# 1. Duplicate settlement detection
# ---------------------------------------------------------------------------

def detect_duplicates(
    settlements_df: pd.DataFrame,
    transactions_df: pd.DataFrame,
) -> list[Anomaly]:
    """
    Flag every settlement that shares a transaction_id with at least one other
    settlement.  All records in a duplicate group are reported.

    Severity: CRITICAL
    """
    anomalies: list[Anomaly] = []
    counter = 1

    # Join to pull merchant/payment info from transactions
    txn_lookup = transactions_df.set_index("transaction_id")[
        ["merchant_id", "merchant_name", "payment_method"]
    ]

    grouped = settlements_df.groupby("transaction_id")

    for txn_id, group in grouped:
        n = len(group)
        if n <= 1:
            continue

        settlement_ids = group["settlement_id"].tolist()
        description = f"Duplicate settlement: transaction {txn_id} settled {n} times"
        details = {"duplicate_count": n, "settlement_ids": settlement_ids}

        txn_row = txn_lookup.loc[txn_id] if txn_id in txn_lookup.index else None

        for _, row in group.iterrows():
            anomalies.append(
                Anomaly(
                    anomaly_id=f"ANOM-DUP-{counter:06d}",
                    anomaly_type=AnomalyType.DUPLICATE_SETTLEMENT,
                    severity=Severity.CRITICAL,
                    transaction_id=str(txn_id),
                    settlement_id=str(row["settlement_id"]),
                    description=description,
                    amount_at_risk=float(row["settled_amount"]),
                    currency=str(row["currency"]),
                    detected_at=str(row["settled_at"]),
                    merchant_id=str(txn_row["merchant_id"]) if txn_row is not None else None,
                    merchant_name=str(txn_row["merchant_name"]) if txn_row is not None else None,
                    payment_method=str(txn_row["payment_method"]) if txn_row is not None else None,
                    processor=str(row["processor"]) if pd.notna(row.get("processor")) else None,
                    details=details,
                )
            )
            counter += 1

    return anomalies


# ---------------------------------------------------------------------------
# 2. Amount mismatch detection
# ---------------------------------------------------------------------------

def detect_amount_mismatches(
    transactions_df: pd.DataFrame,
    settlements_df: pd.DataFrame,
) -> list[Anomaly]:
    """
    Join settlements to transactions and flag rows where the settled amount
    differs from the captured amount beyond acceptable thresholds.

    Skips differences < AMOUNT_ROUNDING_THRESHOLD (rounding noise).
    MEDIUM: 0.5% <= pct_diff < 1%
    HIGH:   pct_diff >= 1%
    """
    anomalies: list[Anomaly] = []
    counter = 1

    merged = pd.merge(
        settlements_df,
        transactions_df,
        on="transaction_id",
        how="inner",
        suffixes=("_setl", "_txn"),
    )

    for _, row in merged.iterrows():
        amount = float(row["amount"])
        settled_amount = float(row["settled_amount"])

        abs_diff = abs(settled_amount - amount)
        if amount == 0:
            continue  # avoid division by zero

        pct_diff = abs_diff / amount * 100

        # Rounding noise → skip
        if abs_diff < AMOUNT_ROUNDING_THRESHOLD:
            continue

        if pct_diff >= AMOUNT_MISMATCH_HIGH_PCT:
            severity = Severity.HIGH
        elif pct_diff >= AMOUNT_MISMATCH_MEDIUM_PCT:
            severity = Severity.MEDIUM
        else:
            # Below MEDIUM threshold and above rounding threshold: LOW — skip per spec
            continue

        # Resolve currency (prefer settlement currency, fall back to transaction)
        currency_col = "currency_setl" if "currency_setl" in row.index else "currency"
        currency = str(row[currency_col])

        description = (
            f"Amount mismatch: expected {amount} {currency}, "
            f"settled {settled_amount} ({pct_diff:.2f}% diff)"
        )
        details = {
            "expected_amount": amount,
            "settled_amount": settled_amount,
            "abs_diff": round(abs_diff, 4),
            "pct_diff": round(pct_diff, 4),
        }

        processor_col = "processor_setl" if "processor_setl" in row.index else "processor"
        anomalies.append(
            Anomaly(
                anomaly_id=f"ANOM-AMT-{counter:06d}",
                anomaly_type=AnomalyType.AMOUNT_MISMATCH,
                severity=severity,
                transaction_id=str(row["transaction_id"]),
                settlement_id=str(row["settlement_id"]),
                description=description,
                amount_at_risk=round(amount, 2),  # full txn amount, diff in details
                currency=currency,
                detected_at=str(row["settled_at"]),
                merchant_id=str(row["merchant_id"]) if pd.notna(row.get("merchant_id")) else None,
                merchant_name=str(row["merchant_name"]) if pd.notna(row.get("merchant_name")) else None,
                payment_method=str(row["payment_method"]) if pd.notna(row.get("payment_method")) else None,
                processor=str(row[processor_col]) if pd.notna(row.get(processor_col)) else None,
                details=details,
            )
        )
        counter += 1

    return anomalies


# ---------------------------------------------------------------------------
# 3. Timing anomaly detection
# ---------------------------------------------------------------------------

def detect_timing_anomalies(
    transactions_df: pd.DataFrame,
    settlements_df: pd.DataFrame,
) -> list[Anomaly]:
    """
    Join settlements to transactions and flag rows where the elapsed time
    between capture and settlement falls outside the expected window for
    that payment method.

    HIGH:   hours_elapsed < 0  OR  hours_elapsed > 2 * max_h
    MEDIUM: otherwise outside the [min_h, max_h] window
    """
    anomalies: list[Anomaly] = []
    counter = 1

    merged = pd.merge(
        settlements_df,
        transactions_df,
        on="transaction_id",
        how="inner",
        suffixes=("_setl", "_txn"),
    )

    for _, row in merged.iterrows():
        payment_method = str(row["payment_method"])
        min_h, max_h = TIMING_WINDOWS.get(payment_method, (0, 72))

        # Parse datetimes — handle both string and already-parsed values
        captured_at = row["captured_at"]
        settled_at = row["settled_at"]

        if isinstance(captured_at, str):
            captured_at = pd.to_datetime(captured_at)
        if isinstance(settled_at, str):
            settled_at = pd.to_datetime(settled_at)

        hours_elapsed = (settled_at - captured_at).total_seconds() / 3600

        # Only flag if outside the expected window
        if min_h <= hours_elapsed <= max_h:
            continue

        if hours_elapsed > TIMING_HIGH_MULTIPLIER * max_h or hours_elapsed < 0:
            severity = Severity.HIGH
        else:
            severity = Severity.MEDIUM

        description = (
            f"Timing anomaly: {payment_method} settled in {hours_elapsed:.1f}h "
            f"(expected {min_h}–{max_h}h)"
        )
        details = {
            "hours_elapsed": round(hours_elapsed, 4),
            "expected_min_h": min_h,
            "expected_max_h": max_h,
            "payment_method": payment_method,
        }

        # Resolve currency
        currency_col = "currency_setl" if "currency_setl" in row.index else "currency"
        currency = str(row[currency_col])

        tim_processor_col = "processor_setl" if "processor_setl" in row.index else "processor"
        anomalies.append(
            Anomaly(
                anomaly_id=f"ANOM-TIM-{counter:06d}",
                anomaly_type=AnomalyType.TIMING_ANOMALY,
                severity=severity,
                transaction_id=str(row["transaction_id"]),
                settlement_id=str(row["settlement_id"]),
                description=description,
                amount_at_risk=float(row["amount"]),
                currency=currency,
                detected_at=str(row["settled_at"]),
                merchant_id=str(row["merchant_id"]) if pd.notna(row.get("merchant_id")) else None,
                merchant_name=str(row["merchant_name"]) if pd.notna(row.get("merchant_name")) else None,
                payment_method=payment_method,
                processor=str(row[tim_processor_col]) if pd.notna(row.get(tim_processor_col)) else None,
                details=details,
            )
        )
        counter += 1

    return anomalies


# ---------------------------------------------------------------------------
# 4. Orphaned settlement detection
# ---------------------------------------------------------------------------

def detect_orphaned_settlements(
    transactions_df: pd.DataFrame,
    settlements_df: pd.DataFrame,
) -> list[Anomaly]:
    """
    Left-join settlements onto transactions.  Any settlement row where the
    transaction columns are NaN has no matching transaction → orphaned.

    Severity: HIGH
    """
    anomalies: list[Anomaly] = []
    counter = 1

    merged = pd.merge(
        settlements_df,
        transactions_df,
        on="transaction_id",
        how="left",
        suffixes=("_setl", "_txn"),
    )

    # A row is orphaned when a transaction-only column is NaN (e.g. amount)
    orphaned = merged[merged["amount"].isna()]

    for _, row in orphaned.iterrows():
        settlement_id = str(row["settlement_id"])
        processor_col = "processor_setl" if "processor_setl" in row.index else "processor"
        processor = str(row[processor_col]) if pd.notna(row.get(processor_col)) else "unknown"

        currency_col = "currency_setl" if "currency_setl" in row.index else "currency"
        currency = str(row[currency_col])

        description = (
            f"Orphaned settlement: no transaction found for {settlement_id}"
        )
        details = {
            "settlement_id": settlement_id,
            "processor": processor,
        }

        anomalies.append(
            Anomaly(
                anomaly_id=f"ANOM-ORP-{counter:06d}",
                anomaly_type=AnomalyType.ORPHANED_SETTLEMENT,
                severity=Severity.HIGH,
                transaction_id=str(row["transaction_id"]),
                settlement_id=settlement_id,
                description=description,
                amount_at_risk=float(row["settled_amount"]),
                currency=currency,
                detected_at=str(row["settled_at"]),
                merchant_id=None,
                merchant_name=None,
                payment_method=None,
                processor=processor,
                details=details,
            )
        )
        counter += 1

    return anomalies


# ---------------------------------------------------------------------------
# 5. Z-score statistical outlier detection (stretch goal)
# ---------------------------------------------------------------------------

def detect_zscore_outliers(
    transactions_df: pd.DataFrame,
    settlements_df: pd.DataFrame,
) -> list[Anomaly]:
    """
    For each merchant, compute the mean and std of settled_amount across their
    settlements.  Flag any settlement whose z-score exceeds ZSCORE_THRESHOLD.

    Severity: MEDIUM
    """
    anomalies: list[Anomaly] = []
    counter = 1

    # Join to get merchant_id per settlement
    merged = pd.merge(
        settlements_df,
        transactions_df[["transaction_id", "merchant_id", "merchant_name", "currency", "payment_method"]],
        on="transaction_id",
        how="inner",
        suffixes=("_setl", "_txn"),
    )

    if merged.empty:
        return anomalies

    # Compute per-merchant stats
    merchant_stats = (
        merged.groupby("merchant_id")["settled_amount"]
        .agg(["mean", "std"])
        .reset_index()
    )
    merchant_stats.columns = ["merchant_id", "merch_mean", "merch_std"]

    merged = pd.merge(merged, merchant_stats, on="merchant_id", how="left")

    # Avoid division by zero for merchants with a single settlement (std == 0 or NaN)
    valid = merged[(merged["merch_std"] > 0) & merged["merch_std"].notna()].copy()

    valid["zscore"] = (valid["settled_amount"] - valid["merch_mean"]) / valid["merch_std"]

    flagged = valid[valid["zscore"] > ZSCORE_THRESHOLD]

    for _, row in flagged.iterrows():
        settled_amount = float(row["settled_amount"])
        zscore = float(row["zscore"])

        currency_col = "currency_setl" if "currency_setl" in row.index else "currency"
        currency = str(row[currency_col])

        description = (
            f"Statistical outlier: settlement amount {settled_amount} is "
            f"{zscore:.1f} std devs above merchant mean"
        )

        anomalies.append(
            Anomaly(
                anomaly_id=f"ANOM-ZSC-{counter:06d}",
                anomaly_type=AnomalyType.AMOUNT_MISMATCH,
                severity=Severity.MEDIUM,
                transaction_id=str(row["transaction_id"]),
                settlement_id=str(row["settlement_id"]),
                description=description,
                amount_at_risk=settled_amount,
                currency=currency,
                detected_at=_now_iso(),
                merchant_id=str(row["merchant_id"]) if pd.notna(row.get("merchant_id")) else None,
                merchant_name=str(row["merchant_name"]) if pd.notna(row.get("merchant_name")) else None,
                payment_method=str(row["payment_method"]) if pd.notna(row.get("payment_method")) else None,
                details={
                    "settled_amount": settled_amount,
                    "merchant_mean": round(float(row["merch_mean"]), 4),
                    "merchant_std": round(float(row["merch_std"]), 4),
                    "zscore": round(zscore, 4),
                },
            )
        )
        counter += 1

    return anomalies


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def run_all_detectors(
    transactions_df: pd.DataFrame,
    settlements_df: pd.DataFrame,
    include_zscore: bool = False,
) -> list[Anomaly]:
    """
    Run all detectors, combine results, and return a list of Anomaly objects
    sorted by severity (CRITICAL → HIGH → MEDIUM → LOW).
    """
    all_anomalies: list[Anomaly] = []

    all_anomalies.extend(detect_duplicates(settlements_df, transactions_df))
    all_anomalies.extend(detect_amount_mismatches(transactions_df, settlements_df))
    all_anomalies.extend(detect_timing_anomalies(transactions_df, settlements_df))
    all_anomalies.extend(detect_orphaned_settlements(transactions_df, settlements_df))

    if include_zscore:
        all_anomalies.extend(detect_zscore_outliers(transactions_df, settlements_df))

    all_anomalies.sort(key=lambda a: SEVERITY_ORDER.get(a.severity.value, 99))

    return all_anomalies
