# Solara Pay Reconciliation Anomaly Detector

## Project Goal

Build an intelligent reconciliation anomaly detection system for a payment service provider. Detect anomalies in settlement data, generate a prioritized report, and display an interactive dashboard.

---

## Workflow Orchestration

### 1. Plan First (Default)
- Enter plan mode for ANY non-trivial task (3+ steps or architectural decisions)
- If something goes sideways, STOP and re-plan immediately — don't keep pushing
- Use plan mode for verification steps, not just building
- Write detailed specs upfront to reduce ambiguity
- Write plan to `tasks/todo.md` with checkable items before touching any code

### 2. Subagent Strategy
- Use subagents liberally to keep the main context window clean
- Offload research, exploration, and parallel analysis to subagents
- For complex problems, throw more compute at it via subagents
- One task per subagent for focused execution
- Recommended parallel split: data generation | detection pipeline | dashboard

### 3. Self-Improvement Loop
- After ANY correction from the user: update `tasks/lessons.md` with the pattern
- Write rules for yourself that prevent the same mistake
- Ruthlessly iterate on these lessons until mistake rate drops
- Review `tasks/lessons.md` at the start of every session

### 4. Verification Before Done
- Never mark a task complete without proving it works
- Run the pipeline end-to-end and check output counts before declaring done
- Ask yourself: "Would a staff engineer approve this?"
- Run tests, check logs, demonstrate correctness
- Pipeline must output 20-30+ anomalies across all 4 types — verify this

### 5. Demand Elegance (Balanced)
- For non-trivial changes: pause and ask "is there a more elegant way?"
- If a fix feels hacky: "Knowing everything I know now, implement the elegant solution"
- Skip this for simple, obvious fixes — don't over-engineer
- Challenge your own work before presenting it

### 6. Autonomous Bug Fixing
- When given a bug report: just fix it. Don't ask for hand-holding
- Point at logs, errors, failing tests — then resolve them
- Zero context switching required from the user
- Go fix failing tests without being told how

---

## Task Management

1. **Plan First**: Write plan to `tasks/todo.md` with checkable items
2. **Verify Plan**: Check in before starting implementation
3. **Track Progress**: Mark items complete as you go
4. **Explain Changes**: High-level summary at each step
5. **Document Results**: Add review section to `tasks/todo.md`
6. **Capture Lessons**: Update `tasks/lessons.md` after any correction

---

## Core Principles

- **Simplicity First**: Make every change as simple as possible. Minimal code impact.
- **No Laziness**: Find root causes. No temporary fixes. Senior developer standards.
- **Minimal Impact**: Changes should only touch what's necessary. Avoid introducing bugs.

---

## Stack Decisions

| Component | Choice |
|-----------|--------|
| Language | Python 3.11+ |
| Data processing | pandas, numpy |
| Dashboard | Streamlit (fast, interactive, no frontend needed) |
| Visualization | plotly (works natively with Streamlit) |
| Data generation | faker + custom logic |
| Output | JSON + CSV anomaly reports |
| Stats | scipy for z-score outlier detection (stretch goal) |

---

## Project Structure

```
solara-pay-reconciliation/
├── CLAUDE.md
├── README.md
├── requirements.txt
├── tasks/
│   ├── todo.md          # living task checklist
│   └── lessons.md       # self-improvement log — updated after every correction
├── data/
│   ├── generate_data.py
│   ├── transactions.csv
│   └── settlements.csv
├── pipeline/
│   ├── __init__.py
│   ├── detector.py      # core anomaly detection logic
│   ├── rules.py         # rule definitions and thresholds
│   └── models.py        # dataclasses for anomaly records
├── output/
│   └── anomalies.json
├── dashboard/
│   └── app.py           # Streamlit dashboard
└── run_pipeline.py      # entrypoint: generate → detect → export
```

---

## Anomaly Types to Detect

