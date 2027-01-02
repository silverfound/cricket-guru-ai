import unittest

from scraper import _extract_full_commentary_page_details


class CricbuzzPitchReportTests(unittest.TestCase):
    def test_extracts_pitch_report_from_full_commentary_section(self):
        html = """
        <html><body>
          <section class="match-info">
            <h3>Pitch Report</h3>
            <p>The surface looks dry and should assist spin bowlers as the match progresses.</p>
          </section>
        </body></html>
        """
        details = _extract_full_commentary_page_details(html, "Team One", "Team Two")
        self.assertTrue(details["pitch_report_available"])
        self.assertIn("surface looks dry", details["pitch_report"])

    def test_does_not_invent_pitch_report_from_venue_text(self):
        html = """
        <html><body>
          <section><h3>Venue Guide</h3>
          <p>The ground has hosted many memorable international matches.</p></section>
        </body></html>
        """
        details = _extract_full_commentary_page_details(html, "Team One", "Team Two")
        self.assertFalse(details["pitch_report_available"])
        self.assertEqual(details["pitch_report"], "")


if __name__ == "__main__":
    unittest.main()
