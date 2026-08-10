"""
AI Risk Assessment Tool -- shared core logic
==============================================

Taxonomy data, Monte Carlo simulation, the risk register, and the Excel/Word
exporters -- everything reused by both the Streamlit app (app.py) and the CLI
(ai_risk_assessment.py). Deliberately has no Streamlit and no CLI-input code,
so it's safe and fast to import from tests or other scripts.

Built on top of Prof. Hernan Huwyler's original scripts in this repo
(IDACase, AIThreatTaxonomy) -- adjust the TAXONOMY dict or the RiskModel
defaults as your own assessment needs evolve.
"""

import csv
import importlib.machinery
import importlib.util
import io
import math
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from scipy.stats import norm
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"
REGISTER_PATH = OUTPUT_DIR / "ai_risk_register.csv"

COLUMNS = [
    "timestamp", "domain", "sub_threat", "scenario", "lower", "upper",
    "confidence_level", "events_per_year", "reserve_percentile",
    "mean_loss", "median_loss", "std_loss", "var_95", "cvar_95",
    "loss_at_reserve", "risk_reduction_pct", "residual_var_95", "residual_cvar_95",
    "treatment_strategy", "mitigation_actions",
    "owner", "target_date", "status",
]

TREATMENT_STRATEGIES = ["Mitigate", "Avoid", "Transfer", "Accept"]
STATUSES = ["Open", "In Progress", "Closed"]


# ---------------------------------------------------------------------------
# 1. Load the RiskModel class straight out of the existing IDACase script
#    (it has no .py extension, so we load it by path instead of `import`).
# ---------------------------------------------------------------------------

