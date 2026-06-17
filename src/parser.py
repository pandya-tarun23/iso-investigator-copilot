import json
from typing import Any, Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET


REQUIRED_FIELDS = [
    "msg_type",
    "amount",
    "currency",
    "debtor_name",
    "creditor_name",
    "debtor_country",
    "creditor_country",
    "purpose_code",
    "remittance_info",
]


def detect_format(text: str) -> str:
    t = (text or "").lstrip()
    return "xml" if t.startswith("<") else "json"


def parse_input_to_payload(raw: str) -> Tuple[Dict[str, Any], str, List[str]]:
    """
    Returns:
      payload: dict in your internal schema
      input_format: "json" or "xml"
      missing_fields: list of missing fields after parsing
    """
    fmt = detect_format(raw)

    if fmt == "json":
        payload = json.loads(raw)
        missing = validate_payload(payload)
        return payload, "json", missing

    payload = parse_pacs008_xml_strict(raw)
    missing = validate_payload(payload)
    return payload, "xml", missing


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _get_ns(tag: str) -> str:
    """Return the namespace URI from Clark notation {ns}local, or ''."""
    if "}" in tag:
        return tag.split("}", 1)[0].lstrip("{")
    return ""


def _find_path_text(root: ET.Element, path: List[str]) -> str:
    """
    Strict path traversal by local tag name (namespace ignored).
    Example path: ["FIToFICstmrCdtTrf","CdtTrfTxInf","Dbtr","Nm"]
    If any node missing => returns ""
    """
    current_nodes = [root]
    for step in path:
        next_nodes = []
        for node in current_nodes:
            for child in list(node):
                if _strip_ns(child.tag) == step:
                    next_nodes.append(child)
        if not next_nodes:
            return ""
        current_nodes = next_nodes

    # Return first text found in final nodes
    for node in current_nodes:
        if node.text and node.text.strip():
            return node.text.strip()
    return ""


def _find_node(root: ET.Element, path: List[str]) -> Optional[ET.Element]:
    """Return the first element matching the path (namespace-agnostic), or None."""
    current = [root]
    for step in path:
        nxt = []
        for node in current:
            for child in list(node):
                if _strip_ns(child.tag) == step:
                    nxt.append(child)
        if not nxt:
            return None
        current = nxt
    return current[0] if current else None


def _find_amount_currency_strict(root: ET.Element) -> Tuple[str, str]:
    """
    Strict search under pacs.008 main path for IntrBkSttlmAmt or InstdAmt.
    Returns (amount, currency)
    """
    # Common pacs.008-ish area: .../CdtTrfTxInf/IntrBkSttlmAmt
    amt_el = None
    for el in root.iter():
        local = _strip_ns(el.tag)
        if local in {"IntrBkSttlmAmt", "InstdAmt"}:
            amt_el = el
            break
    if amt_el is None:
        return "", ""
    amt = (amt_el.text or "").strip()
    ccy = amt_el.attrib.get("Ccy", "") or amt_el.attrib.get("ccy", "")
    return amt, ccy


_PACS008_NS_PREFIX = "urn:iso:std:iso:20022:tech:xsd:pacs.008"


def _detect_msg_type(root: ET.Element) -> str:
    """
    Detect the ISO 20022 message type by root element name and namespace.
    Checks root directly, then iterates the tree — handles SWIFT envelope wrappers
    where the pacs.008 namespace is declared on an inner Document element.
    Returns 'pacs.008' when detected, 'unknown' otherwise.
    """
    for el in [root, *root.iter()]:
        local = _strip_ns(el.tag)
        ns = _get_ns(el.tag)
        if local == "FIToFICstmrCdtTrf":
            return "pacs.008"
        if ns.startswith(_PACS008_NS_PREFIX):
            return "pacs.008"
    return "unknown"


