import json
import os
from pathlib import Path

import streamlit as st

from src.rules import run_rules, score_to_rating
from src.llm_openai import generate_analyst_note
from src.parser import parse_input_to_payload  # must return (payload, input_format, missing_fields)


# -----------------------------
# Page configuration
# -----------------------------
st.set_page_config(page_title="ISO 20022 Investigator Copilot", layout="wide")
st.title("ISO 20022 Payment Investigator Copilot")
st.caption("Hybrid demo: deterministic rules + explainability + JSON/XML ingestion + optional LLM analyst narrative")


# -----------------------------
# Session state (critical for buttons to work)
# -----------------------------
if "input_text" not in st.session_state:
    st.session_state["input_text"] = ""


# -----------------------------
# Load JSONL sample payments
# -----------------------------
data_path = Path("data/sample_payments.jsonl")
samples = []

if data_path.exists():
    with data_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    samples.append(json.loads(line))
                except Exception:
                    pass


# -----------------------------
# Load XML sample files
# -----------------------------
xml_dir = Path("data/xml_samples")
xml_files = sorted(list(xml_dir.glob("*.xml"))) if xml_dir.exists() else []


# -----------------------------
# Sidebar controls
# -----------------------------
st.sidebar.header("Input Loaders")

# JSON sample selector
sample_idx = None
if samples:
    json_labels = [
        f"{i+1}. {s.get('msg_type','?')} | {s.get('debtor_country','?')} → {s.get('creditor_country','?')} | "
        f"{s.get('amount','?')} {s.get('currency','?')}"
        for i, s in enumerate(samples)
    ]
    sample_idx = st.sidebar.selectbox(
        "Choose a JSON sample",
        list(range(len(samples))),
        format_func=lambda i: json_labels[i]
    )

    if st.sidebar.button("Load selected JSON sample"):
        st.session_state["input_text"] = json.dumps(samples[sample_idx], indent=2)
        st.sidebar.success("Loaded JSON sample into input.")
else:
    st.sidebar.caption("No JSONL samples found in data/sample_payments.jsonl")

st.sidebar.markdown("---")

# XML sample selector
st.sidebar.subheader("XML Samples")
selected_xml_path = None
if xml_files:
    selected_xml_path = st.sidebar.selectbox(
        "Choose an XML file",
        xml_files,
        format_func=lambda p: p.name
    )

    if st.sidebar.button("Load selected XML file"):
        st.session_state["input_text"] = selected_xml_path.read_text(encoding="utf-8")
        st.sidebar.success(f"Loaded XML: {selected_xml_path.name}")
else:
    st.sidebar.caption("No XML files found. Put files in data/xml_samples/*.xml")

st.sidebar.markdown("---")

# LLM toggle
use_llm = st.sidebar.checkbox("Use AI analyst narrative (OpenAI)", value=False)
model_default = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
model_name = st.sidebar.text_input("Model (env OPENAI_MODEL)", value=model_default)


# -----------------------------
# Quick Demo Scenarios (one-click)
# -----------------------------
st.markdown("### Quick Demo Scenarios")

d1, d2, d3 = st.columns(3)

with d1:
    if st.button("✅ Clean STP (JSON)"):
        st.session_state["input_text"] = json.dumps({
            "msg_type": "pacs.008",
            "amount": 25000,
            "currency": "USD",
            "debtor_name": "ABC Trading LLC",
            "creditor_name": "XYZ Supplies Ltd",
            "debtor_country": "AE",
            "creditor_country": "GB",
            "purpose_code": "GDDS",
            "remittance_info": "Payment for goods invoice 98331",
            "intermediary_bics": ["ABCDAEADXXX"],
            "charges": "SHA",
        }, indent=2)

with d2:
    if st.button("🛠 Repair Case (JSON)"):
        st.session_state["input_text"] = json.dumps({
            "msg_type": "pacs.008",
            "amount": 12000,
            "currency": "EUR",
            "debtor_name": "Blue Ocean FZE",
            "creditor_name": "Sigma Services",
            "debtor_country": "AE",
            "creditor_country": "FR",
            "purpose_code": "",
            "remittance_info": "",
            "intermediary_bics": [],
            "charges": "SHA",
        }, indent=2)