| # | Type | Severity | Rule |
|---|------|----------|------|
| 1 | Duplicate settlements | CRITICAL | Same txn_id appears in 2+ settlement records |
| 2 | Amount mismatches | HIGH/MEDIUM | Settled amount differs from captured by >0.5% |
| 3 | Timing anomalies | HIGH/MEDIUM | Settled outside expected window for payment method |
| 4 | Orphaned settlements | HIGH | Settlement exists with no matching transaction record |

### Settlement Timing Windows

| Payment Method | Min Hours | Max Hours |
|----------------|-----------|-----------|
| visa / mastercard | 24 | 96 |
| gcash / grab_pay | 0 | 24 |
| bank_transfer | 0 | 72 |

### Severity Levels

- **CRITICAL**: Duplicates, orphaned settlements
- **HIGH**: Amount mismatch >1%, timing >2x expected window
- **MEDIUM**: Amount mismatch 0.5–1%, timing slightly outside window
- **LOW**: Minor rounding differences (<$0.10)

---

## Test Data Requirements

- 300 transactions, 280+ settlements, spanning 14 days
- At least 3 currencies: USD, PHP, SGD
- Processors: GlobalPay, AsiaPay, LocalProcessor
- Payment methods: visa, mastercard, gcash, grab_pay, bank_transfer
- Injected anomalies: 8–10 duplicates, 5–8 amount mismatches, 5 timing anomalies, 5 orphaned settlements

---

## Dashboard Requirements (20pts — high priority)

- Summary stats: total anomalies by type, $ at risk, affected merchants
- Top 10 critical anomalies visible within 10 seconds of opening
- Anomalies sorted by severity
- At least one time-series chart (anomalies per day)
- Anomaly type distribution chart
- Merchant risk table (stretch goal)

---

## Stretch Goals (implement after core is solid)

- Z-score statistical outlier detection per merchant
- Merchant risk scoring (aggregate anomalies + $ at risk per merchant)
- Root cause pattern detection (e.g., "3 duplicates from same processor → flag processor bug")
- Alerting simulation (log what Slack/email alerts would fire)

---

## Commands

```bash
pip install -r requirements.txt
python data/generate_data.py        # generate test data
python run_pipeline.py              # run detection, output anomalies.json
streamlit run dashboard/app.py      # launch dashboard
```

---

## Known Gotchas (lessons learned)

- **`detected_at` must use `settled_at`, not `datetime.now()`** — if anomaly timestamps are stamped with the pipeline run time, the time-series chart will show all anomalies bunched on a single day. Always set `detected_at = row["settled_at"]` from the settlement record so dates spread across the data window.

- **`background_gradient` requires matplotlib** — `pandas.Styler.background_gradient()` is not self-contained; it depends on matplotlib being installed. Use a manual `style.apply()` function with explicit RGB computation instead. Never use `background_gradient` unless matplotlib is in `requirements.txt`.

- **Detectors that only receive `settlements_df` lose merchant context** — `detect_duplicates` originally only took `settlements_df` and produced `null` merchant fields. Always join back to `transactions_df` inside any detector that needs merchant/payment info, even if the detection logic itself doesn't require it.

- **Null values fail `.isin()` silently** — `df["col"].isin(selected)` returns `False` for null values, not `True`. Any row with a null in a filtered column will be silently excluded. Always add `| df["col"].isna()` to the mask for columns that can be null (e.g. `merchant_name` on orphaned settlements).

- **Any field needed by the dashboard must be a top-level Anomaly field** — don't bury data in `details` dict if it needs filtering, grouping, or display. `processor` was missing from the Anomaly dataclass, breaking the root cause banner. Add fields to the model first, then populate in detectors.

- **All $ columns must be explicitly formatted** — pandas will display floats as `16579.220000`. Always apply `f"${v:,.2f}"` formatting before passing numeric money columns to `st.dataframe()`.

---

## Key Assumptions

- Currency conversion is NOT applied — amounts must match exactly in the same currency
- A "duplicate" = same transaction_id in >1 settlement record
- "Missing settlement" = captured >5 days ago, no settlement found
- Test data spans exactly 14 days
- Fees are not deducted from settled amounts in test data
