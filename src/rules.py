from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


# -----------------------------
# Data structure
# -----------------------------
@dataclass
class Finding:
    code: str
    severity: str   # LOW | MED | HIGH
    message: str
    score_impact: int


# -----------------------------
# Configuration (demo values)
# -----------------------------
HIGH_RISK_CORRIDORS = {
    ("AE", "IR"),
    ("AE", "RU"),
    ("AE", "SY"),
    ("AE", "KP"),
}

GENERIC_REMITTANCE_VALUES = {
    "payment",
    "transfer",
    "invoice",
    "funds",
    "misc",
    "na",
    "n/a",
}


# CBPR+ SR2026 migration deadline — unstructured addresses forbidden after this date.
_CBPR_SR2026_DATE = "14 Nov 2026"


# -----------------------------
# Helpers
# -----------------------------
def normalize(value: Any) -> str:
    return str(value or "").strip().lower()


def _check_sr2026_address(addr: Dict[str, Any], party: str) -> Optional[Finding]:
    """
    Classify a PstlAdr block against CBPR+ SR2026 usage guidelines.

    The pacs.008 XSD still permits pure unstructured AdrLine, but CBPR+ usage
    rules forbid relying on it after 14 Nov 2026.  Passing XSD validation does
    NOT mean the message is SR2026-ready — this function makes that gap explicit.

    Classification:
      unstructured  (AdrLine present, no TwnNm, no Ctry)      → ERROR
      min-gate miss (AdrLine present but TwnNm or Ctry absent) → MED
      hybrid-overflow (TwnNm+Ctry, AdrLine > 2)               → MED
      hybrid / structured (TwnNm+Ctry, AdrLine ≤ 2)           → compliant (None)
      empty block                                              → None (missing-field rules handle it)
    """
    if not addr:
        return None

    has_town = bool(addr.get("TwnNm", "").strip())
    has_ctry = bool(addr.get("Ctry", "").strip())
    adr_lines: List[str] = addr.get("AdrLine", [])

    if not has_town and not has_ctry and not adr_lines:
        return None  # address block absent — missing-field rules already flag this

    if not (has_town and has_ctry):
        # Minimum gate not met.  Distinguish severity: pure unstructured (AdrLine,
        # no TwnNm, no Ctry) is forbidden post-SR2026; partial structured is a
        # warning that the minimum gate (TwnNm AND Ctry) isn't satisfied.
        if adr_lines and not has_town and not has_ctry:
            return Finding(
                code="SR2026_UNSTRUCTURED_ADDR",
                severity="HIGH",
                message=(
                    f"{party} address is unstructured (AdrLine only, no TwnNm/Ctry). "
                    f"XSD-valid but non-compliant with CBPR+ SR2026 usage rules "
                    f"effective {_CBPR_SR2026_DATE}."
                ),
                score_impact=20,
            )
        missing = [f for f, present in [("TwnNm", has_town), ("Ctry", has_ctry)] if not present]
        return Finding(
            code="SR2026_ADDR_MIN_GATE",
            severity="MED",
            message=(
                f"{party} address missing {'/'.join(missing)}; "
                f"CBPR+ SR2026 minimum gate requires both TwnNm and Ctry "
                f"(effective {_CBPR_SR2026_DATE})."
            ),
            score_impact=10,
        )

    if len(adr_lines) > 2:
        # TwnNm + Ctry present but hybrid AdrLine cap exceeded
        return Finding(
            code="SR2026_HYBRID_OVERFLOW",
            severity="MED",
            message=(
                f"{party} hybrid address has {len(adr_lines)} AdrLine elements; "
                f"CBPR+ SR2026 permits max 2 in hybrid mode "
                f"(effective {_CBPR_SR2026_DATE})."
            ),
            score_impact=8,
        )

    # TwnNm + Ctry present, AdrLine ≤ 2 → hybrid or fully structured → compliant
    return None


# -----------------------------
# Rules engine
# -----------------------------
def run_rules(payment: Dict[str, Any]) -> Tuple[List[Finding], int]:
    findings: List[Finding] = []
    score = 0

    # 1️⃣ Mandatory fields
    mandatory_fields = [
        "msg_type",
        "amount",
        "currency",
        "debtor_name",
        "creditor_name",
        "debtor_country",
        "creditor_country",
    ]

    for field in mandatory_fields:
        if not normalize(payment.get(field)):
            impact = 15
            findings.append(
                Finding(
                    code="MISSING_FIELD",
                    severity="HIGH",
                    message=f"Missing mandatory field: {field}",
                    score_impact=impact,
                )
            )
            score += impact

    # 2️⃣ Purpose code
    if not normalize(payment.get("purpose_code")):
        impact = 12
        findings.append(
            Finding(
                code="MISSING_PURPOSE",
                severity="MED",
                message="Purpose code is missing (likely repair required)",
                score_impact=impact,
            )
        )
        score += impact

    # 3️⃣ Remittance quality
    remittance = normalize(payment.get("remittance_info"))

    if not remittance:
        impact = 12
        findings.append(
            Finding(
                code="MISSING_REMITTANCE",
                severity="MED",
                message="Remittance information is missing",
                score_impact=impact,
            )
        )
        score += impact
    else:
        if len(remittance) < 10:
            impact = 8
            findings.append(
                Finding(
                    code="WEAK_REMITTANCE",
                    severity="MED",
                    message="Remittance information is too short",
                    score_impact=impact,
                )
            )
            score += impact

        if remittance in GENERIC_REMITTANCE_VALUES:
            impact = 8
            findings.append(
                Finding(
                    code="GENERIC_REMITTANCE",
                    severity="MED",
                    message="Remittance information is too generic",
                    score_impact=impact,
                )
            )
            score += impact

    # 4️⃣ Corridor risk
    debtor_country = normalize(payment.get("debtor_country")).upper()
    creditor_country = normalize(payment.get("creditor_country")).upper()

    if (debtor_country, creditor_country) in HIGH_RISK_CORRIDORS:
        impact = 20
        findings.append(
            Finding(
                code="HIGH_RISK_CORRIDOR",
                severity="HIGH",
                message=f"High-risk corridor detected: {debtor_country} → {creditor_country}",
                score_impact=impact,
            )
        )
        score += impact

    # 5️⃣ Amount checks
    try:
        amount = float(payment.get("amount") or 0)
    except Exception:
        impact = 20
        findings.append(
            Finding(
                code="INVALID_AMOUNT",
                severity="HIGH",
                message="Amount is not numeric",
                score_impact=impact,
            )
        )
        score += impact
        amount = 0

    if amount >= 100000:
        impact = 10
        findings.append(
            Finding(
                code="LARGE_VALUE",
                severity="MED",
                message="Large value payment (enhanced checks recommended)",
                score_impact=impact,
            )
        )
        score += impact

    # 6️⃣ SR2026 address compliance (only fires when address data was extracted from XML)
    for addr_key, party_label in [("debtor_address", "Debtor"), ("creditor_address", "Creditor")]:
        addr = payment.get(addr_key)
        if addr:
            finding = _check_sr2026_address(addr, party_label)
            if finding:
                findings.append(finding)
                score += finding.score_impact

    # Clamp score
    score = max(0, min(100, score))
    return findings, score


# -----------------------------
# Score → Rating
# -----------------------------
def score_to_rating(score: int) -> str:
    if score <= 20:
        return "LOW"
    elif score <= 50:
        return "MEDIUM"
    else:
        return "HIGH"
