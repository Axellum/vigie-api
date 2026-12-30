"""Try the dashboard card in a real Home Assistant, and take captures of it (the `card` job of the Home Assistant workflow).

A throwaway Home Assistant runs in its official container with `custom_components/vigie` mounted, and the fake instance
replays the answers recorded for Biarritz (``python tools/fake_instance.py --replay tests_ha/fixtures``). This script:

1. finishes the onboarding with a throwaway user, in French, the place in Biarritz;
2. adds the Vigie entry through its config flow, pointed at the fake instance;
3. puts the card on a dashboard of its own, under a banner that says the data are a replay;
4. opens the dashboard in Chromium (Playwright) at a phone width and a wall width, in the dark and the light themes, goes
   through every page of the card by its bar (the Mountain page with a station at Chamonix: its weather is simulated at
   its two altitudes, see ``tools/fake_instance.py``; the Sea page with the beach of the spot recorded; the Map page without
   its background, which is not asked), and saves a capture of each; then opens the card's editor, adds a station, gives it
   its top altitude, and removes it.

With ``--card-from /local/vigie/vigie-card.js`` it also fails when the frontend loaded the card from anywhere else (ADR 0044:
the dashboard resource the integration lists where the www folder is served), and says whether it came compressed.

It fails when the frontend did not load the card, when the card shows no page or an error (then a capture
``echec_<width>_<theme>.png`` and what the card and Home Assistant said are kept), when a page of the card is missing,
when its home page or the Sea page of its beach does not fit the card (824 px high: it must neither scroll nor grow, with Home Assistant's
own fonts and line height) or cuts a text (an ellipsis) or crowds two neighbouring columns (their texts less than 3 px apart),
when a strip of its home page (the hours, the days) does not scroll when dragged by the mouse or the drag changes the page,
when the editor does not draw all its fields or its stations are not kept for the entry, or when the browser
logs an error of the card (or any uncaught error while
the editor is open). The other errors of Home Assistant's frontend are printed, with the elements their file names. Standard library and Playwright only; it never talks to anything but the
Home Assistant and the fake instance on this machine.

    python tools/card_in_home_assistant.py --ha http://127.0.0.1:8123 --instance http://127.0.0.1:8099 --out captures
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

PLACE = {"latitude": 43.48, "longitude": -1.56}  # Biarritz, a public place: the place of the recorded answers
WIDTHS = {"phone": (390, 1100), "wall": (1280, 900)}
PAGES = ("home", "details", "place", "sea", "map", "mountain")
# A station of the Mountain page, at a public place (the replay answers every station with the point recorded at Chamonix).
STATION = {"name": "Chamonix", "latitude": 45.92, "longitude": 6.87, "base_m": 1350, "top_m": 2400}
# What each tab of the Mountain page draws of a station when the instance gave its weather at both altitudes and its bulletin
# (sketch B, 2026-12-19: Area, Avalanche, Altitude; its titles are in capitals on the screen, and "24 h" holds a no-break space:
# compared without case, every space a space), and the credit of its sources under every tab.
MOUNTAIN_WORDS = {"domain": ("iso 0", "frise 72 h", "avalanches"), "avalanche": ("bulletin d’avalanches",),
                  "altitude": ("24 h · en haut et en bas",)}
MOUNTAIN_CREDIT = "données : météo-france ("
# What the Sea page draws of the beach of the spot recorded (its forecast, its verdicts and its bathing site).
SEA_WORDS = ("plage des corsaires", "vagues", "rafales", "surf", "vent", "maintenant", "infos plage et prévisions")
# What is cut or crowded in a page of the card: a text ended by an ellipsis, or the texts of two neighbouring columns less
# than 3 px apart (measured on the text itself: a cell stretched to its column hides where its text ends).
CROWDED = r"""(p) => {
  const out = [], box = (n) => { const r = document.createRange(); r.selectNodeContents(n); return r.getBoundingClientRect(); };
  for (const e of p.querySelectorAll('*')) {
    if (getComputedStyle(e).textOverflow === 'ellipsis' && e.scrollWidth > e.clientWidth + 0.5) out.push('cut: ' + e.textContent.trim().slice(0, 30));
  }
  for (const g of p.querySelectorAll('.gr')) {
    let prev = null;
    for (const cell of g.children) {
      let l = Infinity, r = -Infinity;
      const walk = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
      for (let t = walk.nextNode(); t; t = walk.nextNode()) {
        const b = t.textContent.trim() ? box(t) : null;
        if (b && b.width) { l = Math.min(l, b.left); r = Math.max(r, b.right); }
      }
      if (l === Infinity) continue;
      const text = cell.textContent.trim().replace(/\s+/g, ' ').slice(0, 12);
      if (prev && l - prev.r < 3) out.push('crowded: ' + prev.text + ' | ' + text);
      prev = { r, text };
    }
  }
  return out;
}"""
DASHBOARD = "essai-carte"  # a dashboard of its own (the default one is left as it is); no "vigie" in its address, which would pass for the card's
# The spot whose verdicts were recorded ("auto" would pick the Grande Plage, nearer the place, whose verdicts were not).
SPOT = "biarritz-plage-des-corsaires"
# Every `vigie-card` of the page, through the shadow roots of Home Assistant's elements.
FIND_CARDS = """() => {
    const found = [];
    const walk = (root) => root.querySelectorAll('*').forEach((el) => {
        if (el.tagName === 'VIGIE-CARD') found.push(el);
        if (el.shadowRoot) walk(el.shadowRoot);
    });
    walk(document);
    return found;
}"""
BANNER = (
    "**SIMULATION** — réponses de l'API enregistrées les 22 et 27/11/2026 et rejouées à l'heure du test "
    "(`tools/fake_instance.py --replay`) : ce n'est pas la météo du jour."
)


def call(url: str, data: Any = None, token: str | None = None, form: bool = False) -> Any:
    """A request to Home Assistant; JSON in, JSON out."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(request, timeout=30) as reply:
        text = reply.read().decode()
    return json.loads(text) if text else None


