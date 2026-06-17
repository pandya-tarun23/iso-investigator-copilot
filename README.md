📌 ISO 20022 Payment Investigator Copilot
Overview

The ISO 20022 Payment Investigator Copilot is a prototype application that demonstrates how banks can combine deterministic rules, explainability, and AI-assisted narratives to investigate cross-border payments safely and transparently.

The system supports both JSON and ISO 20022 XML inputs, normalizes them into a common internal schema, applies compliance rules, and generates analyst-ready outputs.

Key Features

✅ Supports ISO 20022 XML (pacs.008-style) and JSON

✅ Automatic format detection (XML vs JSON)

✅ Deterministic rules-based risk scoring

✅ Explainability: shows which rules triggered and why

✅ Remediation guidance for operations teams

✅ Optional AI-generated analyst narrative (LLM-assisted, not decision-making)

✅ Graceful fallback when AI quota/billing is unavailable

✅ One-click demo scenarios (STP, Repair, Investigation)

✅ Exportable case notes for audit and operations

Architecture (High Level)
Input (JSON / XML)
        ↓
Parser Layer
(JSON / ISO 20022 XML → normalized dict)
        ↓
Rules Engine (rules.py)
(Deterministic risk & findings)
        ↓
Explainability & Remediation
        ↓
Optional AI Narrative (LLM)
(Analyst note only – no decisions)

Design Principles

AI never makes compliance decisions

Rules are transparent, auditable, and explainable

XML ingestion is strict (no guessing)

Missing data in XML is explicitly highlighted

Clear separation of concerns:

parser.py → ingestion & normalization

rules.py → compliance logic

app.py → orchestration & UI

analyst_prompt.md → AI behavior control

llm_openai.py → AI connector

Folder Structure
iso-investigator-copilot/
│
├── app.py
├── README.md
├── data/
│   ├── sample_payments.jsonl
│   └── xml_samples/
│       └── pacs008_sample.xml
├── prompts/
│   └── analyst_prompt.md
└── src/
    ├── parser.py
    ├── rules.py
    ├── llm_openai.py
    └── __init__.py

How to Run
pip install streamlit openai
python -m streamlit run app.py


(Optional for AI narrative)

setx OPENAI_API_KEY "your_api_key"
setx OPENAI_MODEL "gpt-4o-mini"

What This Project Demonstrates

Practical understanding of ISO 20022 payment flows

Safe and governed use of AI in banking

Explainable decision-making aligned with regulatory expectations

Real-world handling of XML envelopes and transport wrappers

Production-style Streamlit application design

Disclaimer

This project uses synthetic data only.
No real customer or bank data is used.