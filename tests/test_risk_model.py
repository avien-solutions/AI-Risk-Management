"""
Tests for the Monte Carlo simulation layer in risk_core.py -- in particular
a regression test for the confidence_level fix: IDACase's RiskModel treats
confidence_level as a one-sided percentile, so calling it with the raw
UI-facing value used to produce runaway results (e.g. $118M mean loss for a
$2K-$300K bounded scenario). run_simulation() translates it before calling
RiskModel; these tests pin that behavior down so it can't silently regress.
"""
import risk_core as rc


def test_run_simulation_stays_sane_for_a_realistic_wide_range():
    # This exact input (from a real test scenario) used to produce a ~$118M
    # mean loss before the confidence_level fix. It should land in the low
    # single-digit millions, not hundreds of millions.
    model = rc.run_simulation(
        lower=2000, upper=300000, confidence_level=0.75, events=6, reserve=0.75,
        simulations=5000,
    )
    assert model.mean_loss < 5_000_000
    assert model.var < 20_000_000


def test_run_simulation_matches_original_idacase_example():
    # The original IDACase demo values (narrow 2x bound ratio) -- these
    # should still produce the same ballpark result as running RiskModel
    # directly would for a case this well-behaved (confidence_level barely
    # matters when the range is narrow).
    model = rc.run_simulation(
        lower=1000, upper=2000, confidence_level=0.8, events=4, reserve=0.75,
        simulations=5000,
    )
    assert 2000 < model.mean_loss < 15000


def test_higher_confidence_narrows_the_implied_tail():
    # Counter-intuitively (before you know the mechanics), a *higher* stated
    # confidence for the same [lower, upper] range should imply a *lighter*
    # tail, not a heavier one -- because it means "less rare" outcomes are
    # allowed to exceed `upper`.
    low_conf = rc.implied_tail_multiplier(10000, 250000, 0.60)
    high_conf = rc.implied_tail_multiplier(10000, 250000, 0.95)
    assert high_conf < low_conf


def test_wider_bound_ratio_increases_the_implied_tail():
    narrow = rc.implied_tail_multiplier(10000, 20000, 0.80)
    wide = rc.implied_tail_multiplier(10000, 2000000, 0.80)
    assert wide > narrow


def test_implied_tail_multiplier_rejects_invalid_ranges():
    assert rc.implied_tail_multiplier(0, 100, 0.8) is None
    assert rc.implied_tail_multiplier(100, 100, 0.8) is None
    assert rc.implied_tail_multiplier(200, 100, 0.8) is None


def test_residual_risk_is_lower_than_inherent_for_a_positive_reduction():
    lower, upper, confidence, events, reserve, sims = 10000, 250000, 0.8, 1, 0.75, 5000
    inherent = rc.run_simulation(lower, upper, confidence, events, reserve, sims)
    factor = 1 - 0.40
    residual = rc.run_simulation(lower * factor, upper * factor, confidence, events, reserve, sims)
    assert residual.var < inherent.var
    assert residual.mean_loss < inherent.mean_loss