def wait_for(url: str, seconds: int = 300) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5):
                return
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(2)
    raise SystemExit(f"{url} did not answer within {seconds} s")


def onboard(ha: str) -> dict[str, Any]:
    """The onboarding of a fresh Home Assistant, with a throwaway user; the tokens of that user."""
    client_id = f"{ha}/"
    code = call(f"{ha}/api/onboarding/users", {"client_id": client_id, "name": "Test", "username": "test", "password": "test-only-in-ci", "language": "fr"})
    tokens = call(f"{ha}/auth/token", {"grant_type": "authorization_code", "code": code["auth_code"], "client_id": client_id}, form=True)
    for step in ("core_config", "analytics"):
        call(f"{ha}/api/onboarding/{step}", {}, tokens["access_token"])
    call(f"{ha}/api/onboarding/integration", {"client_id": client_id, "redirect_uri": f"{ha}/?auth_callback=1"}, tokens["access_token"])
    return tokens


def add_entry(ha: str, instance: str, token: str) -> None:
    """The Vigie entry, through its config flow (the steps a person clicks)."""
    flow = call(f"{ha}/api/config/config_entries/flow", {"handler": "vigie", "show_advanced_options": False}, token)
    result = call(f"{ha}/api/config/config_entries/flow/{flow['flow_id']}", {"name": "Vigie Biarritz", "advanced": {"url": instance}, "location": PLACE}, token)
    if result.get("type") != "create_entry":
        raise SystemExit(f"the config flow did not create the entry: {result}")


def ws(page: Page, message: dict[str, Any]) -> Any:
    return page.evaluate("(m) => document.querySelector('home-assistant').hass.callWS(m)", message)


