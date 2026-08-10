"""
AI Risk Assessment Tool -- Streamlit frontend

Run with:
    .venv\\Scripts\\streamlit.exe run app.py

Combines:
  - AIThreatTaxonomy (9 AI threat domains / sub-threats)
  - IDACase RiskModel (Monte Carlo loss quantification)
into a browser UI that lets you log assessments to a running risk register
and export a polished Excel register or a structured Word risk treatment plan.
"""

import io
from datetime import date, datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor

from ai_risk_assessment import ASSESSMENT_TIPS, TAXONOMY, load_risk_model

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"
REGISTER_PATH = OUTPUT_DIR / "ai_risk_register.csv"
OUTPUT_DIR.mkdir(exist_ok=True)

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


def load_register() -> pd.DataFrame:
    if REGISTER_PATH.exists():
        df = pd.read_csv(REGISTER_PATH)
        for col in COLUMNS:
            if col not in df.columns:
                df[col] = ""
        return df[COLUMNS]
    return pd.DataFrame(columns=COLUMNS)


def save_register(df: pd.DataFrame):
    df.to_csv(REGISTER_PATH, index=False)


def run_simulation(lower, upper, confidence_level, events, reserve, simulations):
    """
    IDACase's RiskModel treats `confidence_level` as a one-sided percentile:
    it pins `upper` at exactly that percentile of the lognormal, so at e.g.
    confidence_level=0.75 a full 25% of outcomes are expected to exceed
    `upper` entirely -- an unbounded tail that can blow up the mean/VaR for
    wide [lower, upper] ranges. We want the UI-facing meaning to be the
    intuitive one: "probability the loss falls within [lower, upper]"
    (a symmetric two-sided interval), so we translate before calling it.
    """
    RiskModel = load_risk_model()
    model_confidence = (1 + confidence_level) / 2
    return RiskModel(
        simulations=simulations, lower=lower, upper=upper,
        confidence_level=model_confidence, events=events, reserve=reserve,
    )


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
# Excel export (polished)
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
# Word risk treatment plan export (structured)
# ---------------------------------------------------------------------------

def shade_cell(cell, color_hex):
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), color_hex)
    cell._tc.get_or_add_tcPr().append(shd)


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


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------

st.set_page_config(page_title="AI Risk Assessment Tool", layout="wide")


def check_password() -> bool:
    """
    Simple shared-password gate. Only active when an APP_PASSWORD secret is
    configured (locally via .streamlit/secrets.toml, or on Streamlit Community
    Cloud via the app's Settings -> Secrets). If no secret is set, the app is
    left open -- e.g. for local-only use where this isn't needed.
    """
    required = st.secrets.get("APP_PASSWORD")
    if not required:
        return True
    if st.session_state.get("authenticated"):
        return True

    st.title("🛡️ AI Risk Assessment Tool")
    st.text_input("Password", type="password", key="password_input")
    if st.button("Enter"):
        if st.session_state.password_input == required:
            st.session_state.authenticated = True
            st.rerun()
        else:
            st.error("Incorrect password.")
    return False


if not check_password():
    st.stop()

st.title("🛡️ AI Risk Assessment Tool")
st.caption("Taxonomy: AIThreatTaxonomy   |   Quantification: IDACase (Monte Carlo)")

if "register" not in st.session_state:
    st.session_state.register = load_register()

tab_assess, tab_register = st.tabs(["📝 New Assessment", "📊 Risk Register & Reports"])

