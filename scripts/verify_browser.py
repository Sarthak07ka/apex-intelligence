from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import Browser, expect, sync_playwright

ROUTES = [
    ("01_command_centre", "/"),
    ("02_historical_atlas", "/atlas"),
    ("03_circuit_corner_lab", "/circuits"),
    ("04_race_replay", "/replay"),
    ("05_telemetry_compare", "/telemetry"),
    ("06_overtake_autopsy", "/autopsy"),
    ("07_encounters", "/encounters"),
    ("08_incidents", "/incidents"),
    ("09_drivers_constructors", "/drivers"),
    ("10_tyres", "/tyres"),
    ("11_strategy_pitwall", "/strategy"),
    ("12_predictive_backtest", "/predictive"),
    ("13_tournament", "/tournament"),
    ("14_research_copilot", "/research"),
    ("15_observatory", "/observatory"),
    ("16_live_pitwall", "/live"),
]


def audit_routes(
    browser: Browser, url: str, width: int, screenshots: Path | None
) -> list[str]:
    failures: list[str] = []
    context = browser.new_context(viewport={"width": width, "height": 900})
    page = context.new_page()
    page.on("pageerror", lambda exc: failures.append(f"{page.url}: {exc}"))
    page.on("console", lambda msg: failures.append(f"{page.url}: {msg.text}") if msg.type == "error" else None)
    page.on("response", lambda res: failures.append(f"{res.status} {res.url}") if res.status >= 400 else None)

    try:
        for name, route in ROUTES:
            page.goto(f"{url}{route}", wait_until="domcontentloaded", timeout=20_000)
            page.wait_for_load_state("networkidle", timeout=5_000) if route != "/live" else page.wait_for_timeout(800)
            if not page.locator("#root").inner_text().strip():
                failures.append(f"{route}: empty app")
            if page.evaluate("document.documentElement.scrollWidth > innerWidth + 2"):
                failures.append(f"{route}: horizontal overflow at {width}px")
            if screenshots:
                page.screenshot(path=screenshots / f"{width}_{name}.png")
    finally:
        context.close()
    return failures


def exercise_emulator(browser: Browser, url: str, race: str) -> None:
    page = browser.new_page(viewport={"width": 390, "height": 844})
    try:
        page.goto(f"{url}/live")
        page.get_by_role("combobox", name="Emulator race").select_option(race, timeout=10_000)
        page.get_by_role("button", name="Start Emulator").click()
        expect(page.locator("table tbody tr").first).to_be_visible(timeout=12_000)
        with page.expect_response(lambda response: response.url.endswith("/live/emulator/control")) as control:
            page.get_by_role("button", name="Pause", exact=False).click()
        if not control.value.ok:
            raise RuntimeError(f"Pausing emulator returned HTTP {control.value.status}")
    finally:
        page.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke-test all APEX application routes.")
    parser.add_argument("--url", default="http://127.0.0.1:5173")
    parser.add_argument("--channel", help="Use an installed browser channel, e.g. chrome.")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--emulator-race", help="Exercise start and pause for an imported season:round.")
    args = parser.parse_args()
    url = args.url.rstrip("/")
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        failures = []
        for width in (1440, 390):
            failures.extend(audit_routes(browser, url, width, args.screenshots))
        if args.emulator_race:
            exercise_emulator(browser, url, args.emulator_race)
        browser.close()

    print(json.dumps({"routes_checked": len(ROUTES) * 2, "failures": failures}, indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
