"""Reconstruction checks for ambiguity, timestamp tolerance and reported cases."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from events import Series, classify, event_id, flags_at, incident_reports, lap_context, pit_context, sampled, seconds, tyre_context


class EventEvidenceTests(unittest.TestCase):
    def test_offset_and_finite_temporal_support(self):
        row = {"date": "2024-05-26T15:00:00+02:00", "speed": 200, "throttle": 104, "brake": 104}
        tick = seconds("2024-05-26T13:00:00+00:00")
        series = Series([row])
        point = sampled(series, tick, .5, ("speed", "throttle", "brake"))
        self.assertEqual(point["speed"], 200)
        self.assertIsNone(point["throttle"])
        self.assertIsNone(point["brake"])
        self.assertIsNone(sampled(series, tick + .501, .5, ("speed",)))
        self.assertIsNone(seconds("2024-05-26T13:00:00"))

    def test_timed_lap_abstains_across_gaps(self):
        row = {"date_start": "2024-05-26T13:00:00+00:00", "lap_number": 2, "lap_duration": 80}
        series = Series([row], "date_start")
        start = seconds(row["date_start"])
        self.assertEqual(lap_context(series, start + 20), 2)
        self.assertIsNone(lap_context(series, start + 100))

    def test_pit_candidate_is_context_not_proof(self):
        date = "2024-05-26T14:05:05.301000+00:00"
        when = seconds(date)
        pit = {"driver_number": 77, "date": "2024-05-26T14:05:22+00:00", "lane_duration": 24.2}
        candidate = {"overtaking_driver_number": 2, "overtaken_driver_number": 77,
                     "position": 14, "date": date}
        self.assertEqual(classify(candidate, {"phase": "race_running",
                                             "pit_candidates": pit_context([pit], (2, 77), when)}, 9523),
                         ("pit_cycle_candidate", "contextual", None))

    def test_corroboration_does_not_match_earlier_same_pair(self):
        candidate = {"overtaking_driver_number": 77, "overtaken_driver_number": 2,
                     "position": 14, "date": "2024-05-26T13:47:17.280000+00:00"}
        context = {"phase": "race_running", "pit_candidates": []}
        self.assertEqual(classify(candidate, context, 9523)[0], "unresolved")
        candidate.update(position=13, date="2024-05-26T14:52:48.785000+00:00")
        classification, confidence, citation = classify(candidate, context, 9523)
        self.assertEqual((classification, confidence), ("corroborated_on_track_pass", "corroborated"))
        self.assertEqual(citation["reported_location"], "Mirabeau")

    def test_incident_updates_are_not_new_collisions(self):
        reports = [{"message": "TURN 8 INCIDENT INVOLVING CARS 10 (GAS) AND 31 (OCO) NOTED"},
                   {"message": "PENALTY FOR CAR 31 (OCO)"}]
        incidents = incident_reports(9523, reports)
        self.assertEqual(len(incidents), 3)
        ocon = next(x for x in incidents if x["location"]["number"] == 8)
        self.assertEqual(len(ocon["race_control_messages"]), 2)
        self.assertIsNone(ocon["timestamp"])
        self.assertEqual(ocon["id"], event_id("incident", 9523, "portier-contact"))

    def test_overlapping_stints_abstain(self):
        row = {"driver_number": 2, "lap_start": 4, "lap_end": 10, "tyre_age_at_start": 2}
        self.assertEqual(tyre_context([row], 2, 7)["age_laps_estimated"], 5)
        self.assertIsNone(tyre_context([row, row.copy()], 2, 7))

    def test_bahrain_exact_candidate_and_temporary_change(self):
        context = {"phase": "unknown", "pit_candidates": []}
        candidate = {"date": "2023-03-05T16:06:16.026000+00:00",
                     "overtaking_driver_number": 14, "overtaken_driver_number": 44, "position": 5}
        classification, _, reference = classify(candidate, context, 7953)
        self.assertEqual(classification, "corroborated_on_track_pass")
        self.assertEqual(reference["reported_turn"], 10)
        candidate["date"] = "2023-03-05T16:04:07.169000+00:00"
        self.assertEqual(classify(candidate, context, 7953)[0], "temporary_on_track_exchange")
        candidate["date"] = "2023-03-05T16:04:08.169000+00:00"
        self.assertEqual(classify(candidate, context, 7953)[0], "unresolved")

    def test_vsc_ending_is_not_track_clear(self):
        messages = Series([
            {"date": "2023-03-05T16:10:19Z", "message": "VIRTUAL SAFETY CAR DEPLOYED"},
            {"date": "2023-03-05T16:11:55Z", "message": "VIRTUAL SAFETY CAR ENDING"},
            {"date": "2023-03-05T16:12:08Z", "message": "TRACK CLEAR"},
        ])
        self.assertEqual(flags_at(messages, seconds("2023-03-05T16:12:00Z"))[0], "virtual_safety_car")
        self.assertEqual(flags_at(messages, seconds("2023-03-05T16:12:09Z"))[0], "race_running")

    def test_bahrain_reported_incident_deduplicates_noted_and_reviewed(self):
        fragment = "TURN 4 INCIDENT INVOLVING CARS 18 (STR) AND 14 (ALO)"
        control = [{"message": fragment + " NOTED"}, {"message": fragment + " REVIEWED"}]
        incidents = incident_reports(7953, control)
        self.assertEqual(len(incidents), 2)
        contact = next(row for row in incidents if row["classification"] == "collision")
        self.assertEqual(len(contact["race_control_messages"]), 2)
        self.assertIsNone(contact["timestamp"])
        self.assertIsNone(contact["location"]["coordinate"])

    def test_melbourne_neutralized_reset_is_not_a_pass(self):
        context = {"phase": "red_flag", "pit_candidates": []}
        candidate = {"date": "2023-04-02T07:33:09.331000+00:00",
                     "overtaking_driver_number": 14, "overtaken_driver_number": 55, "position": 3}
        classification, confidence, citation = classify(candidate, context, 7787)
        self.assertEqual((classification, confidence), ("corroborated_restart_order_reset", "corroborated"))
        self.assertIn("restored", citation["detail"])
        candidate["date"] = "2023-04-02T07:33:10.331000+00:00"
        self.assertEqual(classify(candidate, context, 7787)[0], "neutralized_position_change")

    def test_melbourne_conflicting_corner_evidence_remains_unassigned(self):
        context = {"phase": "race_running", "pit_candidates": []}
        candidate = {"date": "2023-04-02T06:25:25.596000+00:00",
                     "overtaking_driver_number": 11, "overtaken_driver_number": 27, "position": 7}
        classification, _, citation = classify(candidate, context, 7787)
        self.assertEqual(classification, "corroborated_on_track_pass")
        self.assertEqual(citation["reported_lap"], 44)
        self.assertIsNone(citation["reported_turn"])
        self.assertIsNone(citation["reported_location"])
        self.assertEqual(len(citation["supporting_sources"]), 2)

    def test_melbourne_traffic_control_notices_map_to_single_collision(self):
        control = [
            {"message": "TURN 1 INCIDENT INVOLVING CARS 14 (ALO) AND 55 (SAI) NOTED"},
            {"message": "TURN 1 INCIDENT INVOLVING CARS 14 (ALO) AND 55 (SAI) UNDER INVESTIGATION"},
            {"message": "5 SECOND TIME PENALTY FOR CAR 55 (SAI) - CAUSING A COLLISION"},
        ]
        incidents = incident_reports(7787, control)
        self.assertEqual(len({incident["id"] for incident in incidents}), len(incidents))
        sainz = next(incident for incident in incidents if incident["drivers"] == [55, 14])
        self.assertEqual(sainz["location"]["number"], 1)
        self.assertEqual(sainz["race_control_messages"], control)
        self.assertIsNone(sainz["timestamp"])

    def test_session_wide_drs_resolves_restart_without_clearing_safety_car(self):
        messages = Series([
            {"date": "2023-04-02T05:17:02Z", "message": "RED FLAG"},
            {"date": "2023-04-02T05:33:00Z", "message": "SESSION STARTED"},
            {"date": "2023-04-02T05:35:00Z", "message": "DRS ENABLED IN ZONE 3"},
            {"date": "2023-04-02T05:39:46Z", "message": "DRS ENABLED"},
            {"date": "2023-04-02T05:48:36Z", "message": "VIRTUAL SAFETY CAR DEPLOYED"},
            {"date": "2023-04-02T05:49:36Z", "message": "DRS ENABLED"},
        ])
        for date, phase in (
            ("2023-04-02T05:35:05Z", "restart_procedure"),
            ("2023-04-02T05:39:50Z", "race_running"),
            ("2023-04-02T05:49:40Z", "virtual_safety_car"),
        ):
            self.assertEqual(flags_at(messages, seconds(date))[0], phase)

    def test_baku_pit_cycle_is_not_a_validated_racing_pass(self):
        context = {"phase": "safety_car", "pit_candidates": []}
        candidate = {"date": "2023-04-30T11:21:59.348000+00:00",
                     "overtaking_driver_number": 11, "overtaken_driver_number": 1, "position": 1}
        self.assertEqual(classify(candidate, context, 9070)[0], "corroborated_pit_cycle_exchange")

    def test_baku_repeated_pair_remains_unresolved_without_specific_match(self):
        context = {"phase": "race_running", "pit_candidates": []}
        for date in ("2023-04-30T12:23:54.547000+00:00", "2023-04-30T12:26:29.560000+00:00"):
            candidate = {"date": date, "overtaking_driver_number": 4,
                         "overtaken_driver_number": 27, "position": 10}
            self.assertEqual(classify(candidate, context, 9070)[0], "unresolved")
