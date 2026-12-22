import argparse
import asyncio
import json
from playwright.async_api import async_playwright, expect

MOCK_RACES = [
    {
        "season": 2024,
        "round_number": 1,
        "race_name": "Bahrain Grand Prix",
        "circuit_id": "bahrain",
        "circuit_name": "Bahrain International Circuit",
        "country": "Bahrain",
        "race_date": "2024-03-02",
        "winner": "VER",
        "lap_rows": 1100,
        "has_telemetry": True,
        "readiness_tier": "FULLY_SUPPORTED",
        "encounters": 12,
        "genuine_overtakes": 5,
        "incidents": 1,
    },
    {
        "season": 2024,
        "round_number": 2,
        "race_name": "Saudi Arabian Grand Prix",
        "circuit_id": "jeddah",
        "circuit_name": "Jeddah Corniche Circuit",
        "country": "Saudi Arabia",
        "race_date": "2024-03-09",
        "winner": "VER",
        "lap_rows": 950,
        "has_telemetry": True,
        "readiness_tier": "FULLY_SUPPORTED",
        "encounters": 8,
        "genuine_overtakes": 4,
        "incidents": 2,
    },
]

MOCK_OVERVIEW = {
    "historical_scope": {"min_season": 2022, "max_season": 2026, "completed_races": 2, "total_races": 2},
    "analytical_counts": {
        "telemetry_races": 2,
        "lap_supported_races": 2,
        "laps_stored": 2050,
        "competitive_encounters": 20,
        "genuine_overtakes": 9,
        "total_position_exchanges": 14,
        "incidents_classified": 3,
        "circuits_registered": 2,
    },
    "operational_models": [],
    "featured_research": [],
    "recent_processed_races": MOCK_RACES,
    "total_models": 0,
}


async def json_fulfill(route, payload, status=200):
    await route.fulfill(
        status=status,
        content_type="application/json",
        body=json.dumps(payload),
    )


async def run_test(browser, name, fn, url):
    ctx = await browser.new_context(viewport={"width": 1280, "height": 850})
    page = await ctx.new_page()
    page.set_default_timeout(5000)
    try:
        async def catch_all_api(route):
            await route.fulfill(status=200, content_type="application/json", body="{}")

        await page.route("**/api/v1/**", catch_all_api)
        result = await fn(page, url)
        print(f"PASS  {name}: {result}")
        return True
    except Exception as e:
        print(f"FAIL  {name}: {e}")
        return False
    finally:
        await ctx.close()


async def test_context_retry_recovery(page, url):
    state = {"fail": True}

    async def handle_races(route):
        if state["fail"]:
            await json_fulfill(route, {"detail": "Service unavailable"}, status=503)
        else:
            await json_fulfill(route, {"races": MOCK_RACES})

    async def handle_overview(route):
        if state["fail"]:
            await json_fulfill(route, {"detail": "Service unavailable"}, status=503)
        else:
            await json_fulfill(route, MOCK_OVERVIEW)

    await page.route("**/api/v1/races", handle_races)
    await page.route("**/api/v1/overview", handle_overview)

    await page.goto(f"{url}/")
    await expect(page.get_by_role("button", name="Retry").first).to_be_visible()
    gp_select = page.get_by_role("combobox", name="Select Grand Prix")
    await expect(gp_select).to_be_disabled()

    state["fail"] = False
    await page.get_by_role("button", name="Retry").first.click()

    await expect(page.get_by_text("Historical, Predictive & Live Formula 1")).to_be_visible()
    await expect(gp_select).to_be_enabled()
    return "calendar recovered and enabled"


