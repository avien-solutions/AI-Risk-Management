# AI Risk Assessment Tool

A Streamlit app (and companion CLI) that combines the **AIThreatTaxonomy** (9 AI-specific
threat domains, aligned to NIST AI RMF / ISO 42001 / OWASP LLM Top 10) with a **Monte
Carlo loss-quantification model** (built on this repo's `IDACase`) into one workflow:
pick an AI threat, estimate its loss bounds and likelihood, get Value-at-Risk / CVaR for
both the inherent and post-mitigation ("residual") risk, and log it to a running risk
register you can export as a polished **Excel register** or a structured **Word risk
treatment plan**.

**Live app**: https://avien-ai-risk-assessment.streamlit.app (password-protected)

## Structure

- `risk_core.py` -- shared logic: taxonomy data, the Monte Carlo simulation, the risk
  register, and the Excel/Word exporters. No UI code; this is what's unit-tested.
- `app.py` -- the Streamlit UI. Run with `streamlit run app.py`.
- `ai_risk_assessment.py` -- an interactive CLI wrapper around the same `risk_core`
  logic, for scripting/batch use without a browser. Run with `python ai_risk_assessment.py`.
- `tests/` -- pytest suite covering the simulation math (including a regression test for
  a confidence-level bug that used to blow up results for wide loss ranges), the
  register I/O, and the Excel/Word exports.

## Local setup

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\streamlit run app.py
```

Opens at `http://localhost:8501`. To also run the test suite:

```bash
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\pytest tests/
```

To password-protect a local or deployed instance, set `APP_PASSWORD` in
`.streamlit/secrets.toml` (see `.streamlit/secrets.toml.example`) -- without it, the app
is open.

## Attribution

This is a fork of Prof. Hernan Huwyler's
[HernanHuwylerRiskManagement](https://github.com/hwyler/HernanHuwylerRiskManagement)
repository, used here with permission for internal use. The AI Risk Assessment Tool is
built directly on top of his original `IDACase` Monte Carlo model and `AIThreatTaxonomy`
document (both included unmodified in this repo) -- see the license notice below, which
still applies to that original content.

---

Confidentiality and License Notice:

All the code in this repository is developed and owned by Prof. Hernan Huwyler, Academic Director at the IE Law School. Unauthorized use, distribution, or modification without prior written consent is strictly prohibited. Any use of this code must comply with all applicable laws and regulations, including data protection and privacy laws. Please refer to the license agreement provided with this code for more information.

Created by: Prof. Hernan Huwyler, IE Business School
