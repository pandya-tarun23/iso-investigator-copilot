import pytest

from src.rules import _check_sr2026_address, run_rules


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _clean_payment(**overrides):
    base = {
        "msg_type": "pacs.008",
        "amount": 15000,
        "currency": "USD",
        "debtor_name": "Acme Corp",
        "creditor_name": "Beta GmbH",
        "debtor_country": "GB",
        "creditor_country": "DE",
        "purpose_code": "GDDS",
        "remittance_info": "Invoice INV-2024-001 for machinery parts",
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# SR2026 address classification
# ---------------------------------------------------------------------------

def test_unstructured_address_fires_high_error():
    """AdrLine only, no TwnNm/Ctry — XSD-valid but forbidden by CBPR+ SR2026."""
    addr = {"TwnNm": "", "Ctry": "", "AdrLine": ["P.O. Box 123, Dubai"]}
    finding = _check_sr2026_address(addr, "Debtor")
    assert finding is not None
    assert finding.code == "SR2026_UNSTRUCTURED_ADDR"
    assert finding.severity == "HIGH"
    assert "XSD-valid" in finding.message


def test_hybrid_address_within_cap_is_compliant():
    """TwnNm + Ctry + one AdrLine is the allowed hybrid form — should produce no finding."""
    addr = {"TwnNm": "London", "Ctry": "GB", "AdrLine": ["10 King Street"]}
    assert _check_sr2026_address(addr, "Creditor") is None


def test_fully_structured_address_is_compliant():
    """TwnNm + Ctry, no AdrLine — best-practice structured form."""
    addr = {"TwnNm": "Frankfurt", "Ctry": "DE", "AdrLine": []}
    assert _check_sr2026_address(addr, "Debtor") is None


def test_hybrid_overflow_exceeds_two_adrline_cap():
    """TwnNm + Ctry present but three AdrLine elements — violates CBPR+ hybrid cap."""
    addr = {"TwnNm": "Dubai", "Ctry": "AE", "AdrLine": ["Suite 501", "Tower B", "Business Bay"]}
    finding = _check_sr2026_address(addr, "Creditor")
    assert finding is not None
    assert finding.code == "SR2026_HYBRID_OVERFLOW"
    assert finding.severity == "MED"


def test_min_gate_ctry_only_fires_med_warning():
    """Ctry present but TwnNm absent — minimum gate (TwnNm AND Ctry) not met."""
    addr = {"TwnNm": "", "Ctry": "AE", "AdrLine": []}
    finding = _check_sr2026_address(addr, "Debtor")
    assert finding is not None
    assert finding.code == "SR2026_ADDR_MIN_GATE"
    assert "TwnNm" in finding.message


def test_empty_address_block_returns_no_finding():
    """Absent/empty PstlAdr block: SR2026 rule stays silent; missing-field rules handle it."""
    addr = {"TwnNm": "", "Ctry": "", "AdrLine": []}
    assert _check_sr2026_address(addr, "Debtor") is None


# ---------------------------------------------------------------------------
# run_rules integration
# ---------------------------------------------------------------------------

def test_clean_payment_scores_zero():
    findings, score = run_rules(_clean_payment())
    assert findings == []
    assert score == 0


def test_high_risk_corridor_fires():
    payment = _clean_payment(debtor_country="AE", creditor_country="IR")
    findings, _ = run_rules(payment)
    assert any(f.code == "HIGH_RISK_CORRIDOR" for f in findings)


def test_sr2026_unstructured_addr_surfaces_through_run_rules():
    """SR2026 rule fires end-to-end when address data is present in the payload."""
    payment = _clean_payment(
        debtor_address={"TwnNm": "", "Ctry": "", "AdrLine": ["123 Main Street, Dubai"]}
    )
    findings, _ = run_rules(payment)
    assert any(f.code == "SR2026_UNSTRUCTURED_ADDR" for f in findings)


def test_score_clamped_at_100():
    """Many rule violations must not push score above 100."""
    payment = {
        "msg_type": "",
        "amount": "bad",
        "currency": "",
        "debtor_name": "",
        "creditor_name": "",
        "debtor_country": "AE",
        "creditor_country": "IR",
        "purpose_code": "",
        "remittance_info": "",
        "debtor_address": {"TwnNm": "", "Ctry": "", "AdrLine": ["unstructured"]},
    }
    _, score = run_rules(payment)
    assert score <= 100
