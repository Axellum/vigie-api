"""The texts a visitor of the repository reads: a modest tone, no detail of the author's home network, both READMEs complete.

The repository is meant to be opened to the public (the decision is the owner's): nothing in it may promise
what a personal project cannot, name a private address, or leave a setting undocumented.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# What a visitor reads: the READMEs, the documents, the OpenAPI texts and the dashboard (all in app/).
PUBLIC_FILES = sorted(
    [
        *ROOT.glob("*.md"),
        *ROOT.glob("docs/**/*.md"),
        *(ROOT / "app").rglob("*.py"),
        *(ROOT / "tools").glob("*.py"),
        *(path for path in (ROOT / "scripts").glob("*") if path.is_file()),  # not __pycache__
        *ROOT.glob("changelog.d/*.md"),
        *ROOT.glob("sources.d/*.md"),
        *(ROOT / "demo").glob("*.*"),  # the online demo of the card (its page, script and style)
        ROOT / "Dockerfile",
        ROOT / "pyproject.toml",
        *(ROOT / ".github").rglob("*.yml"),
    ]
)

# Promises and marketing words a personal project does not make (English and French).
FORBIDDEN_WORDS = [
    r"100\s?%\s*(?:free|gratuit)",
    r"100\s?%\s*(?:availab|de disponib|disponib)",
    r"professional",
    r"professionnel",
    r"crisis[- ]room",
    r"salle de crise",
    r"mission[- ]critical",
    r"enterprise[- ]grade",
    r"world[- ]class",
    r"DEFCON",
]

# Details of a home network or of the author's machine.
PRIVATE_DETAILS = [
    r"\b192\.168\.\d{1,3}\.\d{1,3}\b",
    r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b",
    r"\b172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}\b",
    r"auxfilsdesidees(?!\.fr)",  # the folder name; the public site (vigie.auxfilsdesidees.fr) is fine
    r"\b[A-Z]:\\(?:Users|AuxFils)",
    r"@hotmail\.|@gmail\.|@outlook\.",
]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("pattern", FORBIDDEN_WORDS)
def test_no_promise_and_no_marketing_word(pattern: str) -> None:
    for path in PUBLIC_FILES:
        if path.name == "CHANGELOG.md":
            continue  # it may say which wording was removed
        match = re.search(pattern, read(path), re.IGNORECASE)
        assert match is None, f"{path.relative_to(ROOT)}: '{match.group(0)}'"


@pytest.mark.parametrize("pattern", PRIVATE_DETAILS)
def test_no_private_address_or_path(pattern: str) -> None:
    for path in PUBLIC_FILES:
        match = re.search(pattern, read(path), re.IGNORECASE if "hotmail" in pattern else 0)
        assert match is None, f"{path.relative_to(ROOT)}: '{match.group(0)}'"


def test_the_readmes_point_at_each_other_from_the_top() -> None:
    assert "README.fr.md" in "\n".join(read(ROOT / "README.md").splitlines()[:4])
    assert "README.md" in "\n".join(read(ROOT / "README.fr.md").splitlines()[:4])


def test_the_tone_is_modest_in_both_languages() -> None:
    english, french = read(ROOT / "README.md"), read(ROOT / "README.fr.md")
    assert "personal project" in english and "made with the help of AI" in english
    assert "shared in case it helps" in english and "no promise" in english
    assert "projet personnel" in french and "l'IA" in french and "au cas où" in french and "sans aucune promesse" in french
    assert "not an official warning service" in english.lower()
    assert "n'est pas un service d'alerte officiel" in french
    assert "do not replace official warnings" in english and "ne remplacent pas les alertes officielles" in french


def test_the_french_readme_is_written_with_its_accents() -> None:
    french = read(ROOT / "README.fr.md")
    for word in ("données", "écran", "météo", "vérifié", "à "):
        assert word in french, word


def test_the_run_page_documents_every_setting_the_code_reads_in_both_languages() -> None:
    settings = set()
    for path in (ROOT / "app").rglob("*.py"):
        settings |= set(re.findall(r"\bVIGIE_[A-Z_]+\b", read(path)))
    assert {"VIGIE_ENABLE_SIMULATION", "VIGIE_ENABLE_RAINVIEWER", "VIGIE_CONTACT", "VIGIE_DB_PATH"} <= settings
    for name in sorted(settings):
        for page in ("run.md", "run.fr.md"):
            assert f"`{name}`" in read(ROOT / "docs" / page), f"docs/{page} does not document {name}"


def test_the_api_pages_name_every_route_in_both_languages() -> None:
    """27 routes were in the code and in no document on 2026-12-22. The tiles of the radar are named by their beginning."""
    from app.main import app

    def bare(text: str) -> str:
        return re.sub(r"\{[^}]*\}", "{}", text)

    paths = [path for path in app.openapi()["paths"] if not path.endswith(".png")]
    assert len(paths) > 80
    for name, settings in (("api.md", "run.md"), ("api.fr.md", "run.fr.md")):  # the pre-alert route is told with its setting
        text = bare(read(ROOT / "docs" / name) + read(ROOT / "docs" / settings))
        # the whole route: `/v1/drought/departments` does not name `/v1/drought`
        missing = [path for path in paths if not re.search(re.escape(bare(path)) + r"(?![\w/{-])", text)]
        assert missing == [], name


def test_the_run_page_keeps_the_windows_instructions_generic_in_both_languages() -> None:
    for name in ("run.md", "run.fr.md"):
        text = read(ROOT / "docs" / name)
        assert "scripts\\run.ps1" in text and "New-NetFirewallRule" in text and "-LogFile" in text
        assert "<PC address>" in text or "<adresse du PC>" in text


def anchors(page: Path) -> set[str]:
    """The anchors GitHub gives to the headings of a page."""
    text = re.sub(r"^```.*?^```", "", read(page), flags=re.DOTALL | re.MULTILINE)
    titles = (re.sub(r"\[([^\]]*)\]\([^)]*\)|[`*]", r"\1", title) for title in re.findall(r"^#{1,6} (.+)$", text, re.MULTILINE))
    return {re.sub(r"[^\w\- ]", "", title.strip().lower()).replace(" ", "-") for title in titles}


def test_the_home_page_stays_short_and_every_link_of_the_guides_leads_somewhere() -> None:
    """The long sections of the README went to docs/ on 2026-12-27: a link, an image or an anchor must not be lost on the way."""
    pages = [ROOT / name for name in ("README.md", "README.fr.md")]
    for page in pages:
        assert len(read(page).splitlines()) <= 200, page.name
    pages += [ROOT / "docs" / f"{name}{lang}.md" for name in ("api", "run", "home-assistant", "install-home-assistant") for lang in ("", ".fr")]
    for page in pages:
        text = re.sub(r"^```.*?^```", "", read(page), flags=re.DOTALL | re.MULTILINE)
        links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'src="([^"]+)"', text)
        assert links
        for link in links:
            if link.startswith(("http://", "https://")):
                continue
            path, _, anchor = link.partition("#")
            target = (page.parent / path).resolve() if path else page
            assert target.exists(), f"{page.name}: {link}"
            if anchor and target.suffix == ".md":
                assert anchor in anchors(target), f"{page.name}: {link}"
