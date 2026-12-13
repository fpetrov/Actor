"""Exercise the local debrief reader offline with fictional counters or a scripted run."""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
from urllib.parse import urlparse


PAGE = Path(__file__).resolve().parents[1] / "docs" / "vigil-debrief" / "index.html"


def sample():
    seat = dict(outside=5, incomplete=False, rune_sights=1, rune_reports=2,
                near_beast=dict(observed_s=4.3, longest_still_s=.24),
                near_workshop=dict(observed_s=0, longest_still_s=0),
                street=dict(heard=4, openings=1, answers=1, requests=3, accepted=2, declined=1, ready=0),
                after_accepting=dict(walked=1, at_place=0, bandage=0, order=0, altar=0, bell=0, laid=1))
    second = dict(seat, outside=2, incomplete=True, rune_sights=0, rune_reports=0,
                  street=dict(heard=1, openings=1, answers=0, requests=0, accepted=0, declined=0, ready=0),
                  after_accepting=None, near_beast=None, near_workshop=dict(observed_s=4, longest_still_s=1.32))
    third = dict(seat, street=dict(seat["street"], heard=3, openings=0, answers=0),
                 near_beast=dict(observed_s=1, longest_still_s=0), rune_reports=0)
    return dict(schema="vigil.local-debrief.v1", agents=[seat, second, third],
                councils=[dict(day=1, confirmed=True, human=3, agents=[2, 3, 1], residents=2),
                          dict(day=3, confirmed=False, human=0, agents=[None, 1, 2], residents=None)],
                exchanges=[dict(day=1, confirmed=True, invitations=3, next_within_9s=2,
                                reply_phrases=1, quiet=1, continued=0, unknown=0),
                           dict(day=3, confirmed=False)],
                hidden="<img src=https://example.invalid/secret>")


def check(ok):
    if not ok:
        raise RuntimeError("Unexpected rendering or data disclosure")


def verify(pictures=None, rehearsal=None):
    from playwright.sync_api import sync_playwright
    if pictures:
        pictures.mkdir(parents=True, exist_ok=False)
    errors = []
    with sync_playwright() as client:
        browser = client.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(offline=True, service_workers="block")
        page = context.new_page()
        page.set_default_timeout(3500)
        page.on("request", lambda r: errors.append("network") if urlparse(r.url).scheme != "file" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda e: errors.append(e.text) if e.type == "error" else None)
        page.goto(PAGE.as_uri())

        def picture(kind):
            check(page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
              [...document.querySelectorAll('dl > div, dd, button, label, .panel, .heading, th, td, header')]
              .every(e => e.scrollWidth <= e.clientWidth + 1)"""))
            if pictures:
                page.screenshot(path=str(pictures / f"{kind}-{width}.png"), full_page=True)

        def load(row, *, invalid=False):
            content = json.dumps(row).encode() if isinstance(row, dict) else row
            if page.locator("#clear").is_visible():
                page.locator("#clear").click()
            page.locator("#file").set_input_files(
                dict(name="private-sample.json", mimeType="application/json", buffer=content))
            page.locator("#error" if invalid else "#report").wait_for()
            check(page.locator("#report").is_visible() != invalid)
            check("private-sample" not in page.content() and "example.invalid" not in page.content())

        row = sample()
        for width in (1280, 840, 390, 320):
            page.set_viewport_size(dict(width=width, height=840))
            picture("intro")
            load(row)
            check(page.locator("#council meter").evaluate_all("ns => ns.map(n => n.value)") == [3, 2, 3, 1, 2])
            check(page.locator("#listener .panel").count() == 4)
            check("0,24" in page.locator("#listener").inner_text())
            check("Положил бинт рядом" in page.locator("#listener").inner_text())
            check(page.locator("#comparison td").all_text_contents() == list("411110300"))
            check("Звёздочкой" in page.locator("#comparison").inner_text())
            picture("counts")
            page.select_option("#topic", "requests")
            check(page.locator("#comparison td").all_text_contents() == list("32200—322"))
            page.locator("#comparison button").nth(1).click()
            check(page.locator("#seat").input_value() == "1")
            check(page.locator("#seat").evaluate("e => document.activeElement === e"))
            check("пропуски" in page.locator("#listener").inner_text())
            page.select_option("#topic", "runes")
            check(page.locator("#comparison td").all_text_contents() == list("120010"))
            check(page.locator("#comparison [aria-pressed=true]").inner_text() == "Агент 2 *")
            page.select_option("#topic", "night")
            check(page.locator("#comparison td").all_text_contents() == ["0,24 с", "—", "—", "1,32 с", "0 с", "—"])
            picture("night")
            page.select_option("#day", "3")
            page.select_option("#seat", "2")
            check(page.locator("#comparison [aria-pressed=true]").inner_text() == "Агент 3")
            check("Неполный подсчёт" in page.locator("#council").inner_text())
            picture("partial")
            page.locator("#clear").click()
            check(not page.locator("#council").text_content() and not page.locator("#listener").text_content())
            check(not page.locator("#comparison").text_content() and not page.locator("#topic").text_content())
            check(page.locator("#file").evaluate("e => !e.files.length"))
        first = row["agents"][0]
        earlier = {k: v for k, v in first["after_accepting"].items() if k != "laid"}
        load({**row, "agents": [{**first, "after_accepting": earlier}, *row["agents"][1:]]})
        check("Положил бинт рядом" not in page.locator("#listener").inner_text())
        seat = {**first, "street": None, "after_accepting": None}
        observer = dict(schema=row["schema"], agents=[seat]*8, exchanges=[],
                        councils=[dict(day=1, confirmed=True, human=None, agents=[1]*8, residents=0)])
        load(observer)
        check("наблюдателя" in page.locator("#council").inner_text())
        check(page.locator("#listener .panel").count() == 2)
        check(page.locator("#topic option").all_text_contents() == ["Сбор руны", "Остановки ночью"])
        check(page.locator("#comparison tbody tr").count() == 8)
        picture("observer")
        load(dict(schema=row["schema"], agents=[seat], councils=[]))
        check("не содержит" in page.locator("#council").inner_text() and page.locator("#seat").is_disabled())
        check(not page.locator("#comparison").is_visible() and not page.locator("#topics").is_visible())
        for bad in (b"not json", b" " * 262145, {**row, "schema": "other"}, {**row, "agents": []},
                    {**row, "exchanges": row["exchanges"]*2}, {**row, "councils": row["councils"][::-1]}):
            load(bad, invalid=True)
        for group, key, value in (("agents", "outside", True), ("agents", "rune_sights", "injected"),
                                  ("agents", "near_beast", dict(observed_s=1, longest_still_s=2)),
                                  ("councils", "human", -1), ("exchanges", "quiet", 0),
                                  ("exchanges", "reply_phrases", 3)):
            bad = deepcopy(row)
            bad[group][0][key] = value
            load(bad, invalid=True)
        if rehearsal:
            probe = json.loads((rehearsal / "rehearsal.json").read_text())
            check(probe["scripted"] is True)
            load(probe)
            check("Сценарный игрок" in page.locator("#council").inner_text())
        context.close()
        browser.close()
    if errors:
        raise RuntimeError(errors)
    print("Offline debrief, 4 widths, 4 comparisons, 12 invalid inputs, observer and incomplete speech passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pictures", type=Path)
    parser.add_argument("--rehearsal", type=Path, help="Optional room with a scripted rehearsal.json")
    options = parser.parse_args()
    verify(options.pictures, options.rehearsal)
