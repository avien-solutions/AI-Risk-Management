"""
Structural sanity checks for the TAXONOMY / ASSESSMENT_TIPS data in
risk_core.py -- catches typos/omissions if someone edits the taxonomy
(e.g. a domain added to one dict but not the other).
"""
import risk_core as rc


def test_every_domain_has_an_assessment_tip():
    assert set(rc.TAXONOMY.keys()) == set(rc.ASSESSMENT_TIPS.keys())


def test_every_domain_has_at_least_one_sub_threat():
    for domain, subthreats in rc.TAXONOMY.items():
        assert len(subthreats) > 0, f"{domain} has no sub-threats"


def test_every_sub_threat_has_a_non_empty_scenario_description():
    for domain, subthreats in rc.TAXONOMY.items():
        for sub_threat, scenario in subthreats.items():
            assert isinstance(scenario, str) and len(scenario) > 10, (
                f"{domain} / {sub_threat} has a missing or too-short scenario description"
            )


def test_taxonomy_has_nine_domains():
    # Matches AIThreatTaxonomy's documented "9 critical domains" -- if this
    # changes, it should be a deliberate edit, not an accidental one.
    assert len(rc.TAXONOMY) == 9


def test_load_risk_model_returns_a_usable_class():
    RiskModel = rc.load_risk_model()
    model = RiskModel(simulations=500, lower=1000, upper=2000, confidence_level=0.8, events=2, reserve=0.75)
    assert model.mean_loss > 0
