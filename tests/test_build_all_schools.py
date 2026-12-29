"""Run with: uv run python -m unittest discover tests"""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build", ROOT / "07_build_all_schools.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)

FULL = "GCSE (9-1) Full Course"
DOUBLE = "GCSE (9-1) Full Course (Double Award)"


def grade_row(grade, count, qualification=FULL, urn="1"):
    return {"school_urn": urn, "qualification_detailed": qualification, "grade": grade, "number_achieving": str(count)}


class GcseShare(unittest.TestCase):
    def test_total_row_is_not_counted_as_entries(self):
        rows = [grade_row("Total exam entries", 10), grade_row("9", 5), grade_row("4", 5)]
        self.assertEqual(build.gcse_share_7_to_9(rows), {1: 50.0})

    def test_combined_science_counts_as_two_gcses(self):
        # 76 is one grade 7 and one grade 6
        self.assertEqual(build.gcse_share_7_to_9([grade_row("76", 10, DOUBLE)]), {1: 50.0})

    def test_failed_and_missing_grades_stay_in_the_denominator(self):
        rows = [grade_row("9", 1), grade_row("U", 2), grade_row("X", 1)]
        self.assertEqual(build.gcse_share_7_to_9(rows), {1: 25.0})

    def test_other_qualifications_are_ignored(self):
        self.assertEqual(build.gcse_share_7_to_9([grade_row("7", 3, "GCE AS level")]), {})


def ofsted_row(**changes):
    row = {name: "NULL" for name in (
        "Inspection start date", *build.REPORT_CARD_AREAS, *build.OEIF_AREAS,
        "Latest OEIF overall effectiveness", "Inspection start date of latest OEIF graded inspection",
        "Does the latest OEIF graded inspection relate to the URN of the current school?",
        "Date of latest ungraded inspection", "Ungraded inspection overall outcome")}
    return {**row, **changes}


class Ofsted(unittest.TestCase):
    def test_report_card_replaces_older_grade(self):
        result = build.parse_ofsted(ofsted_row(**{
            "Inspection start date": "28/04/2026", "Inclusion": "Strong standard", "Achievement": "Expected standard",
            "Post-16 provision (where applicable)": "Not applicable", "Latest OEIF overall effectiveness": "1"}))
        self.assertEqual(result["kind"], "card")
        self.assertEqual(result["areas"], {"Inclusion": "Strong standard", "Achievement": "Expected standard"})
        self.assertNotIn("rating", result)

    def test_overall_grade(self):
        result = build.parse_ofsted(ofsted_row(**{
            "Latest OEIF overall effectiveness": "2",
            "Inspection start date of latest OEIF graded inspection": "08/06/2022"}))
        self.assertEqual((result["kind"], result["rating"], result["date"]), ("overall", "Good", "08/06/2022"))

    def test_no_overall_grade_uses_quality_of_education(self):
        result = build.parse_ofsted(ofsted_row(**{
            "Latest OEIF overall effectiveness": "Not judged", "Latest OEIF quality of education": "1",
            "Inspection start date of latest OEIF graded inspection": "04/02/2025"}))
        self.assertEqual((result["kind"], result["rating"]), ("areas", "Outstanding"))

    def test_only_a_later_ungraded_visit_is_reported(self):
        base = {"Latest OEIF overall effectiveness": "2",
                "Inspection start date of latest OEIF graded inspection": "08/06/2022",
                "Ungraded inspection overall outcome": "Standards maintained"}
        later = build.parse_ofsted(ofsted_row(**base, **{"Date of latest ungraded inspection": "09/10/2024"}))
        earlier = build.parse_ofsted(ofsted_row(**base, **{"Date of latest ungraded inspection": "09/10/2019"}))
        self.assertEqual(later["later_visit"], {"outcome": "Standards maintained", "date": "09/10/2024"})
        self.assertNotIn("later_visit", earlier)

    def test_never_inspected(self):
        self.assertIsNone(build.parse_ofsted(ofsted_row()))


class LastDistance(unittest.TestCase):
    def test_metres_become_miles(self):
        self.assertEqual(build.to_miles("1609.344", "metres"), 1.0)
        self.assertEqual(build.to_miles("0.477", "miles"), 0.477)

    def test_file_has_one_row_per_known_school(self):
        rows = build.read_last_distance_rows()
        self.assertEqual(len({r["urn"] for r in rows}), len(rows))
        for r in rows:
            self.assertIn(r["outcome"], {"distance", "all_offered", "no_cutoff", "other"}, r)
            self.assertEqual(bool(r["distances"]), r["outcome"] == "distance", r)
            self.assertTrue(r["source"].startswith("https://"), r)


if __name__ == "__main__":
    unittest.main()
