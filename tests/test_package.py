"""What goes to PyPI."""
import os
import re
import sys
import tomllib
from pathlib import Path

import pytest

from mukhauta import models

ROOT = Path(__file__).parent.parent
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]


def test_readme_links_work_outside_github():
    readme = (ROOT / "README.md").read_text()
    links = re.findall(r'\]\(([^)]+)\)|(?:src|href)="([^"]+)"', readme)
    assert links and not [a or b for a, b in links if not (a or b).startswith("https://")]


def test_every_readme_file_exists():
    readme = (ROOT / "README.md").read_text()
    names = re.findall(r"shlokbam/mukhauta/(?:blob/)?main/([^)\"\s]+)", readme)
    assert names and not [n for n in names if not (ROOT / n).exists()]


def test_no_dependency_is_a_link():  # PyPI refuses those
    extras = PROJECT["optional-dependencies"].values()
    assert not [d for group in [PROJECT["dependencies"], *extras] for d in group if "@" in d]


def test_setup_installs_into_the_python_that_runs_it(monkeypatch):
    """uv makes environments without pip, and by itself installs into whichever one is active."""
    pytest.importorskip("spacy")
    import spacy.cli
    import spacy.util

    asked = []
    monkeypatch.setenv("UV_PYTHON", "another")
    monkeypatch.setattr(spacy.util, "is_package", lambda name: False)
    monkeypatch.setattr(spacy.cli, "download", lambda name: asked.append((name, os.environ["UV_PYTHON"])))
    monkeypatch.setattr(models, "hindi_folder", lambda download: "")
    models.download()
    assert asked == [(models.SPACY, sys.executable)]