def login(page: Page, ha: str, tokens: dict[str, Any], dark: bool) -> None:
    stored = {
        "access_token": tokens["access_token"],
        "token_type": "Bearer",
        "expires_in": tokens["expires_in"],
        "hassUrl": ha,
        "clientId": f"{ha}/",
        "expires": int(time.time() * 1000) + tokens["expires_in"] * 1000,
        "refresh_token": tokens["refresh_token"],
    }
    theme = {"theme": "default", "dark": dark}
    page.add_init_script(f"localStorage.setItem('hassTokens', {json.dumps(json.dumps(stored))});"
                         f"localStorage.setItem('selectedTheme', {json.dumps(json.dumps(theme))});")


def explain(page: Page, out: Path, label: str, errors: list[str]) -> str:
    """What the page shows when the card shows no page: a capture, and what the card and Home Assistant say."""
    page.screenshot(path=str(out / f"echec_{label}.png"), full_page=True)
    lines = [f"url: {page.url}"]
    lines.append("cards: " + json.dumps(page.evaluate(
        f"() => ({FIND_CARDS})().map((c) => (c.shadowRoot ? c.shadowRoot.textContent : '(no shadow root)').replace(/\\s+/g, ' ').slice(-300))"
    ), ensure_ascii=False))
    for message in ({"type": "vigie/card/data", "spot": SPOT}, {"type": "config_entries/get", "domain": "vigie"}):
        try:
            answer = page.evaluate("(m) => document.querySelector('home-assistant').hass.callWS(m).then((r) => ({ok: r}), (e) => ({error: e}))", message)
        except Exception as err:  # noqa: BLE001 - a diagnosis prints whatever went wrong
            answer = {"failed": str(err)}
        lines.append(f"{message['type']}: {json.dumps(answer, ensure_ascii=False)[:600]}")
    lines.extend(errors)
    return "\n  ".join(lines)


FRAME = re.compile(r"(https?://\S+?\.js):(\d+):(\d+)")


def near(page: Page, error: str) -> str:
    """The custom elements named in the file of Home Assistant's frontend an error points at (the files are minified: the
    names of the elements are what tells which one it was), and the code around the place."""
    match = FRAME.search(error)
    if not match:
        return ""
    url, line, column = match.group(1), int(match.group(2)), int(match.group(3))
    try:
        source = page.evaluate("(u) => fetch(u).then((r) => r.text())", url).split("\n")[line - 1]
    except Exception:  # noqa: BLE001 - a diagnosis that cannot read the file says nothing more
        return ""
    window = source if len(source) < 30_000 else source[max(0, column - 6000) : column + 2000]
    names = sorted(set(re.findall(r"[\"'`]((?:ha|hui|state|more-info|dialog|entity)-[a-z0-9-]+)[\"'`]", window)))
    return f"\n    near: {', '.join(names[:20]) or 'no element name'}\n    code: {source[max(0, column - 200) : column + 60]!r}"


