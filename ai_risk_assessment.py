"""
AI Risk Assessment Tool
========================

Combines the AI System Threat Vector Taxonomy (AIThreatTaxonomy) with the
Monte Carlo loss-quantification model (RiskModel, from IDACase) into a single
interactive workflow:

    1. Pick an AI threat domain and sub-threat from the taxonomy.
    2. Enter (or accept defaults for) loss bounds, event frequency, and
       confidence level for that scenario.
    3. Run a Monte Carlo simulation to get Value-at-Risk, Conditional VaR,
       and loss percentiles.
    4. Save the loss charts as PNGs and append the result as a row in a
       running AI risk register (output/ai_risk_register.csv).

Run it with:
    .venv\\Scripts\\python.exe ai_risk_assessment.py

Everything here is a starting point built on top of Prof. Hernan Huwyler's
original scripts (IDACase, AIThreatTaxonomy) in this repo -- adjust the
TAXONOMY dict or the RiskModel defaults as your own assessment needs evolve.
"""

import csv
import importlib.machinery
import importlib.util
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"
REGISTER_PATH = OUTPUT_DIR / "ai_risk_register.csv"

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
    RiskModel = load_risk_model()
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

    # RiskModel's confidence_level is a one-sided percentile (pins `upper` at
    # exactly that percentile), so translate the intuitive two-sided meaning
    # ("probability the loss falls within [lower, upper]") before calling it.
    # See app.py's run_simulation() for the full explanation.
    model = RiskModel(
        simulations=simulations,
        lower=lower,
        upper=upper,
        confidence_level=(1 + confidence_level) / 2,
        events=events,
        reserve=reserve,
    )

    print("\n--- Results ---")
    model.summary()

    # Save charts instead of blocking on plt.show()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    slug = f"{domain.split('.')[0]}_{subthreat}".replace(" ", "_").replace("/", "-")
    chart_path = OUTPUT_DIR / f"{slug}_{timestamp}_loss_curve.png"

    sorted_losses = model.total_loss[model.total_loss.argsort()]
    plt.figure(figsize=(10, 6))
    plt.hist(model.total_loss, bins=50, density=True, color="crimson", alpha=0.7, edgecolor="black")
    plt.axvline(model.var, color="black", linestyle="--", label=f"VaR 95% = {model.var:,.0f}")
    plt.title(f"Simulated Annual Loss Distribution\n{domain} / {subthreat}")
    plt.xlabel("Total Simulated Loss ($)")
    plt.ylabel("Density")
    plt.legend()
    plt.grid(True)
    plt.tight_layout()
    plt.savefig(chart_path)
    plt.close()
    print(f"\nChart saved to: {chart_path}")

    # Append to the running AI risk register
    is_new = not REGISTER_PATH.exists()
    with open(REGISTER_PATH, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow([
                "timestamp", "domain", "sub_threat", "scenario", "lower", "upper",
                "confidence_level", "events_per_year", "reserve_percentile",
                "mean_loss", "median_loss", "std_loss", "var_95", "cvar_95",
                "loss_at_reserve", "chart",
            ])
        writer.writerow([
            timestamp, domain, subthreat, scenario, lower, upper,
            confidence_level, events, reserve,
            round(model.mean_loss, 2), round(model.median_loss, 2), round(model.std_loss, 2),
            round(model.var, 2), round(model.cvar, 2), round(model.loss_at_reserve, 2),
            chart_path.name,
        ])
    print(f"Logged to risk register: {REGISTER_PATH}")


if __name__ == "__main__":
    main()
