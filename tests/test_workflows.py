"""Guards on the CI workflows and the Docker files: what runs when, and what the image is.

The PC has no Docker: the proof that the image works is the ``docker`` job of ``ci.yml`` (build, run,
``/v1/health``, ``/v1/embedded/frame``). These tests only keep the files from drifting.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
DRAFT = "github.event.pull_request.draft"


def load(name: str) -> dict[str, Any]:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def triggers(workflow: dict[str, Any]) -> dict[str, Any]:
    """The ``on:`` block (YAML 1.1 reads the key ``on`` as the boolean ``True``)."""
    return workflow.get("on") or workflow.get(True) or {}


def steps_text(workflow: dict[str, Any], job: str) -> str:
    return "\n".join(str(step.get("run", "")) + " " + str(step.get("uses", "")) for step in workflow["jobs"][job]["steps"])


# ============================================================================
# Which workflow runs when
# ============================================================================


def test_ci_keeps_ruff_and_pytest_on_every_push_and_pull_request() -> None:
    ci = load("ci.yml")
    assert "pull_request" in triggers(ci) and triggers(ci)["push"]["branches"] == ["main"]
    parts = ci["jobs"]["pytest"]
    matrix = parts["strategy"]["matrix"]
    # Both Pythons, but on a draft (one is enough there)
    assert matrix["python-version"] == "${{ fromJSON(" + DRAFT + """ && '["3.13"]' || '["3.12", "3.13"]') }}"""
    assert "continue-on-error" not in parts  # ruff and pytest stay blocking
    text = steps_text(ci, "pytest")
    assert "ruff check" in text and "pytest" in text
    # Every part runs: the matrix holds the parts 1 to N, N the number of parts given to pytest (tests/parts.py).
    run = next(str(step["run"]) for step in parts["steps"] if "-m pytest" in str(step.get("run", "")))
    found = re.search(r"-p tests\.parts --part \$\{\{ matrix\.part \}\}/(\d+)$", run.strip())
    assert found, run
    assert matrix["part"] == list(range(1, int(found.group(1)) + 1))
    # The required checks keep their names ("Python 3.12", "Python 3.13"): a job that waits for every part and fails
    # unless they all passed, also when one of them failed (not only when they all succeeded).
    test = ci["jobs"]["test"]
    assert test["name"].endswith("}}Python ${{ matrix.python-version }}")
    assert test["strategy"]["matrix"]["python-version"] == ["3.12", "3.13"]
    assert test["needs"] == "pytest" and test["if"] == "${{ !cancelled() && !" + DRAFT + " }}"
    assert 'test "$PARTS" = success' in steps_text(ci, "test")
    assert "${{ needs.pytest.result }}" in str(test["steps"])


def test_no_required_check_bears_its_name_on_a_draft() -> None:
    """GitHub counts a skipped job as passed for a required check. On a draft the long jobs are skipped, so they take another
    name there: the required check is missing, never green, until the pull request is ready and everything has run."""
    ci = load("ci.yml")
    assert ci["jobs"]["docker"]["name"] == "${{ " + DRAFT + " && 'Once ready, Docker image' || 'Docker image' }}"
    assert ci["jobs"]["test"]["name"] == "${{ " + DRAFT + " && 'Once ready, ' || '' }}Python ${{ matrix.python-version }}"
    assert ci["jobs"]["docker"]["if"] == "${{ !" + DRAFT + " }}"  # skipped on a draft only
    assert "continue-on-error" not in str(ci) and "paths" not in str(triggers(ci))
    # The secret scan, required too, runs on every pull request, drafts included
    scan = load("secret-scan.yml")
    assert scan["jobs"]["gitleaks"]["name"] == "Gitleaks, full history" and "if" not in scan["jobs"]["gitleaks"]
    assert not triggers(scan)["pull_request"] and "continue-on-error" not in str(scan)
    # The parts, which do run on a draft, are not required checks themselves
    assert ci["jobs"]["pytest"]["name"] == "Python ${{ matrix.python-version }}, part ${{ matrix.part }} of 4"


def test_the_long_jobs_wait_until_the_pull_request_is_ready_and_then_start() -> None:
    for name, long_jobs in (("ci.yml", {"docker", "test"}), ("home-assistant.yml", {"card", "install"}), ("pages.yml", {"fit"})):
        workflow = load(name)
        # The three default types, and the moment a draft is marked ready
        assert triggers(workflow)["pull_request"]["types"] == ["opened", "synchronize", "reopened", "ready_for_review"], name
        waiting = {job for job, spec in workflow["jobs"].items() if "!" + DRAFT in str(spec.get("if", ""))}
        assert waiting == long_jobs, name


def test_a_newer_commit_of_main_replaces_the_run_that_waits_never_the_one_in_progress() -> None:
    for name in ("ci.yml", "pages.yml"):
        concurrency = load(name)["concurrency"]
        assert concurrency["group"].endswith("-${{ github.ref }}"), name
        assert concurrency["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}", name


def test_ci_builds_and_runs_the_image() -> None:
    ci = load("ci.yml")
    text = steps_text(ci, "docker")
    assert "docker build" in text and "scripts/docker_smoke.sh" in text
    smoke = (ROOT / "scripts" / "docker_smoke.sh").read_text(encoding="utf-8")
    for needed in ("/v1/health", "/v1/embedded/frame", "--retry", "/v1/simulate", "id -u", "Health.Status"):
        assert needed in smoke, needed


def test_live_feeds_run_on_a_schedule_or_by_hand_never_in_a_pull_request() -> None:
    workflow = load("live-feeds.yml")
    on = triggers(workflow)
    assert set(on) == {"schedule", "workflow_dispatch"}
    # Mondays: every provider; the other days: the sources of official warnings; every day: what our own instance serves
    weekly, daily, served = on["schedule"]
    for entry in (weekly, daily, served):
        minute, hour, day_of_month, month, day_of_week = entry["cron"].split()
        assert day_of_month == "*" and month == "*" and day_of_week != "*"  # on named days, never every day of the month
    assert weekly["cron"].split()[4] == "1"
    # Every day but Monday (the weekly run already asks them all): Sunday, then Tuesday to Saturday
    assert daily["cron"].split()[4] == "0,2-6"
    assert "check_live_feeds.py" in steps_text(workflow, "live-feeds")
    # Each job runs on its own schedule only (a manual run asks everything unless `warnings_only` is ticked)
    assert weekly["cron"] in workflow["jobs"]["live-feeds"]["if"] and daily["cron"] not in workflow["jobs"]["live-feeds"]["if"]
    assert daily["cron"] in workflow["jobs"]["warnings-feeds"]["if"] and weekly["cron"] not in workflow["jobs"]["warnings-feeds"]["if"]
    # The check of the served points: every day, after the two others, asking the instance only (no provider, no key)
    assert served["cron"].split()[4] == "0-6"
    assert "check_served_points.py" in steps_text(workflow, "served-points")
    served_if = workflow["jobs"]["served-points"]["if"]
    assert served["cron"] in served_if and weekly["cron"] not in served_if and daily["cron"] not in served_if
    for job in ("live-feeds", "warnings-feeds"):
        assert served["cron"] not in workflow["jobs"][job]["if"]
    assert "secrets." not in str(workflow["jobs"]["served-points"])


def test_the_daily_live_feeds_run_asks_only_sources_that_exist_and_that_the_warnings_route_reads() -> None:
    """A name that is not in ``CHECKS`` makes argparse refuse the whole run: the daily check would be red for the wrong reason."""
    from tools import check_live_feeds as tool

    step = next(s for s in load("live-feeds.yml")["jobs"]["warnings-feeds"]["steps"] if "check_live_feeds.py" in str(s.get("run", "")))
    asked = str(step["run"]).split("--only", 1)[1].split()
    unknown = [name for name in asked if name not in tool.CHECKS]
    assert not unknown, f"not in CHECKS: {unknown}"
    assert len(asked) == len(set(asked)) >= 12
    # The sources `GET /v1/vigilances` reads that a run on GitHub can ask (Météo-France's needs a key, KNMI's is optional)
    for needed in ("meteoalarm_atom", "dwd_cap", "eccc_alerts", "smhi_warnings", "geosphere_warnings", "noaa_nws", "vigicrues_flow"):
        assert needed in asked, needed


def test_the_image_is_published_only_for_a_version_tag() -> None:
    publish = load("publish-image.yml")
    assert triggers(publish) == {"push": {"tags": ["v*"]}}  # no branch, no pull request
    assert publish["env"]["IMAGE"] == "ghcr.io/axellum/vigie-api"
    assert publish["permissions"] == {"contents": "read", "packages": "write"}
    text = steps_text(publish, "publish")
    assert text.index("docker_smoke.sh") < text.index("docker push")  # tested before it is pushed
    for other in ("ci.yml", "live-feeds.yml", "secret-scan.yml"):
        assert "packages" not in str(load(other).get("permissions", {}))  # nothing else can publish


def test_the_secret_scan_reads_the_whole_history_with_a_pinned_checked_binary() -> None:
    workflow = load("secret-scan.yml")
    checkout = next(s for s in workflow["jobs"]["gitleaks"]["steps"] if "checkout" in str(s.get("uses", "")))
    assert checkout["with"]["fetch-depth"] == 0
    assert re.fullmatch(r"\d+\.\d+\.\d+", workflow["env"]["GITLEAKS_VERSION"])
    assert re.fullmatch(r"[0-9a-f]{64}", workflow["env"]["GITLEAKS_SHA256"])
    text = steps_text(workflow, "gitleaks")
    assert "sha256sum --check" in text and "--log-opts" in text and "--all" in text
    assert "gitleaks-action" not in (WORKFLOWS / "secret-scan.yml").read_text(encoding="utf-8")  # no licence key
    assert "pull_request" in triggers(workflow)


def test_every_action_is_pinned_to_a_version_or_a_commit() -> None:
    """A version tag (`@v4`), or the full commit of an action that has no tag that moves (hassfest, the HACS action)."""
    for path in WORKFLOWS.glob("*.yml"):
        for ref in re.findall(r"uses:\s*([\w./-]+@[\w.-]+)", path.read_text(encoding="utf-8")):
            assert re.search(r"@(?:v\d+|[0-9a-f]{40})$", ref), f"{path.name}: {ref} is not pinned to a version or a commit"


# ============================================================================
# The image
# ============================================================================


def test_dockerfile_runs_the_app_as_a_non_root_user_with_a_health_check() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert dockerfile.splitlines()[next(i for i, line in enumerate(dockerfile.splitlines()) if line.startswith("FROM"))] == "FROM python:3.13-slim"
    assert re.search(r"^USER vigie$", dockerfile, re.M)
    assert dockerfile.index("USER vigie") < dockerfile.index("CMD")
    assert "HEALTHCHECK" in dockerfile and "/v1/health" in dockerfile
    assert '"uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"' in dockerfile
    assert "EXPOSE 8080" in dockerfile
    assert "VIGIE_DB_PATH=/data/vigie.db" in dockerfile and "VOLUME /data" in dockerfile


def test_the_image_does_not_ask_rainviewer_by_default() -> None:
    assert "VIGIE_ENABLE_RAINVIEWER=0" in (ROOT / "Dockerfile").read_text(encoding="utf-8")


def test_dockerignore_keeps_secrets_databases_and_the_history_out_of_the_image() -> None:
    lines = set((ROOT / ".dockerignore").read_text(encoding="utf-8").split())
    assert {".git", ".venv", ".env", "*.db", "*.log", "logs"} <= lines


def excluded_from_the_image(path: str) -> bool:
    """Whether ``.dockerignore`` leaves ``path`` out of the build context (Docker's rule: ``*`` stops at a ``/``, a pattern names the path from the root or a parent folder)."""
    patterns = [
        line.strip() for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")
    ]
    parts = path.split("/")
    candidates = ["/".join(parts[: i + 1]) for i in range(len(parts))]  # the file and each folder above it
    for pattern in patterns:
        regex = re.escape(pattern.strip("/")).replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
        if any(re.fullmatch(regex, candidate) for candidate in candidates):
            return True
    return False


def test_the_image_carries_the_fault_file_and_the_notice_that_goes_with_it() -> None:
    """The share-alike notice travels with the file (``*.md`` of ``.dockerignore`` is the repository root's only), and the operator's own shapes do not."""
    assert not excluded_from_the_image("app/data/gem-active-faults.geojson.gz")
    assert not excluded_from_the_image("app/data/gem-active-faults.NOTICE.md")
    assert not excluded_from_the_image("app/data/README.md")
    assert excluded_from_the_image("README.md") and excluded_from_the_image("app/data/local/emma.geojson")


# ============================================================================
# The Home Assistant integration
# ============================================================================


def test_the_home_assistant_workflow_has_its_own_python_and_leaves_the_api_jobs_alone() -> None:
    workflow = load("home-assistant.yml")
    assert workflow["permissions"] == {"contents": "read"}
    assert set(workflow["jobs"]) == {"tests", "hassfest", "hacs", "card", "install"}
    tests = workflow["jobs"]["tests"]
    setup = next(step for step in tests["steps"] if "setup-python" in str(step.get("uses", "")))
    assert setup["with"]["python-version"] == "3.14"  # what the pinned Home Assistant needs, not the API's 3.12 and 3.13
    text = steps_text(workflow, "tests")
    assert "tests_ha/requirements.txt" in text and "pytest tests_ha" in text
    assert "continue-on-error" not in tests
    # The API's jobs run the API's tests only (pyproject.toml: testpaths = ["tests"]) and never install Home Assistant.
    ci = load("ci.yml")
    for job in ("pytest", "test"):
        assert "tests_ha" not in steps_text(ci, job) and "homeassistant" not in steps_text(ci, job)
    assert 'testpaths = ["tests"]' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def test_the_card_is_tried_in_a_pinned_home_assistant_on_the_replayed_answers() -> None:
    """The `card` job: Home Assistant's official container at a stated version (never `stable`, which moves), the fake
    instance replaying the recorded answers, the script of the card, and its captures kept."""
    workflow = load("home-assistant.yml")
    text = steps_text(workflow, "card")
    assert re.search(r"ghcr\.io/home-assistant/home-assistant:\d{4}\.\d+\.\d+\b", text)
    assert "fake_instance.py" in text and "--replay tests_ha/fixtures" in text
    assert "tools/card_in_home_assistant.py" in text
    # with a www folder the card must come from the dashboard resource (ADR 0044); the install job, without one, tries the other way
    assert "ha_config/www" in text and "--card-from /local/vigie/vigie-card.js" in text
    assert "www" not in steps_text(workflow, "install")
    assert re.search(r"playwright==\d+\.\d+\.\d+", text)
    upload = next(step for step in workflow["jobs"]["card"]["steps"] if "upload-artifact@" in str(step.get("uses", "")))
    assert upload["with"]["name"] == "card-captures" and upload.get("if") == "always()"


def test_the_install_is_tried_in_a_fresh_home_assistant_from_the_commits_files() -> None:
    """The `install` job: a Home Assistant that never ran (no configuration of ours), the folder copied from the files of the
    commit rather than the work tree, on the oldest Home Assistant hacs.json accepts and on a stated newer one."""
    workflow = load("home-assistant.yml")
    job = workflow["jobs"]["install"]
    versions = job["strategy"]["matrix"]["ha"]
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    assert versions[0] == hacs["homeassistant"] and len(versions) >= 2 and job["strategy"]["fail-fast"] is False
    assert all(re.fullmatch(r"\d{4}\.\d+\.\d+", version) for version in versions)  # never `stable`, which moves
    text = steps_text(workflow, "install")
    assert "git archive HEAD custom_components/vigie" in text and "configuration.yaml" in text
    assert "ghcr.io/home-assistant/home-assistant:${{ matrix.ha }}" in text
    assert "--replay tests_ha/fixtures" in text and "tools/install_in_fresh_home_assistant.py" in text
    upload = next(step for step in job["steps"] if "upload-artifact@" in str(step.get("uses", "")))
    assert upload["with"]["name"] == "install-captures-${{ matrix.ha }}" and upload.get("if") == "always()"
    for trigger in ("push", "pull_request"):
        assert "tools/install_in_fresh_home_assistant.py" in workflow[True][trigger]["paths"]


def test_hassfest_and_hacs_are_run_with_the_category_stated_and_nothing_ignored() -> None:
    workflow = load("home-assistant.yml")
    assert any("home-assistant/actions/hassfest@" in str(step.get("uses", "")) for step in workflow["jobs"]["hassfest"]["steps"])
    hacs = next(step for step in workflow["jobs"]["hacs"]["steps"] if "hacs/action@" in str(step.get("uses", "")))
    assert hacs["with"]["category"] == "integration"
    # Every check runs: the catalogue of Home Assistant asks for a validation without `ignore`.
    assert "ignore" not in hacs["with"]
    assert str(hacs["with"]["comment"]).lower() == "false"  # read-only job
    # The action refuses a private repository: the job runs only once the repository is public.
    assert "github.event.repository.private" in workflow["jobs"]["hacs"]["if"]


def test_the_pinned_home_assistant_test_plugin_and_the_workflow_python_agree() -> None:
    requirements = (ROOT / "tests_ha" / "requirements.txt").read_text(encoding="utf-8")
    assert re.search(r"^pytest-homeassistant-custom-component==\d+\.\d+\.\d+$", requirements, re.M)
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    assert re.fullmatch(r"\d{4}\.\d+\.\d+", hacs["homeassistant"])


def test_the_image_leaves_the_integration_and_its_tests_out() -> None:
    lines = set((ROOT / ".dockerignore").read_text(encoding="utf-8").split())
    assert {"custom_components", "tests_ha", "hacs.json", ".venv-ha"} <= lines
