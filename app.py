"""
AI Risk Assessment Tool -- Streamlit frontend

Run with:
    .venv\\Scripts\\streamlit.exe run app.py

Combines:
  - AIThreatTaxonomy (9 AI threat domains / sub-threats)
  - IDACase RiskModel (Monte Carlo loss quantification)
into a browser UI that lets you log assessments to a running risk register
and export a polished Excel register or a structured Word risk treatment plan.

All the actual simulation/export/register logic lives in risk_core.py (shared
with the CLI in ai_risk_assessment.py) -- this file is UI only.
"""

from datetime import date, datetime

import pandas as pd
import streamlit as st

from risk_core import (
    ASSESSMENT_TIPS, COLUMNS, STATUSES, TAXONOMY, TREATMENT_STRATEGIES,
    build_excel, build_word_plan, implied_tail_multiplier, load_register,
    make_chart, make_ranking_chart, new_register_row, run_simulation, save_register,
)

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

    tail_multiplier = implied_tail_multiplier(lower, upper, confidence_level)
    if tail_multiplier is not None and tail_multiplier > 5:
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

            new_row = new_register_row(
                domain, sub_threat, scenario, lower, upper, confidence_level, events, reserve,
                model, risk_reduction_pct, residual_model,
                treatment_strategy, mitigation_actions, owner, target_date, status,
            )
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
