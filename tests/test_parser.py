import pytest

from src.parser import parse_pacs008_xml_strict
from src.rules import run_rules


# ---------------------------------------------------------------------------
# Fixtures — inline XML strings (no file I/O, no licensed schemas)
# ---------------------------------------------------------------------------

_VALID_PACS008 = """
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08">
  <FIToFICstmrCdtTrf>
    <CdtTrfTxInf>
      <IntrBkSttlmAmt Ccy="USD">50000</IntrBkSttlmAmt>
      <ChrgBr>SHA</ChrgBr>
      <Dbtr>
        <Nm>Test Sender</Nm>
        <PstlAdr>
          <TwnNm>Dubai</TwnNm>
          <Ctry>AE</Ctry>
        </PstlAdr>
      </Dbtr>
      <Cdtr>
        <Nm>Test Receiver</Nm>
        <PstlAdr>
          <TwnNm>London</TwnNm>
          <Ctry>GB</Ctry>
        </PstlAdr>
      </Cdtr>
      <Purp><Cd>GDDS</Cd></Purp>
      <RmtInf><Ustrd>Invoice INV-9900 for goods shipment</Ustrd></RmtInf>
    </CdtTrfTxInf>
  </FIToFICstmrCdtTrf>
</Document>
"""

# Debtor has a pure unstructured address (AdrLine only); creditor is structured.
_UNSTRUCTURED_DEBTOR_XML = """
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08">
  <FIToFICstmrCdtTrf>
    <CdtTrfTxInf>
      <IntrBkSttlmAmt Ccy="EUR">25000</IntrBkSttlmAmt>
      <Dbtr>
        <Nm>Sender Ltd</Nm>
        <PstlAdr>
          <AdrLine>P.O. Box 123 Dubai UAE</AdrLine>
        </PstlAdr>
      </Dbtr>
      <Cdtr>
        <Nm>Receiver SA</Nm>
        <PstlAdr>
          <TwnNm>Paris</TwnNm>
          <Ctry>FR</Ctry>
        </PstlAdr>
      </Cdtr>
      <Purp><Cd>SERV</Cd></Purp>
      <RmtInf><Ustrd>Services rendered per consulting contract</Ustrd></RmtInf>
    </CdtTrfTxInf>
  </FIToFICstmrCdtTrf>
</Document>
"""

# SWIFT transport envelope wrapping the pacs.008 Document.
_ENVELOPE_WRAPPED_XML = """
<Envelope xmlns="urn:swift:xsd:envelope">
  <Document xmlns:pacs="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08">
    <FIToFICstmrCdtTrf>
      <CdtTrfTxInf>
        <IntrBkSttlmAmt Ccy="GBP">75000</IntrBkSttlmAmt>
        <Dbtr>
          <Nm>Envelope Sender</Nm>
          <PstlAdr><TwnNm>Amsterdam</TwnNm><Ctry>NL</Ctry></PstlAdr>
        </Dbtr>
        <Cdtr>
          <Nm>Envelope Receiver</Nm>
          <PstlAdr><TwnNm>Brussels</TwnNm><Ctry>BE</Ctry></PstlAdr>
        </Cdtr>
        <Purp><Cd>TRAD</Cd></Purp>
        <RmtInf><Ustrd>Invoice 55001 trade settlement</Ustrd></RmtInf>
      </CdtTrfTxInf>
    </FIToFICstmrCdtTrf>
  </Document>
</Envelope>
"""


# ---------------------------------------------------------------------------
# Parser unit tests
# ---------------------------------------------------------------------------

def test_malformed_xml_raises_value_error():
    with pytest.raises(ValueError, match="Malformed XML"):
        parse_pacs008_xml_strict("<unclosed")


def test_msg_type_detected_from_namespace_not_string_match():
    """msg_type comes from the namespace URI, not a hardcoded substring."""
    payload = parse_pacs008_xml_strict(_VALID_PACS008)
    assert payload["msg_type"] == "pacs.008"


def test_structured_postal_addresses_extracted():
    payload = parse_pacs008_xml_strict(_VALID_PACS008)
    assert payload["debtor_address"]["TwnNm"] == "Dubai"
    assert payload["debtor_address"]["Ctry"] == "AE"
    assert payload["debtor_address"]["AdrLine"] == []
    assert payload["creditor_address"]["TwnNm"] == "London"
    assert payload["creditor_address"]["Ctry"] == "GB"


def test_envelope_wrapped_xml_parses_correctly():
    """SWIFT transport envelope must not break field extraction."""
    payload = parse_pacs008_xml_strict(_ENVELOPE_WRAPPED_XML)
    assert payload["msg_type"] == "pacs.008"
    assert payload["debtor_name"] == "Envelope Sender"
    assert payload["debtor_country"] == "NL"
    assert payload["creditor_country"] == "BE"
    assert payload["amount"] == "75000"


def test_unstructured_debtor_triggers_sr2026_end_to_end():
    """Parsing + rules pipeline: unstructured debtor address must surface as ERROR."""
    payload = parse_pacs008_xml_strict(_UNSTRUCTURED_DEBTOR_XML)
    findings, _ = run_rules(payload)
    codes = [f.code for f in findings]
    assert "SR2026_UNSTRUCTURED_ADDR" in codes


def test_valid_message_has_no_sr2026_findings():
    """Clean structured addresses must produce zero SR2026 findings."""
    payload = parse_pacs008_xml_strict(_VALID_PACS008)
    findings, _ = run_rules(payload)
    sr2026_codes = [f.code for f in findings if f.code.startswith("SR2026")]
    assert sr2026_codes == []