def _extract_postal_address(party_node: ET.Element) -> Dict[str, Any]:
    """
    Extract PstlAdr sub-fields from a party element (Dbtr or Cdtr).
    Returns dict with TwnNm, Ctry, and AdrLine list for SR2026 address classification.
    """
    pstl: Optional[ET.Element] = None
    for child in party_node:
        if _strip_ns(child.tag) == "PstlAdr":
            pstl = child
            break
    if pstl is None:
        return {"TwnNm": "", "Ctry": "", "AdrLine": []}
    addr: Dict[str, Any] = {"TwnNm": "", "Ctry": "", "AdrLine": []}
    for child in pstl:
        local = _strip_ns(child.tag)
        text = (child.text or "").strip()
        if local == "TwnNm":
            addr["TwnNm"] = text
        elif local == "Ctry":
            addr["Ctry"] = text.upper()
        elif local == "AdrLine" and text:
            addr["AdrLine"].append(text)
    return addr


def parse_pacs008_xml_strict(xml_text: str) -> Dict[str, Any]:
    try:
        root = ET.fromstring(xml_text.strip())
    except ET.ParseError as exc:
        raise ValueError(f"Malformed XML: {exc}") from exc

    # Detect message type from root element and namespace (not a substring check).
    msg_type = _detect_msg_type(root)

    # If a SWIFT/transport envelope wraps the payload, descend to <Document>.
    doc_root = root
    for el in root.iter():
        if _strip_ns(el.tag) == "Document":
            doc_root = el
            break

    payload: Dict[str, Any] = {
        "msg_type": msg_type,
        "amount": "",
        "currency": "",
        "debtor_name": "",
        "creditor_name": "",
        "debtor_country": "",
        "creditor_country": "",
        "purpose_code": "",
        "remittance_info": "",
        "intermediary_bics": [],
        "charges": "",
        "debtor_address": {},
        "creditor_address": {},
    }

    amt, ccy = _find_amount_currency_strict(doc_root)
    payload["amount"] = amt
    payload["currency"] = ccy

    payload["debtor_name"] = _find_path_text(doc_root, ["FIToFICstmrCdtTrf", "CdtTrfTxInf", "Dbtr", "Nm"])
    payload["creditor_name"] = _find_path_text(doc_root, ["FIToFICstmrCdtTrf", "CdtTrfTxInf", "Cdtr", "Nm"])

    payload["debtor_country"] = _find_path_text(doc_root, ["FIToFICstmrCdtTrf", "CdtTrfTxInf", "Dbtr", "PstlAdr", "Ctry"]).upper()
    payload["creditor_country"] = _find_path_text(doc_root, ["FIToFICstmrCdtTrf", "CdtTrfTxInf", "Cdtr", "PstlAdr", "Ctry"]).upper()

    # Extract full postal address blocks for SR2026 compliance checking.
    dbtr_node = _find_node(doc_root, ["FIToFICstmrCdtTrf", "CdtTrfTxInf", "Dbtr"])
    if dbtr_node is not None:
        payload["debtor_address"] = _extract_postal_address(dbtr_node)

    cdtr_node = _find_node(doc_root, ["FIToFICstmrCdtTrf", "CdtTrfTxInf", "Cdtr"])
    if cdtr_node is not None:
        payload["creditor_address"] = _extract_postal_address(cdtr_node)

    payload["purpose_code"] = _find_path_text(doc_root, ["FIToFICstmrCdtTrf", "CdtTrfTxInf", "Purp", "Cd"])
    payload["remittance_info"] = _find_path_text(doc_root, ["FIToFICstmrCdtTrf", "CdtTrfTxInf", "RmtInf", "Ustrd"])
    payload["charges"] = _find_path_text(doc_root, ["FIToFICstmrCdtTrf", "CdtTrfTxInf", "ChrgBr"])

    bics = []
    for el in doc_root.iter():
        if _strip_ns(el.tag) == "BICFI" and el.text and el.text.strip():
            bics.append(el.text.strip())
    payload["intermediary_bics"] = list(dict.fromkeys(bics))

    return payload



def validate_payload(payload: Dict[str, Any]) -> List[str]:
    missing = []
    for k in REQUIRED_FIELDS:
        v = payload.get(k, "")
        if v is None:
            missing.append(k)
        elif isinstance(v, str) and not v.strip():
            missing.append(k)
    return missing
