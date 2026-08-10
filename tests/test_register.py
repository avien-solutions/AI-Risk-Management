"""
Tests for the risk register I/O in risk_core.py. All tests redirect
REGISTER_PATH to a temp file via monkeypatch -- never touches the real
output/ai_risk_register.csv.
"""
import pandas as pd
import pytest

import risk_core as rc


@pytest.fixture
def isolated_register(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "REGISTER_PATH", tmp_path / "test_register.csv")
    monkeypatch.setattr(rc, "OUTPUT_DIR", tmp_path)
    return tmp_path


def test_load_register_returns_empty_frame_with_correct_columns_when_no_file(isolated_register):
    df = rc.load_register()
    assert len(df) == 0
    assert list(df.columns) == rc.COLUMNS


def test_save_then_load_round_trips(isolated_register):
    row = {col: "x" for col in rc.COLUMNS}
    row["var_95"] = 12345.67
    df = pd.DataFrame([row])

    rc.save_register(df)
    reloaded = rc.load_register()

    assert len(reloaded) == 1
    assert list(reloaded.columns) == rc.COLUMNS
    assert float(reloaded.iloc[0]["var_95"]) == 12345.67


def test_load_register_tolerates_missing_columns_from_an_older_schema(isolated_register):
    # Simulates a CSV written by an older version of the tool that didn't
    # have the residual-risk columns yet.
    old_cols = [c for c in rc.COLUMNS if not c.startswith("residual_") and c != "risk_reduction_pct"]
    pd.DataFrame([{c: "x" for c in old_cols}]).to_csv(rc.REGISTER_PATH, index=False)

    df = rc.load_register()
    assert list(df.columns) == rc.COLUMNS
    assert df.iloc[0]["residual_var_95"] == ""


def test_new_register_row_matches_columns_schema():
    model = rc.run_simulation(10000, 250000, 0.8, 1, 0.75, 2000)
    row = rc.new_register_row(
        "1. Misuse", "Prompt Injection", "scenario text", 10000, 250000, 0.8, 1, 0.75,
        model, 40, model, "Mitigate", "do things", "Alice", "2026-01-01", "Open",
    )
    assert set(row.keys()) == set(rc.COLUMNS)


def test_new_register_row_leaves_residual_blank_when_no_residual_model():
    model = rc.run_simulation(10000, 250000, 0.8, 1, 0.75, 2000)
    row = rc.new_register_row(
        "1. Misuse", "Prompt Injection", "scenario text", 10000, 250000, 0.8, 1, 0.75,
        model, 0, None, "Accept", "n/a", "Alice", "2026-01-01", "Open",
    )
    assert row["residual_var_95"] == ""
    assert row["residual_cvar_95"] == ""