with tab_assess:
    col1, col2 = st.columns(2)
    with col1:
        domain = st.selectbox("Threat domain", list(TAXONOMY.keys()))
    with col2:
        sub_threat = st.selectbox("Sub-threat", list(TAXONOMY[domain].keys()))

    scenario = TAXONOMY[domain][sub_threat]
    st.info(f"**Scenario:** {scenario}")

    st.subheader("Loss & likelihood assumptions")
    c1, c2, c3 = st.columns(3)
    with c1:
        lower = st.number_input("Lower bound of a single loss event ($)", min_value=1.0, value=10000.0, step=1000.0)
        events = st.number_input("Expected events per year", min_value=0.0, value=1.0, step=0.5)
    with c2:
        upper = st.number_input("Upper bound of a single loss event ($)", min_value=1.0, value=250000.0, step=1000.0)
        reserve = st.slider("Reserve percentile to report", 0.0, 1.0, 0.75)
    with c3:
        confidence_level = st.slider(
            "Confidence loss falls within [lower, upper]", 0.5, 0.99, 0.80,
            help="E.g. 0.80 means you believe there's an 80% chance the actual loss for a "
                 "single event lands between lower and upper (10% chance it's below, 10% above).",
        )
        simulations = st.number_input("Monte Carlo simulations", min_value=1000, value=10000, step=1000)

    if lower > 0 and upper > lower:
        import math
        from scipy.stats import norm as _norm
        z = _norm.ppf((1 + confidence_level) / 2)
        sigma_log = math.log(upper / lower) / (2 * z)
        tail_multiplier = math.exp(sigma_log ** 2 / 2)
        if tail_multiplier > 5:
            st.warning(
                f"⚠️ Your bounds span a {upper / lower:,.0f}x range at {confidence_level:.0%} confidence. "
                f"That implies a very fat-tailed loss distribution (mean loss could run "
                f"~{tail_multiplier:,.0f}x the median). Consider narrowing the range or raising the "
                f"confidence level unless you genuinely believe rare catastrophic outcomes are possible."
            )

    st.subheader("Risk treatment")
    t1, t2 = st.columns(2)
    with t1:
        treatment_strategy = st.selectbox("Treatment strategy", TREATMENT_STRATEGIES)
        owner = st.text_input("Risk owner")
    with t2:
        status = st.selectbox("Status", STATUSES)
        target_date = st.date_input("Target date", value=date.today())
    mitigation_actions = st.text_area("Recommended mitigation actions", value=ASSESSMENT_TIPS[domain], height=100)
    risk_reduction_pct = st.slider(
        "Estimated loss reduction once the mitigation above is implemented (%)",
        min_value=0, max_value=90, value=40 if treatment_strategy == "Mitigate" else 0,
        help="Applied to the loss bounds to estimate residual (post-treatment) risk. "
             "Set to 0 if you don't want a residual-risk estimate yet.",
    )

    if st.button("▶ Run Assessment", type="primary"):
        if lower >= upper:
            st.error("Lower bound must be less than upper bound.")
        else:
            with st.spinner("Running Monte Carlo simulation..."):
                model = run_simulation(lower, upper, confidence_level, events, reserve, int(simulations))
                residual_model = None
                if risk_reduction_pct > 0:
                    factor = 1 - risk_reduction_pct / 100
                    residual_model = run_simulation(
                        lower * factor, upper * factor, confidence_level, events, reserve, int(simulations)
                    )

            st.markdown("**Inherent risk**")
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Mean Loss", f"${model.mean_loss:,.0f}")
            m2.metric("Value at Risk (95%)", f"${model.var:,.0f}")
            m3.metric("Conditional VaR (95%)", f"${model.cvar:,.0f}")
            m4.metric(f"P{int(reserve*100)} Loss", f"${model.loss_at_reserve:,.0f}")

            if residual_model is not None:
                st.markdown(f"**Residual risk** (after {risk_reduction_pct}% estimated loss reduction)")
                r1, r2, r3, r4 = st.columns(4)
                r1.metric("Mean Loss", f"${residual_model.mean_loss:,.0f}", delta=f"{residual_model.mean_loss - model.mean_loss:,.0f}")
                r2.metric("Value at Risk (95%)", f"${residual_model.var:,.0f}", delta=f"{residual_model.var - model.var:,.0f}")
                r3.metric("Conditional VaR (95%)", f"${residual_model.cvar:,.0f}", delta=f"{residual_model.cvar - model.cvar:,.0f}")
                r4.metric(f"P{int(reserve*100)} Loss", f"${residual_model.loss_at_reserve:,.0f}", delta=f"{residual_model.loss_at_reserve - model.loss_at_reserve:,.0f}")

            fig = make_chart(model, domain, sub_threat, residual_model)
            st.pyplot(fig)

            new_row = {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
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
            st.session_state.register = pd.concat(
                [st.session_state.register, pd.DataFrame([new_row])], ignore_index=True
            )
            save_register(st.session_state.register)
            st.success(f"Logged to risk register ({len(st.session_state.register)} total entries). See the 'Risk Register & Reports' tab to export.")

with tab_register:
    df = st.session_state.register
    st.subheader(f"Risk register ({len(df)} entries)")

    if len(df) == 0:
        st.info("No assessments logged yet. Run one from the 'New Assessment' tab.")
    else:
        st.caption("Check rows to delete them, then click 'Delete selected rows' below.")
        display_df = df[["domain", "sub_threat", "var_95", "residual_var_95", "treatment_strategy", "owner", "status"]].copy()
        display_df.insert(0, "Delete?", False)
        edited = st.data_editor(
            display_df,
            hide_index=True,
            width="stretch",
            disabled=["domain", "sub_threat", "var_95", "residual_var_95", "treatment_strategy", "owner", "status"],
            key="register_editor",
        )
        if st.button("🗑 Delete selected rows"):
            keep_mask = ~edited["Delete?"].values
            st.session_state.register = df[keep_mask].reset_index(drop=True)
            save_register(st.session_state.register)
            st.rerun()

        st.markdown("**Risk ranking**")
        st.pyplot(make_ranking_chart(df))

        st.markdown("**Export**")
        prepared_by = st.text_input("Prepared by (for the Word plan cover page)", value="")

        colA, colB, colC = st.columns(3)
        with colA:
            st.download_button(
                "⬇ Download Excel Risk Register",
                data=build_excel(df),
                file_name=f"AI_Risk_Register_{datetime.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        with colB:
            st.download_button(
                "⬇ Download Word Risk Treatment Plan",
                data=build_word_plan(df, prepared_by),
                file_name=f"AI_Risk_Treatment_Plan_{datetime.now().strftime('%Y%m%d')}.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        with colC:
            if st.button("🗑 Clear entire register"):
                st.session_state.register = pd.DataFrame(columns=COLUMNS)
                save_register(st.session_state.register)
                st.rerun()
