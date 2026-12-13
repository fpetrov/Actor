"""Smoke test the public file:// reader. Optional Playwright, no live services."""
from __future__ import annotations

import argparse
from pathlib import Path

INDEX = Path(__file__).resolve().parents[1] / "docs" / "research" / "explorer" / "index.html"

# Compare the reader with the published projection. Paired estimates themselves
# are independently checked against the archive by vigil_results.py --check.
PROBE = """
([name, offset]) => {
    let combinations = 0, rows = 0;
    const select = (id, value) => {
        const node = document.getElementById(id);
        node.value = value;
        node.dispatchEvent(new Event("change"));
        if (node.value !== value) throw new Error("Missing " + value);
    };
    const checkLayout = () => {
        if (document.documentElement.scrollWidth > innerWidth)
            throw new Error("Document overflow " + location.hash);
        for (const node of document.querySelectorAll("#forest .row > span:not(.mark), .pair, #ticks, #roles td, #roles th")) {
            if (node.scrollWidth > node.clientWidth + 1)
                throw new Error("Column overflow " + location.hash + " " + node.textContent);
        }
    };
    for (const [study, data] of Object.entries(window.VIGIL_STUDIES)) {
        if (study !== name) continue;
        select("study", study);
        if (!document.querySelector("#source").href.endsWith("/" + data.archive + "/report.json") ||
            !document.querySelector("#protocol").href.endsWith("/" + study + ".json"))
            throw new Error("Bad links " + study);
        for (const metric of Object.keys(data.metrics).slice(offset, offset + 5)) {
            select("metric", metric);
            const source = data.cutoff?.metrics.includes(metric) ? data.cutoff : data;
            if (!document.querySelector("#source").href.endsWith("/" + source.archive + "/report.json") ||
                document.querySelector("#config").textContent !== source.config)
                throw new Error("Mismatched report for " + metric);
            checkLayout();
            const buttons = document.querySelectorAll("#forest button");
            if (buttons.length !== data.arms.length - 1) throw new Error("Bad arm count");
            ++combinations;
            for (const row of buttons) {
                row.click();
                const suffix = "#" + [study, metric, row.value].join("/");
                const tables = document.querySelectorAll("#roles table");
                if (tables.length !== Object.keys(data.roles.groups).length ||
                    !document.querySelector("#roleSource").href.endsWith("/" + data.roles.archive + "/report.json"))
                    throw new Error("Missing role results " + suffix);
                for (const table of tables) {
                    const roles = data.roles.groups[table.dataset.role];
                    const body = table.tBodies[0].rows;
                    [data.reference, row.value].forEach((id, i) => {
                        const d = roles[id];
                        const fmt = (n, digits) => n.toLocaleString("ru-RU", {maximumFractionDigits: digits});
                        const expected = [d.wins + " / " + d.starts, d.alive + " / " + d.seats,
                                          fmt(d.seconds / d.seats, 1) + " с", fmt(d.lines / d.seats, 2)];
                        if (body.length !== expected.length || expected.some((v, j) => body[j].cells[i+1].textContent !== v))
                            throw new Error("Incorrect role totals " + suffix);
                    });
                }
                const a = data.metrics[metric][data.reference].points;
                const b = data.metrics[metric][row.value].points;
                const repeat = data.metrics[metric].repeat;
                const shown = repeat && row.value !== "repeat";
                if (document.querySelectorAll("#seeds .control").length !== (shown ? b.length : 0))
                    throw new Error("Missing or stale control values " + suffix);
                const band = [...document.querySelectorAll("#summary .across span")];
                if (shown) {
                    const above = b.filter((x,i) => x > Math.max(a[i], repeat.points[i])).length;
                    const below = b.filter((x,i) => x < Math.min(a[i], repeat.points[i])).length;
                    const counts = band.map(n => Number(n.textContent.split(" · ")[1]));
                    if (counts.length !== 3 || counts[0] !== above || counts[1] !== below ||
                        counts[2] !== b.length - above - below)
                        throw new Error("Wrong comparison with both controls " + suffix);
                } else if (band.length) {
                    throw new Error("Unrelated control comparison " + suffix);
                }
                document.querySelectorAll("#seeds .pair b").forEach((node,i) => {
                    const left = node.firstChild.textContent, right = node.lastChild.textContent;
                    if ((left === right) !== (a[i] === b[i]))
                        throw new Error("Distinct values shown as equal " + suffix);
                });
                if (row.getAttribute("aria-pressed") !== "true" || location.hash !== suffix ||
                    document.querySelectorAll('#forest [aria-pressed="true"]').length !== 1 ||
                    document.querySelectorAll("#seeds .pair").length !== data.seeds.length ||
                    document.querySelectorAll("#seeds .more").length !== b.filter((v,i) => v > a[i]+1e-7).length ||
                    document.querySelectorAll("#seeds .less").length !== b.filter((v,i) => v < a[i]-1e-7).length)
                    throw new Error("Bad selection " + suffix);
                ++rows;
            }
        }
    }
    return {combinations, rows};
}
"""


def verify(channel, pictures):
    from playwright.sync_api import sync_playwright
    problems = []
    url = INDEX.as_uri()
    if pictures:
        pictures.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as client:
        browser = client.chromium.launch(channel=channel, headless=True)
        context = browser.new_context(offline=True, service_workers="block")
        page = context.new_page()
        page.set_default_timeout(4000)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("console", lambda event: problems.append(event.text) if event.type == "error" else None)
        page.on("request", lambda request: problems.append(request.url) if not request.url.startswith("file:") else None)
        for width, theme in [(1280, "light"), (768, "dark"), (375, "light"), (320, "dark")]:
            page.set_viewport_size({"width": width, "height": 860})
            page.emulate_media(color_scheme=theme)
            page.goto(url + "#invalid/invalid/invalid")
            if problems or not page.locator("#content").is_visible() or page.locator("#notice").is_visible():
                raise RuntimeError(problems or "Reader did not initialise")
            if pictures:
                page.screenshot(path=pictures / f"viewer-{width}.png", full_page=True)
                page.locator('section[aria-labelledby="rolesTitle"]').screenshot(path=pictures / f"roles-{width}.png")
            plan = page.evaluate("""Object.entries(window.VIGIL_STUDIES).map(
                ([name, data]) => [name, Object.keys(data.metrics).length, data.arms.length-1])""")
            for name, n, arms in plan:
                count = 0
                # Use short navigations. Browsers throttle repeated History
                # updates in a single document to avoid runaway scripts.
                for start in range(0, n, 5):
                    page.locator("summary").click()
                    count += page.evaluate(PROBE, [name, start])["rows"]
                    chosen = page.url
                    page.reload()
                    if chosen != page.url or not page.locator("#content").is_visible():
                        raise RuntimeError("Could not restore a bookmarked comparison")
                if count != n * arms:
                    raise RuntimeError("Incomplete exploration")
                print(width, theme, name, count)
        context.close()
        browser.close()
    if problems:
        raise RuntimeError(problems)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="chrome", help="locally installed browser")
    parser.add_argument("--pictures", type=Path)
    args = parser.parse_args()
    verify(args.channel, args.pictures)
