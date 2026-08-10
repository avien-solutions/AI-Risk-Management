"""
Tests for the Excel and Word exporters in risk_core.py.
"""
import pandas as pd
import pytest

import risk_core as rc


@pytest.fixture
def sample_df():
    model = rc.run_simulation(10000, 250000, 0.8, 1, 0.75, 2000)
    residual = rc.run_simulation(6000, 150000, 0.8, 1, 0.75, 2000)
    rows = [
        rc.new_register_row(
            "1. Misuse", "Prompt Injection", "scenario A", 10000, 250000, 0.8, 1, 0.75,
            model, 40, residual, "Mitigate", "do things", "Alice", "2026-01-01", "Open",
        ),
        rc.new_register_row(
            "3. Privacy", "PII Leakage from LLMs", "scenario B", 5000, 100000, 0.8, 2, 0.75,
            model, 0, None, "Accept", "n/a", "Bob", "2026-06-01", "Closed",
        ),
    ]
    return pd.DataFrame(rows)


def test_build_excel_produces_a_valid_xlsx(sample_df):
    data = rc.build_excel(sample_df)
    assert len(data) > 1000
    # xlsx files are zip archives; check the local-file-header magic bytes.
    assert data[:2] == b"PK"


def test_build_excel_handles_empty_register():
    data = rc.build_excel(pd.DataFrame(columns=rc.COLUMNS))
    assert data[:2] == b"PK"


def test_build_word_plan_produces_a_valid_docx(sample_df):
    data = rc.build_word_plan(sample_df, "Test User")
    assert len(data) > 1000
    assert data[:2] == b"PK"


def test_build_word_plan_handles_empty_register():
    data = rc.build_word_plan(pd.DataFrame(columns=rc.COLUMNS), "")
    assert len(data) > 0
    assert data[:2] == b"PK"


def test_build_word_plan_contents_include_both_scenarios(sample_df):
    from docx import Document
    import io

    data = rc.build_word_plan(sample_df, "Test User")
    doc = Document(io.BytesIO(data))
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "scenario A" in full_text
    assert "scenario B" in full_text
    assert "Test User" in full_text