with d3:
    if st.button("🚨 Investigate Case (JSON)"):
        st.session_state["input_text"] = json.dumps({
            "msg_type": "pacs.008",
            "amount": 310000,
            "currency": "USD",
            "debtor_name": "Cash Solutions Ltd",
            "creditor_name": "Offshore Services Inc",
            "debtor_country": "AE",
            "creditor_country": "IR",
            "purpose_code": "OTHR",
            "remittance_info": "consulting",
            "intermediary_bics": ["IRVTIRTHXXX"],
            "charges": "OUR",
        }, indent=2)


# -----------------------------
# Main input box (bind to session_state)
# -----------------------------
raw_input = st.text_area(
    "Payment Input (paste JSON or ISO 20022 XML)",
    key="input_text",
    height=320
)


# -----------------------------
# Shared state
# -----------------------------
payload = None
input_format = None
missing_fields = []
findings = []
score = 0
rating = None

col1, col2 = st.columns(2)


# -----------------------------
# LEFT: Parse + rules + explainability
# -----------------------------
with col1:
    st.subheader("Rule Findings & Explainability")

    try:
        payload, input_format, missing_fields = parse_input_to_payload(raw_input)

        st.caption(f"Detected input format: **{input_format.upper()}**")

        # If XML, show missing extraction (validation)
        if input_format == "xml" and missing_fields:
            st.warning("Missing data in XML (not extracted): " + ", ".join(missing_fields))

        findings, score = run_rules(payload)
        rating = score_to_rating(score)

        st.metric("Risk Rating", rating, f"{score}/100")

        if not findings:
            st.success("No issues detected by current rule set.")
        else:
            for f in findings:
                if f.severity == "HIGH":
                    st.error(f"[{f.code}] {f.message}")
                elif f.severity == "MED":
                    st.warning(f"[{f.code}] {f.message}")
                else:
                    st.info(f"[{f.code}] {f.message}")

        st.markdown("### Explainability (Risk Drivers)")
        if findings:
            for f in findings:
                st.write(f"• **{f.code}** → +{f.score_impact} risk points ({f.severity})")
        else:
            st.write("No risk drivers identified.")

        st.markdown("### How to Reduce Risk")
        reduction_map = {
            "MISSING_FIELD": "Provide all mandatory ISO 20022 fields",
            "MISSING_PURPOSE": "Add a valid ISO purpose code",
            "MISSING_REMITTANCE": "Provide detailed remittance / invoice reference",
            "WEAK_REMITTANCE": "Improve remittance description with business context",
            "GENERIC_REMITTANCE": "Replace generic remittance with specific details",
            "HIGH_RISK_CORRIDOR": "Attach justification and enhanced KYC/sanctions checks",
            "INVALID_AMOUNT": "Correct amount format",
            "LARGE_VALUE": "Confirm approvals and supporting documents",
            "SR2026_UNSTRUCTURED_ADDR": "Replace unstructured AdrLine address with hybrid (TwnNm + Ctry + ≤2 AdrLine) or fully structured address before 14 Nov 2026",
            "SR2026_ADDR_MIN_GATE": "Add missing TwnNm and/or Ctry to meet CBPR+ SR2026 minimum address gate",
            "SR2026_HYBRID_OVERFLOW": "Reduce AdrLine to maximum 2 lines to comply with CBPR+ SR2026 hybrid address rules",
        }

        if findings:
            for f in findings:
                if f.code in reduction_map:
                    st.write(f"• {reduction_map[f.code]}")
        else:
            st.write("No corrective actions required.")

    except Exception as e:
        st.error(f"Input parse / rule evaluation error: {e}")