def load_risk_model():
    loader = importlib.machinery.SourceFileLoader("idacase_module", str(BASE_DIR / "IDACase"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module.RiskModel


# ---------------------------------------------------------------------------
# 2. Taxonomy, condensed from AIThreatTaxonomy, domain -> sub-threats
#    (sub-threat -> one-line scenario description).
# ---------------------------------------------------------------------------

TAXONOMY = {
    "1. Misuse": {
        "Prompt Injection": "Hidden instructions bypass safeguards to execute unintended, malicious actions.",
        "LLM Jailbreaking": "User manipulates prompts to elicit prohibited content or reveal system rules.",
        "Deepfake Generation": "System is used to create convincing, fabricated audio or visual content.",
        "Disinformation Ops": "Model is leveraged to generate false narratives or propaganda at scale.",
        "Bot Abuse": "Automated agents exploit the AI to perform spamming, scraping, or fraud.",
        "Shadow AI Usage": "Employees use unvetted public AI tools, exposing corporate data.",
        "Backdoor Attack": "Produces a specific malicious output when a secret trigger is present in the input.",
    },
    "2. Poisoning": {
        "Targeted Data Poisoning": "Malicious examples are inserted to create a specific, targeted model failure.",
        "Model Backdooring": "A hidden trigger in model input causes a specific, malicious output.",
        "Tainted Open-Source Models": "A pre-trained model from a public hub contains a pre-embedded vulnerability.",
        "Logic Corruption": "Training data is manipulated to teach the model an incorrect, harmful rule.",
        "Poisoned ML Libraries": "A compromised dependency in the MLOps toolchain injects malicious code.",
        "Label Flipping Attacks": "Attackers deliberately mislabel data samples, teaching incorrect decision boundaries.",
        "Gradient Manipulation": "Training updates or gradients are interfered with to degrade convergence or bias learning.",
        "Poisoned Data Augmentation": "Adversaries corrupt synthetic/augmented datasets to amplify vulnerabilities at scale.",
    },
    "3. Privacy": {
        "Model Inversion": "Reconstructing sensitive training data samples (e.g., faces) from model outputs.",
        "Membership Inference": "Determining if a specific individual's data was used in the model's training set.",
        "PII Leakage from LLMs": "Model inadvertently reveals sensitive PII it memorized during training.",
        "Sensitive Data Leakage": "User queries inadvertently cause the model to leak confidential business information.",
        "Inference Eavesdropping": "An attacker observes model inputs/outputs to infer sensitive user information.",
    },
    "4. Adversarial": {
        "Evasion Attacks": "A malicious input is slightly altered to be misclassified by the model.",
        "Adversarial Patch/Image": "A visible pattern is applied to an object to fool a computer vision system.",
        "Model Denial of Service (DoS)": "Crafting inputs that cause extreme computational load, freezing the model.",
        "Query Flooding/Resource Abuse": "Excessive crafted queries degrade predictions and disrupt service availability.",
        "Adversarial Reprogramming": "Crafting inputs that repurpose the model to perform an unintended task.",
        "Oracle and Extraction Attacks": "Querying a model repeatedly to steal its parameters or recreate its logic.",
        "Universal Perturbations": "A single crafted perturbation fools the model across a wide range of inputs/classes.",
        "Adaptive Attacks": "Attackers dynamically adjust inputs based on monitoring feedback to bypass defenses.",
    },
    "5. Biases": {
        "Representational Harm": "Model reinforces negative stereotypes against a protected demographic group.",
        "Allocational Harm": "Model unfairly denies opportunities or resources (e.g., loans, jobs).",
        "Data Imbalance Bias": "Skewed training data causes poor performance for underrepresented groups.",
        "Proxy Discrimination": "Model uses a non-sensitive feature (e.g., zip code) as a proxy for race.",
        "Algorithmic Amplification": "Model magnifies and reinforces existing societal biases present in data.",
    },
    "6. Unreliable Outputs": {
        "Factual Hallucination": "Model generates plausible but entirely incorrect information with high confidence.",
        "Source Fabrication": "Model invents non-existent citations, URLs, or references to support its claims.",
        "Logical Inconsistency": "Model output contains contradictory statements or violates basic reasoning.",
        "Incorrect Summarization": "Key context is lost or misrepresented when summarizing complex documents.",
        "Unsafe Content Generation": "Model generates harmful, toxic, or insecure code without malicious input.",
    },
    "7. Drift": {
        "Concept Drift": "The relationship between inputs and outputs changes (e.g., fraud patterns evolve).",
        "Data Distribution Drift": "The statistical properties of input data change from training to production.",
        "Upstream Data Changes": "Changes in a data pipeline (e.g., a changed API) silently corrupt model inputs.",
        "User Behavior Change": "Users begin interacting with the system in a new way not seen during training.",
        "Feedback Loop Drift": "Model's own outputs influence future inputs, creating a self-reinforcing bias.",
    },
    "8. Supply Chain": {
        "Compromised Pre-trained Model": "A downloaded foundation model contains a hidden backdoor or leak vulnerability.",
        "Vulnerable ML Framework": "Exploiting a known CVE in a core library like TensorFlow or PyTorch.",
        "Insecure Data Feeds/APIs": "An external data source is compromised, feeding malicious data to the system.",
        "Container Image Poisoning": "The container hosting the model is built from a base image with malware.",
        "Compromised Annotation Tools": "Malicious actors compromise a data labeling platform to poison datasets.",
    },
    "9. IP Threat": {
        "Model Extraction/Theft": "An attacker queries the model to create a functionally equivalent clone.",
        "Data Exfiltration": "Exploiting model vulnerabilities to extract large volumes of training data.",
        "Proprietary Logic Theft": "Reconstructing unique business rules or algorithms embedded within the model.",
        "Hyperparameter Stealing": "Using side-channel or timing attacks to infer optimal model configurations.",
        "Watermark Removal": "Adversarially removing an embedded watermark designed to prove model ownership.",
    },
}

# Domain-level "Assessment Tip" text lifted from AIThreatTaxonomy -- used as the
# default suggested mitigation/treatment action for each domain.
ASSESSMENT_TIPS = {
    "1. Misuse": "Focus on robust input validation, output monitoring, rate limiting, and strict acceptable use policies. Define usage monitoring controls and enforce acceptable use policies.",
    "2. Poisoning": "Prioritize data source verification, data pipeline integrity checks, and anomaly detection in training metrics. Monitor provenance and integrity of all training inputs.",
    "3. Privacy": "Assess the necessity of sensitive data; apply privacy-preserving techniques like differential privacy and federated learning. Apply query auditing.",
    "4. Adversarial": "Evaluate model robustness using adversarial testing frameworks and implement input sanitization. Test robustness with red-teaming and adversarial training.",
    "5. Biases": "Conduct fairness audits across demographic groups and establish metrics to quantify and mitigate representational harm.",
    "6. Unreliable Outputs": "Implement fact-checking mechanisms, cite sources, and clearly communicate the probabilistic nature of outputs to users. Validate outputs against verified knowledge bases.",
    "7. Drift": "Establish automated monitoring of data distributions and model performance metrics to trigger alerts and retraining. Deploy drift detection and retraining pipelines.",
    "8. Supply Chain": "Maintain a Bill of Materials (BOM) for AI components and vet third-party assets for known vulnerabilities.",
    "9. IP Threat": "Secure model endpoints with strong access controls, obfuscation, and monitor query patterns for extraction behavior. Watermark models and enforce throttling.",
}


# ---------------------------------------------------------------------------
# 3. Risk register I/O
# ---------------------------------------------------------------------------

def load_register() -> pd.DataFrame:
    if REGISTER_PATH.exists():
        df = pd.read_csv(REGISTER_PATH)
        for col in COLUMNS:
            if col not in df.columns:
                df[col] = ""
        return df[COLUMNS]
    return pd.DataFrame(columns=COLUMNS)


def save_register(df: pd.DataFrame):
    OUTPUT_DIR.mkdir(exist_ok=True)
    df.to_csv(REGISTER_PATH, index=False)


def new_register_row(domain, sub_threat, scenario, lower, upper, confidence_level,
                      events, reserve, model, risk_reduction_pct, residual_model,
                      treatment_strategy, mitigation_actions, owner, target_date, status,
                      timestamp=None):
    """Build a register row dict (matching COLUMNS) from a simulation result.
    Shared by the CLI and the UI so both write the same schema."""
    return {
        "timestamp": timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "domain": domain, "sub_threat": sub_threat, "scenario": scenario,
        "lower": lower, "upper": upper, "confidence_level": confidence_level,
        "events_per_year": events, "reserve_percentile": reserve,
        "mean_loss": round(model.mean_loss, 2), "median_loss": round(model.median_loss, 2),
        "std_loss": round(model.std_loss, 2), "var_95": round(model.var, 2),
        "cvar_95": round(model.cvar, 2), "loss_at_reserve": round(model.loss_at_reserve, 2),
        "risk_reduction_pct": risk_reduction_pct,
        "residual_var_95": round(residual_model.var, 2) if residual_model else "",
        "residual_cvar_95": round(residual_model.cvar, 2) if residual_model else "",
        "treatment_strategy": treatment_strategy, "mitigation_actions": mitigation_actions,
        "owner": owner, "target_date": str(target_date), "status": status,
    }


# ---------------------------------------------------------------------------
# 4. Monte Carlo simulation
# ---------------------------------------------------------------------------

def run_simulation(lower, upper, confidence_level, events, reserve, simulations):
    """
    IDACase's RiskModel treats `confidence_level` as a one-sided percentile:
    it pins `upper` at exactly that percentile of the lognormal, so at e.g.
    confidence_level=0.75 a full 25% of outcomes are expected to exceed
    `upper` entirely -- an unbounded tail that can blow up the mean/VaR for
    wide [lower, upper] ranges. We want the caller-facing meaning to be the
    intuitive one: "probability the loss falls within [lower, upper]"
    (a symmetric two-sided interval), so we translate before calling it.
    """
    RiskModel = load_risk_model()
    model_confidence = (1 + confidence_level) / 2
    return RiskModel(
        simulations=simulations, lower=lower, upper=upper,
        confidence_level=model_confidence, events=events, reserve=reserve,
    )


def implied_tail_multiplier(lower, upper, confidence_level):
    """
    How many times the median the mean loss is expected to run, given the
    two-sided confidence interpretation used by run_simulation(). Wide
    [lower, upper] ranges at moderate confidence imply a heavy right tail
    (rare catastrophic outcomes) even after the confidence_level fix above --
    this flags that so callers can warn the user. Returns None if lower/upper
    aren't a valid positive range.
    """
    if lower is None or upper is None or lower <= 0 or upper <= lower:
        return None
    z = norm.ppf((1 + confidence_level) / 2)
    sigma_log = math.log(upper / lower) / (2 * z)
    return math.exp(sigma_log ** 2 / 2)


# ---------------------------------------------------------------------------
# 5. Charts
# ---------------------------------------------------------------------------

def make_chart(model, domain, sub_threat, residual_model=None):
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.hist(model.total_loss, bins=50, density=True, color="#B3282D", alpha=0.6, edgecolor="black", label="Inherent risk")
    ax.axvline(model.var, color="#B3282D", linestyle="--", label=f"Inherent VaR 95% = {model.var:,.0f}")
    if residual_model is not None:
        ax.hist(residual_model.total_loss, bins=50, density=True, color="#2563EB", alpha=0.5, edgecolor="black", label="Residual risk (post-treatment)")
        ax.axvline(residual_model.var, color="#2563EB", linestyle="--", label=f"Residual VaR 95% = {residual_model.var:,.0f}")
    ax.set_title(f"Simulated Annual Loss Distribution\n{domain} / {sub_threat}")
    ax.set_xlabel("Total Simulated Loss ($)")
    ax.set_ylabel("Density")
    ax.legend()
    ax.grid(True, alpha=0.4)

    # Loss distributions here can be heavily right-skewed (rare catastrophic
    # tail events). A handful of extreme simulated draws otherwise stretch the
    # x-axis so far that the bulk of the distribution is squashed unreadably
    # against zero. Clip the view to just past the 99th percentile -- the
    # legend/VaR/CVaR figures still reflect the full simulation either way.
    import numpy as np
    cap = np.percentile(model.total_loss, 99.5)
    if residual_model is not None:
        cap = max(cap, np.percentile(residual_model.total_loss, 99.5))
    if cap > 0:
        ax.set_xlim(0, cap * 1.05)

    fig.tight_layout()
    return fig


def make_ranking_chart(df):
    plot_df = df.copy()
    plot_df["var_95"] = plot_df["var_95"].astype(float)
    plot_df["residual_var_95"] = pd.to_numeric(plot_df["residual_var_95"], errors="coerce").fillna(plot_df["var_95"])
    plot_df["label"] = plot_df["sub_threat"] + " (" + plot_df["domain"].str.split(". ").str[-1] + ")"
    plot_df = plot_df.sort_values("var_95")

    fig, ax = plt.subplots(figsize=(9, max(3, 0.5 * len(plot_df))))
    y = range(len(plot_df))
    ax.barh(y, plot_df["var_95"], color="#B3282D", alpha=0.6, label="Inherent VaR 95%")
    ax.barh(y, plot_df["residual_var_95"], color="#2563EB", alpha=0.7, label="Residual VaR 95%")
    ax.set_yticks(list(y))
    ax.set_yticklabels(plot_df["label"])
    ax.set_xlabel("Value at Risk, 95% ($)")
    ax.set_title("Risk Ranking: Inherent vs. Residual Value-at-Risk")
    ax.legend()
    ax.grid(True, axis="x", alpha=0.4)
    fig.tight_layout()
    return fig


# ---------------------------------------------------------------------------
# 6. Excel export (polished)
# ---------------------------------------------------------------------------

def build_excel(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="AI Risk Register")
        ws = writer.sheets["AI Risk Register"]

        header_fill = PatternFill(start_color="1F2937", end_color="1F2937", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)
        for col_idx, col_name in enumerate(df.columns, start=1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        money_cols = {
            "lower", "upper", "mean_loss", "median_loss", "std_loss", "var_95", "cvar_95",
            "loss_at_reserve", "residual_var_95", "residual_cvar_95",
        }
        for col_idx, col_name in enumerate(df.columns, start=1):
            letter = get_column_letter(col_idx)
            max_len = max([len(str(col_name))] + [len(str(v)) for v in df[col_name].astype(str)]) if len(df) else len(str(col_name))
            ws.column_dimensions[letter].width = min(max(max_len + 2, 12), 45)
            if col_name in money_cols:
                for row_idx in range(2, len(df) + 2):
                    ws.cell(row=row_idx, column=col_idx).number_format = '"$"#,##0'

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

        if len(df) > 0 and "var_95" in df.columns:
            var_col_idx = df.columns.get_loc("var_95") + 1
            letter = get_column_letter(var_col_idx)
            rule = ColorScaleRule(
                start_type="min", start_color="63BE7B",
                mid_type="percentile", mid_value=50, mid_color="FFEB84",
                end_type="max", end_color="F8696B",
            )
            ws.conditional_formatting.add(f"{letter}2:{letter}{len(df) + 1}", rule)

    return buf.getvalue()


# ---------------------------------------------------------------------------
# 7. Word risk treatment plan export (structured)
# ---------------------------------------------------------------------------

def build_word_plan(df: pd.DataFrame, prepared_by: str) -> bytes:
    doc = Document()

    title = doc.add_heading("AI Risk Treatment Plan", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = meta.add_run(f"Generated {datetime.now().strftime('%Y-%m-%d')}" + (f"  |  Prepared by: {prepared_by}" if prepared_by else ""))
    run.italic = True
    run.font.size = Pt(10)
    run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    doc.add_paragraph()

    if len(df) == 0:
        doc.add_paragraph("No risks have been logged yet.")
    else:
        doc.add_heading("Executive Summary", level=1)
        total_var = df["var_95"].astype(float).sum()
        total_cvar = df["cvar_95"].astype(float).sum()
        top = df.loc[df["var_95"].astype(float).idxmax()]
        summary = doc.add_paragraph()
        summary.add_run(
            f"This plan covers {len(df)} assessed AI risk scenario(s) across "
            f"{df['domain'].nunique()} threat domain(s). Aggregate 95% Value-at-Risk "
            f"across all scenarios is ${total_var:,.0f}, with aggregate 95% Conditional "
            f"VaR of ${total_cvar:,.0f}. The highest single-scenario exposure is "
            f"\"{top['sub_threat']}\" ({top['domain']}) at ${float(top['var_95']):,.0f} VaR."
        )

        doc.add_heading("Risk Summary Table", level=1)
        headers = ["Domain", "Threat", "Inherent VaR ($)", "Residual VaR ($)", "Strategy", "Owner", "Status"]
        table = doc.add_table(rows=1, cols=len(headers))
        table.style = "Medium Shading 1 Accent 1"
        for i, h in enumerate(headers):
            table.rows[0].cells[i].text = h
        for _, r in df.iterrows():
            residual_var = r.get("residual_var_95", "")
            residual_var = float(residual_var) if str(residual_var) not in ("", "nan") else float(r["var_95"])
            row = table.add_row().cells
            row[0].text = str(r["domain"])
            row[1].text = str(r["sub_threat"])
            row[2].text = f"{float(r['var_95']):,.0f}"
            row[3].text = f"{residual_var:,.0f}"
            row[4].text = str(r["treatment_strategy"])
            row[5].text = str(r["owner"]) if str(r["owner"]) != "nan" else ""
            row[6].text = str(r["status"])

        doc.add_page_break()
        doc.add_heading("Detailed Risk Entries", level=1)

        for _, r in df.iterrows():
            doc.add_heading(f"{r['domain']} — {r['sub_threat']}", level=2)
            doc.add_paragraph(str(r["scenario"]), style="Intense Quote")

            detail_table = doc.add_table(rows=0, cols=2)
            detail_table.style = "Light Grid Accent 1"

            def add_row(label, value):
                cells = detail_table.add_row().cells
                cells[0].text = label
                cells[0].paragraphs[0].runs[0].font.bold = True
                cells[1].text = str(value)

            add_row("Inherent Risk (VaR 95%)", f"${float(r['var_95']):,.0f}")
            add_row("Conditional VaR (95%)", f"${float(r['cvar_95']):,.0f}")
            add_row("Mean Annual Loss", f"${float(r['mean_loss']):,.0f}")
            add_row("Loss bounds used", f"${float(r['lower']):,.0f} – ${float(r['upper']):,.0f} (confidence {float(r['confidence_level']):.0%})")
            add_row("Expected events / year", r["events_per_year"])
            add_row("Treatment Strategy", r["treatment_strategy"])
            add_row("Recommended Mitigation Actions", r["mitigation_actions"])
            add_row("Owner", r["owner"] if str(r["owner"]) != "nan" else "(unassigned)")
            add_row("Target Date", r["target_date"] if str(r["target_date"]) != "nan" else "(not set)")
            add_row("Status", r["status"])

            residual_var = r.get("residual_var_95", "")
            residual_cvar = r.get("residual_cvar_95", "")
            reduction = r.get("risk_reduction_pct", "")
            if str(residual_var) not in ("", "nan"):
                add_row("Estimated Risk Reduction", f"{float(reduction):.0f}%")
                add_row("Residual Risk (VaR 95%, post-treatment)", f"${float(residual_var):,.0f}")
                add_row("Residual Risk (CVaR 95%, post-treatment)", f"${float(residual_cvar):,.0f}")
            else:
                add_row("Residual Risk", "(no risk reduction estimated -- treat as equal to inherent risk)")

            doc.add_paragraph()

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