def edit_stations(page: Page, out: Path) -> list[str]:
    """The stations of the editor, in Home Assistant's own form: the station given draws its position on a map and its two
    altitudes; "add a station" adds one at the place of Home Assistant, its top altitude typed in its box, and "remove" takes it
    away, each change kept by the integration for the entry (``vigie/card/stations``), the configuration of the card left
    as it was. What went wrong, or nothing."""
    stations = page.locator("vigie-card-editor .station")
    kept = "async () => (await document.querySelector('home-assistant').hass.callWS({ type: 'vigie/card/stations' })).stations"

    def wait_kept(test: str) -> None:
        """Until the stations kept, asked of the integration, pass the test: 10 seconds at most."""
        for _ in range(40):
            if page.evaluate(f"async () => {{ const s = (await ({kept})()) || []; return !!({test}); }}"):
                return
            page.wait_for_timeout(250)
        raise PlaywrightTimeout(f"the stations kept never passed {test}")

    try:
        stations.first.locator("ha-selector-location").wait_for(timeout=30_000)
        # The position's own form draws the latitude and the longitude as numbers too: the altitudes are the last two.
        if stations.first.locator("ha-selector-number").count() < 2:
            return ["the editor does not draw the two altitudes of a station"]
        page.locator("vigie-card-editor #st-add").click()
        top = stations.nth(1).locator("ha-selector-number").last.locator("input")
        top.wait_for(timeout=30_000)
        wait_kept("s.length === 2")
        added = page.evaluate(kept)
        if len(added) != 2 or (added[1].get("latitude"), added[1].get("longitude")) != (PLACE["latitude"], PLACE["longitude"]):
            return [f"the station added is not at the place of Home Assistant: {added}"]
        top.fill("2000")
        wait_kept("s[1]?.top_m === 2000")
        if page.evaluate("() => window.__configs.some((c) => JSON.stringify(c.stations) !== JSON.stringify(window.__configs[0].stations))"):
            return ["the stations of the card's configuration changed with those of the entry"]
        page.wait_for_timeout(1500)  # the map of the new station drawn
        page.locator("#editeur").screenshot(path=str(out / "wall_sombre_editeur_stations.png"))
        stations.nth(1).locator(".bar button").click()
        wait_kept("s.length === 1")
        if page.evaluate(kept) != [STATION] or stations.count() != 1:
            return [f"removing the station added left {page.evaluate(kept)}"]
    except PlaywrightTimeout as err:
        return [f"the stations of the editor: {err.message.splitlines()[0]} (stations kept: {page.evaluate(kept)})"]
    return []


def mountain_gestures(page: Page, card: Any) -> list[str]:
    """The range of the ribbon of the Mountain page, dragged to the right with the mouse, then moved by the arrows of the keyboard,
    and the arrow of its pill pressed by Enter: its hour moves, the card stays on its Mountain page and the focus where it was (a
    drag and the arrows left the page for the Map page, an arrow of the pill lost the focus: review of 2026-12-19)."""
    problems: list[str] = []

    def shown() -> str | None:
        return card.locator('.nav button[aria-selected="true"]').get_attribute("data-go")

    def focus() -> str | None:
        return card.evaluate(
            "(c) => { const e = c.shadowRoot.activeElement; return !e ? null : e.dataset.mtnStep ?? (e.matches('[data-mtn-range]') ? 'range' : e.tagName); }")

    rng = card.locator(".page [data-mtn-range]")
    rng.scroll_into_view_if_needed()
    box = rng.bounding_box()
    if not box:
        return ["the range of the ribbon is not drawn"]
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 5, y)
    page.mouse.down()
    page.mouse.move(box["x"] + min(170, box["width"] - 5), y, steps=12)
    page.mouse.up()
    page.wait_for_timeout(300)
    if shown() != "mountain" or not int(rng.input_value() or 0):
        return [f"dragged to the right, the range of the ribbon left the page for {shown()!r} or stayed at its first hour"]
    before = int(rng.input_value())
    rng.focus()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(300)
    if shown() != "mountain" or int(rng.input_value() or 0) != before + 1 or focus() != "range":
        problems.append(f"moved by the arrows of the keyboard, the range is at {rng.input_value()} (not {before + 1}) on {shown()!r}, the focus on {focus()!r}")
    card.locator('.page [data-mtn-step="1"]').focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    if shown() != "mountain" or int(rng.input_value() or 0) != before + 3 or focus() != "1":
        problems.append(f"the arrow of the pill pressed twice: the range at {rng.input_value()} (not {before + 3}), the focus on {focus()!r}")
    return problems


