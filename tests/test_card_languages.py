"""The dashboard card in a language translated from its English texts (docs/card-languages.md), run in Node without a browser."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
CARD = ROOT / "custom_components" / "vigie" / "frontend" / "vigie-card.js"
SCRIPT = ROOT / "scripts" / "card_languages.mjs"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")


def node(code: str) -> Any:
    head = f"const m = await import({json.dumps(SCRIPT.as_uri())}); const card = m.openCard();\n"
    result = subprocess.run(["node", "--input-type=module", "-e", head + code], capture_output=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_nothing_is_broken_in_the_languages_of_the_card() -> None:
    """Lost variables and tags, empty and held texts, characters past Latin-1, digests of the files. A missing text is no fault."""
    result = subprocess.run(["node", str(SCRIPT)], capture_output=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_language_not_open_is_shown_in_english() -> None:
    said = node("""console.log(JSON.stringify({ open: card.OPEN_LANGS,
      langs: ['fr-FR', 'fr', 'en-GB', 'de', 'es-ES', 'pt', undefined].map((l) => card.langOf({ language: l }, () => {})) }));""")
    assert said == {"open": [], "langs": ["fr", "fr", "en", "en", "en", "en", "en"]}


def test_a_language_says_its_words_and_english_where_it_has_none() -> None:
    said = node("""card.holdWords('de', { Rain: 'Regen', 'fog \\u00a6 Fog': 'Nebel' });
      const { PHENOMENON, TEXT } = card.tables;
      console.log(JSON.stringify({ lang: card.langOf({ language: 'de-AT' }), rain: PHENOMENON.de.rain, fog: PHENOMENON.de.fog,
        wind: PHENOMENON.de.wind, dirs: TEXT.de.part_dirs, missing: Object.keys(TEXT.en).filter((k) => !(k in TEXT.de)) }));""")
    assert said["lang"] == "de"
    assert (said["rain"], said["fog"], said["wind"]) == ("Regen", "Nebel", "Wind")
    # East is "O" in German, where a French "O" is west.
    assert said["dirs"] == ["N", "NO", "O", "SO", "S", "SW", "W", "NW"]
    assert said["missing"] == []


def test_the_day_and_the_month_in_each_language() -> None:
    said = node("""console.log(JSON.stringify(Object.fromEntries(['fr', 'en', 'de', 'es', 'it', 'nl'].map((l) => [l, card.dayMonth(l, 1, 'x', ' ')]))));""")
    assert said == {"fr": "1<sup>er</sup> x", "en": "x 1", "de": "1. x", "es": "1 de x", "it": "1 x", "nl": "1 x"}


def test_a_word_agrees_with_its_count() -> None:
    said = node("console.log(JSON.stringify([1, '1', 2, 0, undefined].map((n) => card.agreed('{n} [Tag|Tage]', n))));")
    assert said == ["{n} Tag", "{n} Tag", "{n} Tage", "{n} Tage", "{n} Tage"]


def test_the_check_sees_the_faults_it_is_there_for() -> None:
    said = node("""const texts = [{ en: 'at {name}', key: 'at' }, { en: 'Red', key: 'level_red' }, { en: 'Red', key: 'run' }, { en: '<b>x</b> day', key: 'd' }];
      const faults = (words) => m.faults(words, texts).length;
      console.log(JSON.stringify([faults({ 'at {name}': 'in {name}' }), faults({ 'at {name}': 'in Name' }), faults({ Red: 'Rot' }),
        faults({ 'run \\u00a6 Red': 'Rot' }), faults({ '<b>x</b> day': 'x Tag' }), faults({ 'at {name}': '' }), faults({ 'coef. ': 'Koeff.' }),
        faults({ '{n} h': '{n} [Stunde|Stunden]' }), faults({ '{n} h': '{n} [Stunde]Stunden' })]));""")
    assert said == [0, 1, 1, 0, 1, 1, 1, 0, 1]


def test_what_limits_the_use_of_a_value_is_held() -> None:
    held = node("""console.log(JSON.stringify(m.cardTexts(card).filter(m.isHeld).map((t) => t.key)));""")
    assert {"sf_note", "runs_safety", "ecl_safety", "aval_note", "level_red"} <= set(held)


def loading(file: str) -> Any:
    """An open language asked three times by a card, its file being `file`: what is said before and after, what was asked, how often it draws."""
    return node(f"""const fs = await import('node:fs');
      const asked = []; let drawn = 0;
      console.loadWords = (url) => {{ asked.push(url.replace(/.*lang[/]/, 'lang/').replace(/=.*/, '')); return {file}; }};
      const source = fs.readFileSync({json.dumps(str(CARD))}, 'utf8').replace('const OPEN_LANGS = [];', "const OPEN_LANGS = ['de'];")
        .replace('import(`${{CARD_HOME}}lang', 'console.loadWords(`${{CARD_HOME}}lang');
      const open = m.openCard(source), hass = {{ language: 'de' }};
      const before = [1, 2, 3].map(() => open.langOf(hass, () => {{ drawn += 1; }}));
      await new Promise((done) => setTimeout(done, 20));
      console.log(JSON.stringify({{ before, after: open.langOf(hass, () => {{}}), asked, drawn, rain: open.tables.PHENOMENON.de?.rain ?? null }}));""")


def test_the_file_of_an_open_language_is_read_once_then_the_card_drawn_again() -> None:
    said = loading("Promise.resolve({ default: { Rain: 'Regen' } })")
    assert said == {"before": ["en"] * 3, "after": "de", "asked": ["lang/de.js?v"], "drawn": 3, "rain": "Regen"}


@pytest.mark.parametrize("file", ["Promise.reject(new Error('gone'))", "Promise.resolve({})"])
def test_a_file_that_cannot_be_read_leaves_the_card_in_english(file: str) -> None:
    said = loading(file)
    assert said == {"before": ["en"] * 3, "after": "en", "asked": ["lang/de.js?v"], "drawn": 0, "rain": None}
