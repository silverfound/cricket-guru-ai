import unittest

from scraper import _extract_labeled_timeline_report


class CricbuzzTimelineParserTests(unittest.TestCase):
    def test_extracts_pitch_report_when_heading_is_in_commentary_text(self):
        entries = [
            {"text": "Toss update: India won the toss and will bat"},
            {"text": "Pitch report (1/2) | The surface has a light covering of grass."},
            {"text": "Pitch report (2/2): It should be good for batting, with some assistance for seamers."},
            {"text": "Shreyas Iyer: We want to put runs on the board."},
        ]
        report = _extract_labeled_timeline_report(entries, "Pitch report")
        self.assertIn("The surface has a light covering of grass.", report)
        self.assertIn("It should be good for batting", report)
        self.assertNotIn("Toss update", report)
        self.assertNotIn("Shreyas Iyer", report)

    def test_extracts_report_when_cricbuzz_supplies_separate_event_label(self):
        entries = [
            {"event": "Pitch report", "text": "The pitch looks dry and may assist spinners."},
            {"event": "Playing XI", "text": "India: Player A, Player B"},
        ]
        self.assertEqual(
            _extract_labeled_timeline_report(entries, "Pitch report"),
            "The pitch looks dry and may assist spinners."
        )

    def test_does_not_infer_pitch_report_from_general_commentary(self):
        entries = [
            {"text": "The captain said the pitch played well in the last match."},
            {"event": "Toss", "text": "The team chose to bat first."},
        ]
        self.assertEqual(_extract_labeled_timeline_report(entries, "Pitch report"), "")

    def test_returns_empty_when_timeline_has_no_pitch_report_yet(self):
        self.assertEqual(
            _extract_labeled_timeline_report(
                [{"text": "The toss will take place shortly."}], "Pitch report"
            ),
            ""
        )


if __name__ == "__main__":
    unittest.main()
