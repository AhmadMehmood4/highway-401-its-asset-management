"""Keep every test away from real project outputs.

Each module that writes files has a module-level output path. This fixture points all of
them at a temporary folder for every test, so running pytest can never overwrite real
analysis results, figures, the workbook or engineering files.
"""

import importlib

import pytest

TARGETS = {
    "src.analysis.geometry": {"OUT": "interchanges_estimated.csv"},
    "src.refresh": {"OUT": "analysis", "FIGS": "figures", "SNAPSHOT_DB": "analysis_snapshot.db"},
    "src.technology": {"OUT": "technology"},
    "src.schedule": {"OUT": "project_schedule"},
    "src.drawing": {"OUT": "autocad"},
    "src.architecture": {"OUT": "architecture"},
    "src.workbook": {"OUT": "workbook"},
}


@pytest.fixture(autouse=True)
def isolate_outputs(tmp_path, monkeypatch):
    for module_name, attributes in TARGETS.items():
        try:
            module = importlib.import_module(module_name)
        except ModuleNotFoundError:
            continue
        for attribute, name in attributes.items():
            if hasattr(module, attribute):
                monkeypatch.setattr(module, attribute, tmp_path / "isolated" / name)
