"""
AI Risk Assessment Tool -- CLI
================================

Combines the AI System Threat Vector Taxonomy (AIThreatTaxonomy) with the
Monte Carlo loss-quantification model (RiskModel, from IDACase) into a single
interactive command-line workflow:

    1. Pick an AI threat domain and sub-threat from the taxonomy.
    2. Enter (or accept defaults for) loss bounds, event frequency, and
       confidence level for that scenario, plus risk treatment details.
    3. Run a Monte Carlo simulation to get Value-at-Risk, Conditional VaR,
       and loss percentiles (inherent risk, and residual risk if a loss
       reduction is estimated).
    4. Save the loss chart as a PNG and append the result as a row in the
       same risk register the Streamlit app (app.py) reads/writes
       (output/ai_risk_register.csv).

Run it with:
    .venv\\Scripts\\python.exe ai_risk_assessment.py

All the actual simulation/export/register logic lives in risk_core.py
(shared with app.py) -- this file is just the interactive CLI wrapper.

Everything here is a starting point built on top of Prof. Hernan Huwyler's
original scripts (IDACase, AIThreatTaxonomy) in this repo -- adjust the
TAXONOMY dict in risk_core.py or the RiskModel defaults as your own
assessment needs evolve.
"""

from datetime import date, datetime

import pandas as pd

from risk_core import (
    ASSESSMENT_TIPS, OUTPUT_DIR, STATUSES, TAXONOMY, TREATMENT_STRATEGIES,
    load_register, make_chart, new_register_row, run_simulation, save_register,
)


def prompt(text, default):
    raw = input(f"{text} [{default}]: ").strip()
    return raw if raw else str(default)


def prompt_float(text, default):
    return float(prompt(text, default))


def choose_from(options):
    for i, opt in enumerate(options, 1):
        print(f"  {i}. {opt}")
    while True:
        raw = input(f"Choose 1-{len(options)}: ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1]
        print("Invalid choice, try again.")


def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    print("=" * 70)
    print("AI RISK ASSESSMENT TOOL")
    print("Taxonomy: AIThreatTaxonomy   |   Quantification: IDACase (Monte Carlo)")
    print("=" * 70)

    print("\nAI threat domains:")
    domain = choose_from(list(TAXONOMY.keys()))

    print(f"\nSub-threats in {domain}:")
    subthreats = TAXONOMY[domain]
    subthreat = choose_from(list(subthreats.keys()))
    scenario = subthreats[subthreat]
    print(f"\nScenario: {scenario}")

    print("\nEnter loss/likelihood assumptions for this scenario")
    print("(press Enter to accept the bracketed default):")
    lower = prompt_float("  Lower bound of a single loss event ($)", 10000)
    upper = prompt_float("  Upper bound of a single loss event ($)", 250000)
    confidence_level = prompt_float("  Confidence that loss falls within [lower, upper]", 0.80)
    events = prompt_float("  Expected number of events per year", 1)
    reserve = prompt_float("  Reserve percentile to report (0-1)", 0.75)
    simulations = int(prompt_float("  Number of Monte Carlo simulations", 10000))

    print("\nRisk treatment:")
    print("Treatment strategy:")
    treatment_strategy = choose_from(TREATMENT_STRATEGIES)
    owner = prompt("  Risk owner", "")
    print("Status:")
    status = choose_from(STATUSES)
    target_date = prompt("  Target date (YYYY-MM-DD)", date.today())
    mitigation_actions = prompt("  Recommended mitigation actions", ASSESSMENT_TIPS[domain])
    risk_reduction_pct = prompt_float(
        "  Estimated loss reduction once mitigation is implemented (0-90%)",
        40 if treatment_strategy == "Mitigate" else 0,
    )

    model = run_simulation(lower, upper, confidence_level, events, reserve, simulations)
    residual_model = None
    if risk_reduction_pct > 0:
        factor = 1 - risk_reduction_pct / 100
        residual_model = run_simulation(lower * factor, upper * factor, confidence_level, events, reserve, simulations)

    print("\n--- Inherent Risk ---")
    model.summary()
    if residual_model is not None:
        print(f"\n--- Residual Risk (after {risk_reduction_pct:.0f}% estimated loss reduction) ---")
        residual_model.summary()

    fig = make_chart(model, domain, subthreat, residual_model)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    slug = f"{domain.split('.')[0]}_{subthreat}".replace(" ", "_").replace("/", "-")
    chart_path = OUTPUT_DIR / f"{slug}_{timestamp}_loss_curve.png"
    fig.savefig(chart_path, dpi=110)
    print(f"\nChart saved to: {chart_path}")

    new_row = new_register_row(
        domain, subthreat, scenario, lower, upper, confidence_level, events, reserve,
        model, risk_reduction_pct, residual_model,
        treatment_strategy, mitigation_actions, owner, target_date, status,
    )
    register = load_register()
    register = pd.concat([register, pd.DataFrame([new_row])], ignore_index=True)
    save_register(register)
    print(f"Logged to risk register ({len(register)} total entries): {OUTPUT_DIR / 'ai_risk_register.csv'}")


if __name__ == "__main__":
    main()
