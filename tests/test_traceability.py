"""Every requirement in docs/REQUIREMENTS.md must be covered by a test, and
tests must only reference requirements that exist."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
REQ_ID = re.compile(r"\|\s*(REQ-\d{3})\s*\|")
MARK = re.compile(r"""req\(\s*["'](REQ-\d{3})["']\s*\)""")


def _documented() -> set[str]:
    return set(REQ_ID.findall((ROOT / "docs" / "REQUIREMENTS.md").read_text(encoding="utf-8")))


def _tested() -> set[str]:
    found: set[str] = set()
    for f in (ROOT / "tests").glob("test_*.py"):
        found |= set(MARK.findall(f.read_text(encoding="utf-8")))
    return found


def test_requirements_exist():
    assert len(_documented()) >= 25


def test_every_requirement_has_a_test():
    missing = sorted(_documented() - _tested())
    assert not missing, f"Requirements without tests: {missing}"


def test_no_test_points_at_unknown_requirement():
    unknown = sorted(_tested() - _documented())
    assert not unknown, f"Tests reference unknown requirements: {unknown}"


@pytest.mark.req("REQ-026")
def test_ci_runs_tests_on_windows_and_ubuntu():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
    triggers = wf.get("on", wf.get(True))  # YAML may parse "on" as True
    assert "push" in triggers and "pull_request" in triggers
    job = wf["jobs"]["test"]
    oses = job["strategy"]["matrix"]["os"]
    assert any("windows" in o for o in oses) and any("ubuntu" in o for o in oses)
    runs = " ".join(step.get("run", "") for step in job["steps"])
    assert "pytest" in runs
    assert "requirements-dev.txt" in runs


@pytest.mark.req("REQ-026")
def test_dependencies_are_pinned():
    for name in ("requirements.txt", "requirements-dev.txt"):
        for line in (ROOT / name).read_text().splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "-r")):
                assert "==" in line, f"{name}: not pinned: {line}"
