"""The files HACS and hassfest read: manifest, translations, icons, `hacs.json`, and the public text."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "vigie"


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def keys(tree: Any, prefix: str = "") -> set[str]:
    """Every path of a nested dict, e.g. `config.step.user.title`."""
    if not isinstance(tree, dict):
        return {prefix}
    found: set[str] = set()
    for key, value in tree.items():
        found |= keys(value, f"{prefix}.{key}" if prefix else key)
    return found


def test_the_manifest() -> None:
    manifest = load(COMPONENT / "manifest.json")
    assert manifest["domain"] == "vigie" == COMPONENT.name
    assert list(manifest)[:2] == ["domain", "name"] and list(manifest)[2:] == sorted(list(manifest)[2:])  # hassfest: sorted keys
    assert manifest["config_flow"] is True
    # what a house gets by default: the public instance, read over the Internet; a push comes only from an instance with a scheduler
    assert manifest["iot_class"] == "cloud_polling"
    # shown and searched in the Marketplace: one to three, from https://contributors.home-assistant.io/core/integrations/categories/
    assert manifest["categories"] == ["weather_alerts.forecasts", "weather_alerts.public_warnings"]
    assert manifest["requirements"] == []  # what Home Assistant ships (aiohttp, yarl, voluptuous, astral)
    assert manifest["dependencies"] == ["websocket_api"]  # the commands of the dashboard card (ADR 0042)
    # the card is served once they run, and listed as a dashboard resource once the dashboards are set up (ADR 0044); never required
    assert manifest["after_dependencies"] == ["frontend", "http", "lovelace"]
    # a SemVer version, a test version (pre-release) included: HACS offers 0.13.0-rc.1 only where beta versions are shown
    assert re.fullmatch(r"\d+\.\d+\.\d+(-(alpha|beta|rc)\.\d+)?", manifest["version"])
    assert manifest["documentation"].startswith("https://github.com/Axellum/vigie-api")
    assert manifest["issue_tracker"] == "https://github.com/Axellum/vigie-api/issues"


def test_hacs_json() -> None:
    hacs = load(ROOT / "hacs.json")
    assert hacs["name"] == "Vigie" and re.fullmatch(r"\d{4}\.\d+\.\d+", hacs["homeassistant"])
    assert (ROOT / "custom_components").is_dir() and [p.name for p in (ROOT / "custom_components").iterdir() if p.is_dir() and p.name != "__pycache__"] == ["vigie"]


def test_the_marketplace_page_is_about_home_assistant() -> None:
    """The Marketplace leaves out what stands between its markers: a beginner must not read that a server has to be run, nor how to
    install what the page has a button for."""
    start, end = "<!-- ha-marketplace:exclude-start -->", "<!-- ha-marketplace:exclude-end -->"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert re.findall(r"ha-marketplace:exclude-(start|end) -->", readme) == ["start", "end"] * readme.count(start)
    page = re.sub(f"{start}.*?{end}", "", readme, flags=re.DOTALL)
    sections = re.findall(r"^## (.+)$", page, re.MULTILINE)
    assert sections == ["What you get", "Set it up", "Three useful automations", "Before you rely on it", "Licence, data and credits"]
    assert "curl " not in page and "docker" not in page.lower()


def test_the_help_of_the_weather_option_counts_the_sensors_it_adds() -> None:
    source = (COMPONENT / "sensor.py").read_text(encoding="utf-8")
    added = source.split("if runtime.weather is not None:")[1].split("]")[0].count("(runtime.weather)")
    words = {5: ("five sensors", "cinq capteurs")}[added]
    for name, word in zip(("en", "fr"), words, strict=True):
        assert word in load(COMPONENT / "translations" / f"{name}.json")["options"]["step"]["init"]["data_description"]["weather_and_card"]


def test_strings_json_is_the_english_translation() -> None:
    assert load(COMPONENT / "strings.json") == load(COMPONENT / "translations" / "en.json")


def test_french_has_every_key_of_english_and_nothing_more() -> None:
    english, french = load(COMPONENT / "translations" / "en.json"), load(COMPONENT / "translations" / "fr.json")
    assert keys(french) == keys(english)


def test_french_keeps_the_placeholders_and_the_accents() -> None:
    english, french = load(COMPONENT / "translations" / "en.json"), load(COMPONENT / "translations" / "fr.json")
    for path in keys(english):
        e, f = english, french
        for part in path.split("."):
            e, f = e[part], f[part]
        assert set(re.findall(r"\{\w+\}", e)) == set(re.findall(r"\{\w+\}", f)), path
    text = json.dumps(french, ensure_ascii=False)
    assert "Terminée" in text and "Aggravée" in text and "Rayon des rivières" in text


def test_no_translated_string_holds_a_url() -> None:
    """hassfest refuses it ("please use description placeholders instead"): the example address is a placeholder."""
    for name in ("strings.json", "translations/en.json", "translations/fr.json"):
        for path in keys(load(COMPONENT / name)):
            value: Any = load(COMPONENT / name)
            for part in path.split("."):
                value = value[part]
            assert "://" not in value, f"{name}: {path}"


def test_every_state_and_event_type_the_code_can_produce_is_translated() -> None:
    from custom_components.vigie.const import EVENT_NEW_EARTHQUAKE, EVENT_TYPES, MAX_LEVEL_STATES, PREALERT_LEVEL_STATES

    english = load(COMPONENT / "translations" / "en.json")["entity"]
    assert set(english["sensor"]["max_level"]["state"]) == set(MAX_LEVEL_STATES)
    assert set(english["sensor"]["experimental_prealert"]["state"]) == set(PREALERT_LEVEL_STATES)
    assert set(english["event"]["vigilance"]["state_attributes"]["event_type"]["state"]) == set(EVENT_TYPES)
    assert set(english["event"]["earthquake"]["state_attributes"]["event_type"]["state"]) == {EVENT_NEW_EARTHQUAKE}
    french = load(COMPONENT / "translations" / "fr.json")["entity"]
    assert french["sensor"]["strongest_earthquake"]["name"] == "Séisme le plus fort"
    assert french["event"]["earthquake"]["state_attributes"]["event_type"]["state"][EVENT_NEW_EARTHQUAKE] == "Nouveau séisme"
    icons = load(COMPONENT / "icons.json")["entity"]
    assert set(icons["sensor"]["max_level"]["state"]) == set(MAX_LEVEL_STATES)
    for platform, entities in english.items():  # an entity without its icon shows an eye
        assert set(icons[platform]) == set(entities), platform


@pytest.mark.parametrize("path", sorted(COMPONENT.rglob("*.py")) + sorted(COMPONENT.rglob("*.json")), ids=lambda p: p.name)
def test_nothing_private_in_the_integration(path: Path) -> None:
    content = path.read_text(encoding="utf-8")
    if path.name == "const.py":  # the address of the public instance is public: it is the one thing allowed, once, in one file
        public = 'PUBLIC_INSTANCE_URL: Final = "https://vigie.auxfilsdesidees.fr"\n'
        assert content.count(public) == 1
        content = content.replace(public, "")
    assert not re.search(r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b", content), path.name
    assert not re.search(r"@(?:gmail|hotmail|outlook)\.", content, re.IGNORECASE), path.name
    assert not re.search(r"auxfilsdesidees|[A-Z]:\\\\(?:Users|AuxFils)", content, re.IGNORECASE), path.name
