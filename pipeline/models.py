"""
pipeline/models.py

Data models for the Solara Pay reconciliation anomaly detection pipeline.
Defines enums and dataclasses for anomaly records.
"""

from enum import Enum
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional


class AnomalyType(str, Enum):
    DUPLICATE_SETTLEMENT = "DUPLICATE_SETTLEMENT"
    AMOUNT_MISMATCH = "AMOUNT_MISMATCH"
    TIMING_ANOMALY = "TIMING_ANOMALY"
    ORPHANED_SETTLEMENT = "ORPHANED_SETTLEMENT"


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


# Severity sort order (lower = higher priority)
SEVERITY_SORT_ORDER: dict[str, int] = {
    "CRITICAL": 0,
    "HIGH": 1,
    "MEDIUM": 2,
    "LOW": 3,
}


@dataclass
class Anomaly:
    anomaly_id: str
    anomaly_type: AnomalyType
    severity: Severity
    transaction_id: Optional[str]
    settlement_id: str
    description: str
    amount_at_risk: float
    currency: str
    detected_at: str  # ISO datetime string
    merchant_id: Optional[str]
    merchant_name: Optional[str]
    payment_method: Optional[str]
    processor: Optional[str]
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Return a plain dict with enum values converted to their string .value."""
        raw = asdict(self)
        raw["anomaly_type"] = self.anomaly_type.value
        raw["severity"] = self.severity.value
        return raw
