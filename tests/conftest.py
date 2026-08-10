import sys
from pathlib import Path

# risk_core.py, app.py, ai_risk_assessment.py live at the repo root, one
# level up from tests/ -- make sure it's importable regardless of where
# pytest is invoked from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
