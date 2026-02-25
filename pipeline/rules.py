"""
pipeline/rules.py

Rule definitions, thresholds, and configuration constants
for the Solara Pay reconciliation anomaly detection pipeline.
"""

# Settlement timing windows: payment_method -> (min_hours, max_hours)
TIMING_WINDOWS: dict[str, tuple[int, int]] = {
    "visa":          (24, 96),
    "mastercard":    (24, 96),
    "gcash":         (0,  24),
    "grab_pay":      (0,  24),
    "bank_transfer": (0,  72),
}

# Amount mismatch thresholds (relative %)
AMOUNT_MISMATCH_HIGH_PCT: float = 1.0    # > 1%   → HIGH
AMOUNT_MISMATCH_MEDIUM_PCT: float = 0.5  # 0.5–1% → MEDIUM

# Absolute difference below this is treated as rounding noise → skip (LOW)
AMOUNT_ROUNDING_THRESHOLD: float = 0.10  # < $0.10 absolute diff → ignore

# Timing anomaly severity multiplier
# If hours_elapsed > TIMING_HIGH_MULTIPLIER * max_h → HIGH; otherwise → MEDIUM
TIMING_HIGH_MULTIPLIER: float = 2.0

# Z-score threshold for statistical outlier detection (stretch goal)
ZSCORE_THRESHOLD: float = 3.0

# Severity sort order (lower value = higher priority)
SEVERITY_ORDER: dict[str, int] = {
    "CRITICAL": 0,
    "HIGH":     1,
    "MEDIUM":   2,
    "LOW":      3,
}