async def test_strategy_stale_on_race_switch_fail(page, url):
    await page.route("**/api/v1/races", lambda r: json_fulfill(r, {"races": MOCK_RACES}))

    async def handle_race_detail(route):
        if "/races/2024/1" in route.request.url:
            await json_fulfill(route, {"race_results": [{"driver_code": "VER"}, {"driver_code": "NOR"}]})
        elif "/races/2024/2" in route.request.url:
            await json_fulfill(route, {"detail": "Race 2 load error"}, status=500)
        else:
            await json_fulfill(route, {"race_results": []})

    await page.route("**/api/v1/races/2024/*", handle_race_detail)
    await page.route(
        "**/api/v1/strategy/simulate",
        lambda r: json_fulfill(
            r,
            {
                "supported": True,
                "expected_position": 1.2,
                "position_p10": 1,
                "position_p90": 2,
                "expected_total_time_s": 5400.1,
                "time_p10_s": 5390,
                "time_p90_s": 5410,
                "expected_delta_vs_actual_s": -1.5,
                "prob_gain_positions": 0.6,
                "prob_lose_positions": 0.1,
                "position_distribution": {"1": 0.8, "2": 0.2},
                "disclaimer": "Bahrain sim",
            },
        ),
    )
    await page.route("**/api/v1/pitwall/briefing*", lambda r: json_fulfill(r, {"supported": False, "reason": "N/A"}))
    await page.route("**/api/v1/strategy/pareto*", lambda r: json_fulfill(r, {"supported": False}))

    await page.goto(f"{url}/strategy")
    await expect(page.get_by_text("5400.1s")).to_be_visible()

    await page.get_by_role("combobox", name="Select Grand Prix").select_option("2")
    await expect(page.get_by_text("Race 2 load error")).to_be_visible()
    if await page.get_by_text("5400.1s").is_visible():
        raise AssertionError("Stale Round 1 simulation result (5400.1s) still shown under Round 2 after /races/2024/2 failed")
    return "stale Round 1 simulation cleared on Round 2 failure"


async def test_strategy_stale_on_sim_fail(page, url):
    await page.route("**/api/v1/races", lambda r: json_fulfill(r, {"races": MOCK_RACES}))
    await page.route(
        "**/api/v1/races/2024/1",
        lambda r: json_fulfill(r, {"race_results": [{"driver_code": "VER"}, {"driver_code": "NOR"}]}),
    )

    async def handle_sim(route):
        body = json.loads(route.request.post_data or "{}")
        if body.get("driver_code") == "NOR":
            await json_fulfill(route, {"detail": "NOR sim boom"}, status=500)
        else:
            await json_fulfill(
                route,
                {
                    "supported": True,
                    "expected_position": 1.2,
                    "position_p10": 1,
                    "position_p90": 2,
                    "expected_total_time_s": 5400.1,
                    "time_p10_s": 5390,
                    "time_p90_s": 5410,
                    "expected_delta_vs_actual_s": -1.5,
                    "prob_gain_positions": 0.6,
                    "prob_lose_positions": 0.1,
                    "position_distribution": {"1": 0.8, "2": 0.2},
                    "disclaimer": "VER sim",
                },
            )

    await page.route("**/api/v1/strategy/simulate", handle_sim)
    await page.route("**/api/v1/pitwall/briefing*", lambda r: json_fulfill(r, {"supported": False, "reason": "N/A"}))
    await page.route("**/api/v1/strategy/pareto*", lambda r: json_fulfill(r, {"supported": False}))

    await page.goto(f"{url}/strategy")
    await expect(page.get_by_text("5400.1s")).to_be_visible()

    await page.locator("select").nth(2).select_option("NOR")
    await expect(page.get_by_text("NOR sim boom")).to_be_visible()
    if await page.get_by_text("5400.1s").is_visible():
        raise AssertionError("Stale VER simulation result (5400.1s) still shown after NOR simulation failed")
    return "stale VER simulation cleared on NOR failure"


async def test_research_copilot_late_overwrite(page, url):
    await page.route("**/api/v1/races", lambda r: json_fulfill(r, {"races": MOCK_RACES}))
    await page.route("**/api/v1/research/findings", lambda r: json_fulfill(r, {"findings": []}))

    async def handle_copilot(route):
        body = json.loads(route.request.post_data or "{}")
        q = body.get("question", "")
        if "OLD" in q:
            await asyncio.sleep(0.6)
            await json_fulfill(route, {"answer": "ANSWER_OLD_A", "citations": [], "recommended_actions": []})
        else:
            await asyncio.sleep(0.05)
            await json_fulfill(route, {"answer": "ANSWER_NEW_B", "citations": [], "recommended_actions": []})

    await page.route("**/api/v1/research/copilot", handle_copilot)

    await page.goto(f"{url}/research")
    inp = page.locator("input").first
    ask_btn = page.get_by_role("button", name="Ask Copilot")

    await inp.fill("OLD question A")
    await ask_btn.click()
    await asyncio.sleep(0.08)
    await inp.fill("NEW question B")
    await inp.press("Enter")

    await expect(page.get_by_text("ANSWER_NEW_B")).to_be_visible(timeout=2000)
    await asyncio.sleep(0.8)
    if await page.get_by_text("ANSWER_OLD_A").is_visible():
        raise AssertionError("Late response ANSWER_OLD_A overwrote newer ANSWER_NEW_B")
    return "ANSWER_NEW_B preserved; late ANSWER_OLD_A ignored"