def drag_strips(page: Page, card: Any) -> list[str]:
    """Drag each strip of the home page (the hours, the days) from right to left with the mouse, as on a desktop: a strip that
    holds more than it shows scrolls, and the card stays on its home page (a swipe changes the page everywhere else on it). The
    answer recorded at Biarritz has no hours: its days scroll on a phone (10 days, 7 in view) and all show on a wall screen."""
    strips = card.locator(".defil")
    if not strips.count():
        return ["no strip of hours or days"]
    problems = []
    for i in range(strips.count()):
        strip = strips.nth(i)
        name = {"h": "the hours", "d": "the days"}.get(strip.get_attribute("data-defil") or "", "a strip")
        strip.scroll_into_view_if_needed()
        box = strip.bounding_box()
        if not box:
            problems.append(f"the strip of {name} is not drawn")
            continue
        room = strip.evaluate("(d) => d.scrollWidth - d.clientWidth")
        y = box["y"] + box["height"] / 2
        page.mouse.move(box["x"] + box["width"] - 20, y)
        page.mouse.down()
        page.mouse.move(box["x"] + 20, y, steps=12)
        page.mouse.up()
        page.wait_for_timeout(300)
        scrolled = strip.evaluate("(d) => d.scrollLeft")
        shown = card.locator('.nav button[aria-selected="true"]').get_attribute("data-go")
        if room > 1 and scrolled < min(50, room - 1):
            problems.append(f"dragged by the mouse, the strip of {name} scrolled by {scrolled} px of {room}")
        if shown != "home":
            problems.append(f"dragging the strip of {name} changed the page, to {shown}")
            card.locator('.nav button[data-go="home"]').click()
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--ha", default="http://127.0.0.1:8123")
    parser.add_argument("--instance", default="http://127.0.0.1:8099")
    parser.add_argument("--out", type=Path, default=Path("captures"))
    parser.add_argument("--card-from", help="the path the frontend must load the card from, e.g. /local/vigie/vigie-card.js")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)

    wait_for(f"{args.ha}/api/onboarding")  # answers without a user while the onboarding is not done
    tokens = onboard(args.ha)
    token = tokens["access_token"]
    add_entry(args.ha, args.instance, token)
    problems: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for dark in (True, False):
            for name, (width, height) in WIDTHS.items():
                context = browser.new_context(viewport={"width": width, "height": height}, locale="fr-FR", timezone_id="Europe/Paris")
                # The background of the Map page (OpenFreeMap) is not asked: the page says it could not load it, and the run talks
                # to nothing but this Home Assistant and the fake instance.
                context.route(re.compile(r"^https://tiles\.openfreemap\.org/"), lambda route: route.abort())
                page = context.new_page()
                errors: list[str] = []
                phase = ["dashboard"]  # or "editor": what was on the screen when an error came
                # the stack names the file an uncaught error came from (`/vigie/vigie-card.js` for the card)
                page.on("pageerror", lambda err, errors=errors, phase=phase: errors.append(f"[{phase[0]}] page error: {err.message} {err.stack or ''}"))
                page.on("console", lambda msg, errors=errors, phase=phase: errors.append(f"[{phase[0]}] console: {msg.text}") if msg.type == "error" else None)
                # a console error "Failed to load resource" does not say which: the answer does
                page.on("response", lambda r, errors=errors, phase=phase: errors.append(f"[{phase[0]}] HTTP {r.status}: {r.url}") if r.status >= 400 else None)
                loaded: list[tuple[str, str]] = []  # where the card's file came from, and its encoding
                page.on("response", lambda r, loaded=loaded: loaded.append((urllib.parse.urlsplit(r.url).path, r.headers.get("content-encoding", "none"))) if r.url.split("?")[0].endswith("/vigie-card.js") else None)
                login(page, args.ha, tokens, dark)
                connected = "() => document.querySelector('home-assistant')?.hass?.connected"
                if dark and name == "phone":  # once: the place, the language, and the dashboard
                    page.goto(f"{args.ha}/profile")
                    page.wait_for_function(connected, timeout=60_000)
                    ws(page, {"type": "config/core/update", **PLACE, "time_zone": "Europe/Paris", "country": "FR", "language": "fr",
                              "unit_system": "metric", "currency": "EUR", "location_name": "Biarritz"})
                    ws(page, {"type": "frontend/set_user_data", "key": "language", "value": {
                        "language": "fr", "number_format": "language", "time_format": "language", "date_format": "language",
                        "first_weekday": "language", "time_zone": "local"}})
                    ws(page, {"type": "lovelace/dashboards/create", "url_path": DASHBOARD, "title": "Vigie", "icon": "mdi:eye",
                              "show_in_sidebar": True, "require_admin": False})
                    ws(page, {"type": "lovelace/config/save", "url_path": DASHBOARD, "config": {"title": "Vigie", "views": [{
                        "title": "Vigie", "path": "carte", "panel": True,
                        "cards": [{"type": "vertical-stack", "cards": [{"type": "markdown", "content": BANNER}, {"type": "custom:vigie-card", "spot": SPOT, "stations": [STATION]}]}],
                    }]}})
                page.goto(f"{args.ha}/{DASHBOARD}/carte")
                page.wait_for_function(connected, timeout=60_000)
                theme = "sombre" if dark else "clair"
                # A dashboard resource is loaded when the dashboard reads its resources, after the connection (ADR 0044);
                # the frontend's own extra modules, before it.
                defined = "() => !!customElements.get('vigie-card') && (window.customCards || []).some((c) => c.type === 'vigie-card')"
                try:
                    page.wait_for_function(defined, timeout=30_000)
                    served = True
                except PlaywrightTimeout:
                    served = False
                if not served:
                    problems.append(f"{name}: the frontend did not load the card")
                    context.close()
                    continue
                print(f"({name}/{theme}: the card came from {loaded})")  # a new browser context each time: never from a cache
                if args.card_from and not any(path == args.card_from for path, _ in loaded):
                    problems.append(f"{name}/{theme}: the card came from {loaded}, not from {args.card_from}")
                card = page.locator("vigie-card")
                try:
                    card.locator(".page").wait_for(timeout=60_000)
                except PlaywrightTimeout:
                    problems.append(f"{name}/{theme}: the card shows no page\n  {explain(page, args.out, f'{name}_{theme}', errors)}")
                    context.close()
                    continue
                # Home Assistant applies the theme when its list of themes arrives, and skips it when its configuration has not
                # arrived yet (`_applyTheme` of the frontend's themes-mixin.ts): `darkMode` then stays unset until the next change
                # of theme or of the browser's colour scheme. A change of the colour scheme makes it apply the theme asked (the
                # stored `selectedTheme`, whose `dark` is explicit) once more; the scheme ends as the theme asked.
                dark_mode = "() => document.querySelector('home-assistant')?.hass?.themes?.darkMode"
                if page.evaluate(dark_mode) is None:
                    print(f"({name}/{theme}: Home Assistant had not applied its theme; it is applied again)")
                for scheme in ("light", "dark") if dark else ("dark", "light"):
                    page.emulate_media(color_scheme=scheme)
                try:
                    page.wait_for_function(f"(d) => ({dark_mode})() === d", arg=dark, timeout=30_000)
                except PlaywrightTimeout:
                    pass  # said just below
                dark_seen = page.evaluate("() => document.querySelector('home-assistant').hass.themes.darkMode")
                if dark_seen is not dark:
                    problems.append(f"{name}: dark mode is {dark_seen}, {dark} was asked")
                # the whole screen once Home Assistant has finished drawing it: its launch screen gone, the banner drawn
                try:
                    page.wait_for_function("() => !document.getElementById('ha-launch-screen')", timeout=30_000)
                    page.get_by_text("SIMULATION").first.wait_for(timeout=30_000)
                except PlaywrightTimeout:
                    print(f"({name}/{theme}: Home Assistant had not finished drawing the screen after 30 s)")
                page.wait_for_timeout(1000)
                page.screenshot(path=str(args.out / f"{name}_{theme}_tableau.png"))
                shown = card.locator(".nav button").evaluate_all("(buttons) => buttons.map((b) => b.dataset.go)")
                missing = [p for p in PAGES if p not in shown]
                if missing:
                    problems.append(f"{name}: pages missing from the bar: {missing}")
                for page_id in shown:
                    card.locator(f'.nav button[data-go="{page_id}"]').click()
                    card.locator(f'.nav button[data-go="{page_id}"][aria-selected="true"]').wait_for()
                    text = card.locator(".page").inner_text()
                    if not text.strip() or "ne répondent pas" in text:
                        problems.append(f"{name}/{page_id}: empty or in error: {text[:120]!r}")
                    if page_id == "mountain":  # each tab, its own words and the credit, then the first tab again
                        for tab, words in MOUNTAIN_WORDS.items():
                            card.locator(f'.page [data-mtn-tab="{tab}"]').click()
                            card.locator(f'.page [data-mtn-tab="{tab}"][aria-pressed="true"]').wait_for()
                            seen = re.sub(r"\s", " ", card.locator(".page").inner_text().lower())
                            if absent := [w for w in (*words, MOUNTAIN_CREDIT) if w not in seen]:
                                problems.append(f"{name}/{theme}/mountain/{tab}: no {absent} in {seen[:160]!r}")
                            if tab != "domain":
                                card.screenshot(path=str(args.out / f"{name}_{theme}_mountain_{tab}.png"))
                            else:
                                problems += [f"{name}/{theme}/mountain: {p}" for p in mountain_gestures(page, card)]
                        card.locator('.page [data-mtn-tab="domain"]').click()
                        card.locator('.page [data-mtn-tab="domain"][aria-pressed="true"]').wait_for()
                        try:  # its landscape, which the integration serves (ADR 0144)
                            card.locator(".lsc canvas.vu").wait_for(timeout=15_000)
                            page.wait_for_timeout(600)  # it fades in
                        except PlaywrightTimeout:
                            problems.append(f"{name}/{theme}/mountain: no landscape")
                    if page_id == "sea":  # the beach is asked when the page is drawn: its answer replaces the page of before
                        try:
                            card.locator(".page .mc-hours").wait_for(timeout=30_000)
                        except PlaywrightTimeout:
                            pass  # said just below
                        text = card.locator(".page").inner_text()
                        if absent := [w for w in SEA_WORDS if w not in re.sub(r"\s", " ", text.lower())]:
                            problems.append(f"{name}/{theme}/sea: no {absent} in {text[:160]!r}")
                        extra = card.locator(".mc-extra summary")
                        extra.click()
                        if "qualité de l’eau" not in card.locator(".page").inner_text().lower():
                            problems.append(f"{name}/{theme}/sea: missing bathing water classification")
                        extra.click()
                        card.locator(".page").evaluate("(p) => p.scrollTop = 0")
                    card.screenshot(path=str(args.out / f"{name}_{theme}_{page_id}.png"))
                    if page_id in ("home", "sea"):  # these pages fit the 824 px of the card, neither scrolling nor growing it
                        over = card.locator(".page").evaluate("(p) => p.scrollHeight - p.clientHeight")
                        if over > 0:
                            problems.append(f"{name}/{theme}/{page_id}: {over} px taller than the card, it scrolls")
                        if card.evaluate("(c) => c.shadowRoot.querySelector('ha-card').classList.contains('grand')"):
                            problems.append(f"{name}/{theme}/{page_id}: taller than 824 px, the card grows")
                        crowded = card.locator(".page").evaluate(CROWDED)
                        if crowded:
                            problems.append(f"{name}/{theme}/{page_id}: {'; '.join(crowded[:4])}")
                    if page_id == "home":  # its strips of the hours and the days scroll sideways, dragged by the mouse; the page stays
                        problems.extend(f"{name}/{theme}/home: {problem}" for problem in drag_strips(page, card))
                        card.screenshot(path=str(args.out / f"{name}_{theme}_home_defile.png"))
                if dark and name == "wall":  # the editor of the card, in Home Assistant's own form
                    phase[0] = "editor"
                    # The whole editor, down to its second station (a map each): about 3,600 px since the style of the forecasts
                    # (2026-12-12), some 400 more with the settings of the home page (2026-12-13: two styles and the list of the
                    # blocks); the editor is fixed on the page, what is under the viewport cannot be clicked.
                    page.set_viewport_size({"width": width, "height": 4800})
                    page.evaluate("""async () => {
                        const holder = document.createElement('div');
                        holder.id = 'editeur';
                        holder.style.cssText = 'position:fixed;inset:20px auto auto 20px;width:520px;padding:16px;z-index:9999;' +
                          'background:var(--card-background-color,#1c1c1c);border-radius:12px';
                        const editor = document.createElement('vigie-card-editor');
                        window.__configs = [];  // what the editor gives Home Assistant, change after change
                        editor.addEventListener('config-changed', (ev) => window.__configs.push(ev.detail.config));
                        editor.setConfig({ type: 'custom:vigie-card', spot: 'auto', stations: [STATION] });
                        editor.hass = document.querySelector('home-assistant').hass;
                        holder.appendChild(editor);
                        // Inside Home Assistant's own tree, where its dialogs open: its pickers take their words from a
                        // context the `home-assistant` element provides (under <body> the entity picker throws).
                        document.querySelector('home-assistant').shadowRoot.appendChild(holder);
                    }""".replace("[STATION]", json.dumps([STATION])))
                    page.locator("vigie-card-editor ha-form").first.wait_for(timeout=30_000)
                    # The weather entity of the home is in the last section, closed until a person opens it.
                    page.locator("vigie-card-editor details:not([open]) > summary").last.click()
                    try:  # that field, in Home Assistant's own entity picker
                        page.locator("vigie-card-editor ha-entity-picker").wait_for(timeout=30_000)
                    except PlaywrightTimeout:
                        problems.append(f"{name}/{theme}: the editor does not draw its field of the weather entity")
                    # The settings of the home page (2026-12-13): a style for the hours and one for the days, the blocks shown.
                    # Each section of the editor has its form; the blocks are rows to tick and to put in order.
                    fields = page.locator("vigie-card-editor ha-form").evaluate_all("(forms) => forms.flatMap((f) => (f.schema || []).map((s) => s.name))")
                    fields += ["home_blocks"] if page.locator("vigie-card-editor #blocks [data-check]").count() == 6 else []
                    missing = [k for k in ("hours_style", "days_style", "home_blocks", "home_hours", "home_touch", "idle_delay") if k not in fields]
                    if missing:
                        problems.append(f"{name}/{theme}: the editor does not offer {', '.join(missing)} (fields: {fields})")
                    problems.extend(f"{name}/{theme}: {problem}" for problem in edit_stations(page, args.out))
                    page.wait_for_timeout(1500)
                    page.locator("#editeur").screenshot(path=str(args.out / "wall_sombre_editeur.png"))
                # Home Assistant logs errors of its own in a container without hardware (Bluetooth, USB...): only the
                # card's fail the run, and any uncaught error while only the editor of the card changed the screen; the
                # others are printed.
                ours = [e for e in errors if "vigie" in e.lower() or e.startswith("[editor] page error")]
                problems.extend(f"{name}/{theme}: {error}{near(page, error) if 'page error' in error else ''}" for error in ours)
                for error in errors:
                    if error not in ours:
                        print(f"(not the card) {name}/{theme}: {error}{near(page, error) if 'page error' in error else ''}")
                context.close()
        browser.close()
    print("\n".join(sorted(path.name for path in args.out.glob("*.png"))))
    if problems:
        print("PROBLEMS:\n" + "\n".join(problems), file=sys.stderr)
        return 1
    print(f"The card loads, shows its {len(PAGES)} pages and logs no error, at both widths and in both themes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