# -----------------------------
# RIGHT: Analyst note (LLM or template) + Export
# -----------------------------
with col2:
    st.subheader("Analyst Case Note")

    ai_text = None
    note = None

    if not payload:
        st.info("Provide valid JSON or XML input to generate analyst note.")
    else:
        # Load analyst prompt template
        prompt_path = Path("prompts/analyst_prompt.md")
        analyst_instructions = prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else ""

        if use_llm:
            st.caption("AI narrative is generated from rules + payment fields. Risk decision remains rule-based.")
            try:
                findings_text = "\n".join(
                    [f"- {f.severity} | {f.code} | +{f.score_impact}: {f.message}" for f in findings]
                ) or "- None"

                prompt = f"""{analyst_instructions}

PAYMENT (normalized JSON):
{json.dumps(payload, indent=2)}

RULE FINDINGS:
{findings_text}

RISK RATING:
{rating} (score {score}/100)

INPUT FORMAT:
{input_format}
"""

                with st.spinner("Generating analyst note..."):
                    ai_text = generate_analyst_note(prompt=prompt, model=model_name)

                st.markdown(ai_text)

            except Exception:
                st.warning(
                    "AI analyst narrative is unavailable (quota/billing/model issue). "
                    "Showing template-based note instead."
                )
                use_llm = False  # force fallback to template

        if not use_llm:
            # Template-based note (no LLM)
            note = []
            note.append(f"**Input format:** {input_format.upper() if input_format else 'UNKNOWN'}")
            note.append(f"**Message type:** {payload.get('msg_type')}")
            note.append(f"**Corridor:** {payload.get('debtor_country')} → {payload.get('creditor_country')}")
            note.append(f"**Amount:** {payload.get('amount')} {payload.get('currency')}")
            note.append(f"**Parties:** {payload.get('debtor_name')} → {payload.get('creditor_name')}")
            note.append(f"**Risk rating:** {rating} ({score}/100)")

            if input_format == "xml" and missing_fields:
                note.append("**Missing data in XML (not extracted):** " + ", ".join(missing_fields))

            if findings:
                note.append("**Key findings:**")
                for f in findings:
                    note.append(f"- {f.severity}: {f.message}")
            else:
                note.append("**Key findings:** None")

            note.append("**Recommended next actions:**")
            reduction_map = {
                "MISSING_FIELD": "Provide all mandatory ISO 20022 fields",
                "MISSING_PURPOSE": "Add a valid ISO purpose code",
                "MISSING_REMITTANCE": "Provide detailed remittance / invoice reference",
                "WEAK_REMITTANCE": "Improve remittance description with business context",
                "GENERIC_REMITTANCE": "Replace generic remittance with specific details",
                "HIGH_RISK_CORRIDOR": "Attach justification and enhanced KYC/sanctions checks",
                "INVALID_AMOUNT": "Correct amount format",
                "LARGE_VALUE": "Confirm approvals and supporting documents",
                "SR2026_UNSTRUCTURED_ADDR": "Replace unstructured AdrLine address with hybrid (TwnNm + Ctry + ≤2 AdrLine) or fully structured address before 14 Nov 2026",
                "SR2026_ADDR_MIN_GATE": "Add missing TwnNm and/or Ctry to meet CBPR+ SR2026 minimum address gate",
                "SR2026_HYBRID_OVERFLOW": "Reduce AdrLine to maximum 2 lines to comply with CBPR+ SR2026 hybrid address rules",
            }

            if findings:
                for f in findings:
                    if f.code in reduction_map:
                        note.append(f"- {reduction_map[f.code]}")
            else:
                note.append("- Proceed with STP")

            st.markdown("\n".join(note))

    # Export section (always visible when payload is valid)
    if payload:
        st.markdown("---")
        st.subheader("Export")

        if ai_text:
            export_text = ai_text
        elif note:
            export_text = "\n".join(note)
        else:
            export_text = ""

        st.download_button(
            label="Download Case Note (.txt)",
            data=export_text,
            file_name="case_note.txt",
            mime="text/plain"
        )
