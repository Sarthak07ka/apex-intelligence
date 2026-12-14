from __future__ import annotations

import json
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS_DIR = ROOT / "screenshots"
SHOTS_DIR.mkdir(parents=True, exist_ok=True)

CHROME_PATH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
FRONTEND_URL = "http://127.0.0.1:5173"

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


def main() -> None:
    console_errors = []
    page_errors = []
    http_failures = []
    overflow_issues = []

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME_PATH, headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.on(
            "response",
            lambda res: http_failures.append(f"{res.status} {res.url}") if res.status >= 400 else None,
        )

        for name, route in ROUTES:
            page.goto(f"{FRONTEND_URL}{route}", wait_until="networkidle", timeout=20000)
            page.wait_for_timeout(900)

            # Interactive checks on key workspaces
            if name == "16_live_pitwall":
                btn = page.locator("button:has-text('Start Stream Emulator')")
                if btn.count() > 0:
                    btn.first.click()
                    page.wait_for_selector("table tbody tr", timeout=12000)
                    page.wait_for_timeout(1200)
            elif name == "14_research_copilot":
                btn = page.locator("button:has-text('Ask Copilot')")
                if btn.count() > 0:
                    btn.first.click()
                    page.wait_for_timeout(800)

            overflow = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 2")
            if overflow:
                overflow_issues.append(f"desktop:{route}")

            page.screenshot(path=str(SHOTS_DIR / f"{name}.png"), full_page=False)

        # Mobile viewport audit
        mob_ctx = browser.new_context(viewport={"width": 390, "height": 844})
        mob_page = mob_ctx.new_page()
        for name, route in [("17_mobile_command", "/"), ("18_mobile_live", "/live")]:
            mob_page.goto(f"{FRONTEND_URL}{route}", wait_until="networkidle", timeout=20000)
            mob_page.wait_for_timeout(800)
            overflow = mob_page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 2")
            if overflow:
                overflow_issues.append(f"mobile:{route}")
            mob_page.screenshot(path=str(SHOTS_DIR / f"{name}.png"), full_page=False)

        browser.close()

    report = {
        "screenshots_captured": len(list(SHOTS_DIR.glob("*.png"))),
        "console_errors": console_errors,
        "page_errors": page_errors,
        "http_500_failures": http_failures,
        "overflow_issues": overflow_issues,
    }
    print(json.dumps(report, indent=2))
    if console_errors or page_errors or http_failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
