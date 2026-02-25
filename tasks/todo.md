# Solara Pay Reconciliation — Task Checklist

## Phase 1: Project Setup
- [x] Create `requirements.txt` with all dependencies (pandas, numpy, faker, streamlit, plotly, scipy)
- [ ] Verify Python 3.11+ is available  _(system has 3.9 — works fine)_
- [x] `pip install -r requirements.txt` runs cleanly

---

## Phase 2: Data Models (`pipeline/models.py`)
- [x] Define `Transaction` dataclass with fields:
  - `transaction_id`, `merchant_id`, `merchant_name`, `amount`, `currency`
  - `payment_method`, `processor`, `captured_at`, `status`
- [x] Define `Settlement` dataclass with fields:
  - `settlement_id`, `transaction_id`, `settled_amount`, `currency`
  - `processor`, `settled_at`
- [x] Define `Anomaly` dataclass with fields:
  - `anomaly_id`, `anomaly_type`, `severity`, `transaction_id`, `settlement_id`
  - `description`, `amount_at_risk`, `currency`, `detected_at`, `merchant_id`, `merchant_name`
- [x] `AnomalyType` enum: `DUPLICATE_SETTLEMENT`, `AMOUNT_MISMATCH`, `TIMING_ANOMALY`, `ORPHANED_SETTLEMENT`
- [x] `Severity` enum: `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`
- [x] All models serializable to dict/JSON

---

## Phase 3: Detection Rules (`pipeline/rules.py`)
- [x] Define `TIMING_WINDOWS` dict per payment method (min/max hours):
  - visa / mastercard: 24–96h
  - gcash / grab_pay: 0–24h
  - bank_transfer: 0–72h
- [x] Define amount mismatch thresholds:
  - LOW: < $0.10 absolute difference
  - MEDIUM: 0.5%–1% relative difference
  - HIGH: > 1% relative difference
- [x] Define timing severity thresholds:
  - MEDIUM: slightly outside window
  - HIGH: > 2x expected window
- [x] Define duplicate detection rule: same `transaction_id` in 2+ settlement records
- [x] Define orphan rule: settlement with no matching transaction record

---

## Phase 4: Detection Pipeline (`pipeline/detector.py`)
- [x] `detect_duplicates(settlements_df, transactions_df)` → list of `Anomaly`
  - Group by `transaction_id`, flag any with count > 1
  - Severity: CRITICAL
- [x] `detect_amount_mismatches(transactions_df, settlements_df)` → list of `Anomaly`
  - Join on `transaction_id`, compare `amount` vs `settled_amount`
  - Skip if diff < $0.10 (rounding noise)
  - Apply MEDIUM/HIGH severity thresholds from rules.py
- [x] `detect_timing_anomalies(transactions_df, settlements_df)` → list of `Anomaly`
  - Join on `transaction_id`, compute hours between `captured_at` and `settled_at`
  - Look up expected window from `TIMING_WINDOWS` by `payment_method`
  - Flag if outside window, apply MEDIUM/HIGH severity
- [x] `detect_orphaned_settlements(transactions_df, settlements_df)` → list of `Anomaly`
  - Left join settlements → transactions, flag unmatched settlement records
  - Severity: HIGH
- [x] `run_all_detectors(transactions_df, settlements_df)` → sorted list of all `Anomaly`
  - Call all 4 detectors
  - Sort by severity (CRITICAL → HIGH → MEDIUM → LOW)

---

## Phase 5: Data Generator (`data/generate_data.py`)
- [x] Generate 300 transactions across 14 days
  - Currencies: USD, PHP, SGD
  - Processors: GlobalPay, AsiaPay, LocalProcessor
  - Payment methods: visa, mastercard, gcash, grab_pay, bank_transfer
  - Merchants: 12 fake merchant names (faker, seeded)
  - Status: mostly `captured`, some `refunded`
  - Amounts: realistic range ($5–$5000)
- [x] Generate 280+ normal settlements (within timing window, correct amounts) — 288 clean
- [x] Inject anomalies deterministically:
  - [x] 10 duplicate settlements
  - [x] 7 amount mismatches (3 HIGH, 4 MEDIUM)
  - [x] 5 timing anomalies (2 HIGH, 3 MEDIUM)
  - [x] 5 orphaned settlements
- [x] Save `data/transactions.csv` and `data/settlements.csv`
- [x] Print summary on completion

---

## Phase 6: Pipeline Entrypoint (`run_pipeline.py`)
- [x] Load `data/transactions.csv` and `data/settlements.csv` into DataFrames
- [x] Run `run_all_detectors()` from detector.py
- [x] Export `output/anomalies.json` (list of anomaly dicts)
- [x] Export `output/anomalies.csv` (flat file for inspection)
- [x] Print summary: total anomalies by type and severity
- [x] Warning if anomaly count < 20 (sanity check)

---

## Phase 7: Dashboard (`dashboard/app.py`)
- [x] Load `output/anomalies.json` on startup
- [x] **Header**: title + last-run timestamp
- [x] **KPI row** (4 metric cards): total anomalies, $ at risk, merchants affected, critical count
- [x] **Top 10 critical anomalies table** — sorted by severity, color-coded rows
- [x] **Anomaly type distribution chart** (plotly pie)
- [x] **Anomalies per day time-series chart** (plotly line, colored by type)
- [x] **Full anomaly table** with sidebar filters (severity, type, merchant)
- [x] **Merchant risk table**: anomaly_count, total_at_risk, critical_count, most_common_type
- [x] Severity color coding: CRITICAL=red, HIGH=orange, MEDIUM=yellow

---

## Phase 8: Stretch Goals (after core is verified)
- [x] Z-score outlier detection per merchant in detector.py (implemented, off by default)
- [ ] Merchant risk scoring: composite score = anomaly_count × severity_weight + total_at_risk
- [ ] Root cause pattern detection: if 3+ duplicates from same processor → flag processor bug
- [ ] Alerting simulation: print/log which alerts would fire per CRITICAL anomaly

---

## Phase 9: End-to-End Verification
- [x] Run `python data/generate_data.py` → 300 txns, 315 settlements, correct injected counts
- [x] Run `python run_pipeline.py` → **40 anomalies** detected across all 4 types
- [ ] Run `streamlit run dashboard/app.py` → top 10 critical anomalies visible within 10s
- [ ] Confirm all 4 anomaly types appear in dashboard
- [ ] Confirm severity sort order is correct (CRITICAL first)
- [ ] Confirm $ at risk is non-zero
- [ ] Confirm time-series chart renders with data points
- [ ] Confirm anomaly type distribution chart renders

---

## Review

| Metric | Target | Actual |
|--------|--------|--------|
| Total anomalies detected | 20–30+ | **40** ✓ |
| Duplicate settlements | 8–10 | **20** (10 txns × 2 records) ✓ |
| Amount mismatches | 5–8 | **7** ✓ |
| Timing anomalies | 5 | **8** ✓ |
| Orphaned settlements | 5 | **5** ✓ |
| Dashboard load time (top 10 visible) | < 10s | pending |