async def test_autopsy_stale_on_race_fail(page, url):
    await page.route("**/api/v1/races", lambda r: json_fulfill(r, {"races": MOCK_RACES}))

    async def handle_overtakes(route):
        if "round_number=1" in route.request.url:
            await json_fulfill(
                route,
                {
                    "overtakes": [
                        {
                            "overtake_id": "ovt-1",
                            "attacker": "VER",
                            "defender": "LEC",
                            "new_position": 1,
                            "lap_number": 12,
                            "completion_corner": 1,
                            "confidence": 0.95,
                            "is_genuine_on_track": True,
                            "event_class": "GENUINE",
                        }
                    ]
                },
            )
        else:
            await json_fulfill(route, {"detail": "Overtakes API 500"}, status=500)

    await page.route("**/api/v1/overtakes?*", handle_overtakes)
    await page.route(
        "**/api/v1/overtakes/ovt-1/autopsy",
        lambda r: json_fulfill(
            r,
            {
                "overtake": {
                    "overtake_id": "ovt-1",
                    "attacker": "VER",
                    "defender": "LEC",
                    "new_position": 1,
                    "lap_number": 12,
                    "origin_corner": 13,
                    "completion_corner": 1,
                    "confidence": 0.95,
                    "is_genuine_on_track": True,
                    "event_class": "GENUINE",
                    "speed_delta_kmh": 14.2,
                    "tyre_age_delta": -3,
                    "autopsy": {"stages": []},
                },
                "telemetry": [],
            },
        ),
    )

    await page.goto(f"{url}/autopsy")
    await expect(page.get_by_text("VER overtakes LEC for P1")).to_be_visible()

    await page.get_by_role("combobox", name="Select Grand Prix").select_option("2")
    await expect(page.get_by_text("Overtakes API 500")).to_be_visible()
    if await page.get_by_text("VER overtakes LEC for P1").is_visible():
        raise AssertionError("Stale Round 1 overtake autopsy still visible after Round 2 /overtakes failed")
    return "stale autopsy cleared on Round 2 failure"


async def test_live_ws_leak_on_route_change(page, url):
    await page.route("**/api/v1/races", lambda r: json_fulfill(r, {"races": MOCK_RACES}))
    await page.route("**/api/v1/live/detect", lambda r: json_fulfill(r, {}))
    await page.route("**/api/v1/live/state*", lambda r: json_fulfill(r, {"mode": "IDLE"}))

    ws_opened = []
    page.on("websocket", lambda ws: ws_opened.append(ws.url))

    start_received = asyncio.Event()
    release_start = asyncio.Event()
    start_completed = asyncio.Event()

    async def handle_start(route):
        start_received.set()
        await release_start.wait()
        try:
            await json_fulfill(route, {"mode": "EMULATOR", "active": True, "connection_health": "HEALTHY", "timing_tower": []})
        finally:
            start_completed.set()

    await page.route("**/api/v1/live/emulator/start", handle_start)

    await page.goto(f"{url}/live")
    await page.get_by_role("button", name="Start Stream Emulator").click()
    await asyncio.wait_for(start_received.wait(), timeout=5)
    await page.get_by_role("link", name="Historical Atlas").click()
    await expect(page.get_by_text("Historical Intelligence Atlas")).to_be_visible()
    release_start.set()
    await asyncio.wait_for(start_completed.wait(), timeout=5)
    await asyncio.sleep(0.2)
    if ws_opened:
        raise AssertionError(f"Leaked WebSocket opened after leaving /live: {ws_opened}")
    return "no WebSocket leaked after route change"


async def main():
    parser = argparse.ArgumentParser(description="Test browser recovery from mocked API failures.")
    parser.add_argument("--url", default="http://127.0.0.1:5173")
    parser.add_argument("--channel", help="Use an installed browser channel, e.g. chrome.")
    args = parser.parse_args()

    async with async_playwright() as p:
        browser = await p.chromium.launch(channel=args.channel)
        tests = [
            ("context_retry_recovery", test_context_retry_recovery),
            ("strategy_stale_on_race_switch_fail", test_strategy_stale_on_race_switch_fail),
            ("strategy_stale_on_sim_fail", test_strategy_stale_on_sim_fail),
            ("research_copilot_late_overwrite", test_research_copilot_late_overwrite),
            ("autopsy_stale_on_race_fail", test_autopsy_stale_on_race_fail),
            ("live_ws_leak_on_route_change", test_live_ws_leak_on_route_change),
        ]
        results = [await run_test(browser, name, fn, args.url.rstrip("/")) for name, fn in tests]
        await browser.close()
    passed = sum(results)
    print(f"\nSummary: {passed}/{len(results)} passed")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
