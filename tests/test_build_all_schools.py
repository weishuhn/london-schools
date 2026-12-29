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


def grade_row(grade, count, qualification=FULL, urn="1", pupils="z"):
    return {"pupil_count": pupils, "school_urn": urn, "qualification_detailed": qualification, "grade": grade, "number_achieving": str(count)}


def shares(rows):
    return {urn: figures["gcse_pct_7_9"] for urn, figures in build.gcse_results(rows).items()}


class GcseShare(unittest.TestCase):
    def test_total_row_is_not_counted_as_entries(self):
        rows = [grade_row("Total exam entries", 10), grade_row("9", 5), grade_row("4", 5)]
        self.assertEqual(shares(rows), {1: 50.0})

    def test_combined_science_counts_as_two_gcses(self):
        # 76 is one grade 7 and one grade 6
        self.assertEqual(shares([grade_row("76", 10, DOUBLE)]), {1: 50.0})

    def test_failed_and_missing_grades_stay_in_the_denominator(self):
        rows = [grade_row("9", 1), grade_row("U", 2), grade_row("X", 1)]
        self.assertEqual(shares(rows), {1: 25.0})

    def test_other_qualifications_are_ignored(self):
        self.assertEqual(shares([grade_row("7", 3, "GCE AS level")]), {})


def ofsted_row(**changes):
    row = {name: "NULL" for name in (
        "Inspection start date", *build.REPORT_CARD_AREAS, *build.OEIF_AREAS,
        "Latest OEIF overall effectiveness", "Inspection start date of latest OEIF graded inspection",
        "Does the latest OEIF graded inspection relate to the URN of the current school?",
        "Safeguarding standards", "Latest OEIF safeguarding is effective?",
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


    def test_safeguarding_failure_is_kept(self):
        card = {"Inspection start date": "28/04/2026", "Inclusion": "Expected standard"}
        failed = build.parse_ofsted(ofsted_row(**card, **{"Safeguarding standards": "Not met"}))
        passed = build.parse_ofsted(ofsted_row(**card, **{"Safeguarding standards": "Met"}))
        self.assertTrue(failed["safeguarding_failed"])
        self.assertNotIn("safeguarding_failed", passed)


def ks5_row(year, grade, points, cohort="A level"):
    return {"disadvantage_status": "Total", "exam_cohort": cohort, "school_urn": "1", "time_period": year,
            "aps_per_entry": points, "aps_per_entry_grade": grade}


class ALevels(unittest.TestCase):
    def test_uses_a_levels_not_all_academic_courses(self):
        rows = [ks5_row("202425", "C-", "28.0", "Academic"), ks5_row("202425", "C", "30.0")]
        self.assertEqual(build.summarise_ks5(rows)[1]["alevel_grade"], "C")

    def test_hidden_grade_is_not_shown(self):
        self.assertNotIn(1, build.summarise_ks5([ks5_row("202425", "c", "c")]))

    def test_one_year_has_no_trend(self):
        self.assertIsNone(build.summarise_ks5([ks5_row("202425", "B", "40")])[1]["alevel_trend"])

    def test_trend_over_two_years(self):
        rows = [ks5_row("202324", "C", "30"), ks5_row("202425", "B", "40")]
        self.assertEqual(build.summarise_ks5(rows)[1]["alevel_trend"], "up")


class SixthFormExtras(unittest.TestCase):
    def row(self, cohort, points="40", added="z", band="z", year="202425"):
        return {**ks5_row(year, "B", points, cohort), "value_added": added, "progress_banding": band}

    def test_progress_and_academic_average_use_the_latest_year(self):
        rows = [self.row("Academic", "49.46"), self.row("A level", "z", "0.26", "Above average"),
                self.row("Academic", "10", year="202324")]
        results, latest = build.sixth_form_extras(rows)
        self.assertEqual(latest, "202425")
        self.assertEqual(results[1], {"academic_aps": 49.5, "academic_grade": "B", "progress": 0.26, "progress_band": "Above average"})

    def test_academic_average_is_only_a_substitute(self):
        extras = {1: {"academic_aps": 40.0, "academic_grade": "B", "progress": 0.1}}
        with_a_levels, without = {"urn": 1, "alevel_aps": 45.0}, {"urn": 1}
        build.add_sixth_form(with_a_levels, extras, {})
        build.add_sixth_form(without, extras, {})
        self.assertNotIn("academic_grade", with_a_levels)
        self.assertEqual(with_a_levels["progress"], 0.1)
        self.assertEqual(without["academic_grade"], "B")

    def test_ib_average_ignores_totals_fails_and_repeated_rows(self):
        def ib(grade, count, subject="All subjects"):
            return {"qualification_detailed": "International Baccalaureate", "subject": subject,
                    "school_urn": "1", "grade": grade, "entries_count": count}
        rows = [ib("40", "1"), ib("30", "3"), ib("Fail", "2"), ib("Total exam entries", "6"), ib("45", "9", "Baccalaureate")]
        self.assertEqual(build.ib_averages(rows), {1: {"ib_points": 32.5, "ib_diplomas": 4}})


class Coverage(unittest.TestCase):
    def test_which_schools_are_included(self):
        def row(phase, status="Open", group="Academies", kind="Academy converter"):
            return {"PhaseOfEducation (name)": phase, "EstablishmentStatus (name)": status,
                    "EstablishmentTypeGroup (name)": group, "TypeOfEstablishment (name)": kind}
        self.assertTrue(build.is_state_secondary(row("Secondary")))
        self.assertTrue(build.is_state_secondary(row("All-through")))
        self.assertTrue(build.is_state_secondary(row("Secondary", "Open, but proposed to close")))
        self.assertTrue(build.is_state_secondary(row("Not applicable", group="Independent schools", kind="City technology college")))
        self.assertFalse(build.is_state_secondary(row("Primary")))
        self.assertFalse(build.is_state_secondary(row("Secondary", "Closed")))
        self.assertFalse(build.is_state_secondary(row("Not applicable", group="Independent schools", kind="Other independent school")))


class PrivateSchools(unittest.TestCase):
    def row(self, low="11", high="18", pupils="500", kind="Other independent school", status="Open"):
        return {"TypeOfEstablishment (name)": kind, "EstablishmentStatus (name)": status,
                "StatutoryLowAge": low, "StatutoryHighAge": high, "NumberOfPupils": pupils}

    def test_which_schools_are_included(self):
        self.assertTrue(build.is_private_secondary(self.row()))
        self.assertTrue(build.is_private_secondary(self.row(low="13")))
        self.assertTrue(build.is_private_secondary(self.row(pupils="")))
        self.assertFalse(build.is_private_secondary(self.row(low="3", high="13")))  # prep school
        self.assertFalse(build.is_private_secondary(self.row(low="16")))  # sixth form only
        self.assertFalse(build.is_private_secondary(self.row(pupils="20")))
        self.assertFalse(build.is_private_secondary(self.row(status="Closed")))
        self.assertFalse(build.is_private_secondary(self.row(kind="Other independent special school")))
        self.assertFalse(build.is_private_secondary(self.row(kind="City technology college")))

    def test_gcse_figure_needs_most_exams_counted(self):
        def figures(entries):
            return build.gcse_results([grade_row("9", entries, pupils="10")])[1]
        self.assertEqual(build.private_results(figures(60)), {"gcse_pct_7_9": 100.0})
        self.assertEqual(build.private_results(figures(10)), {})

    def test_misleading_measures_are_dropped(self):
        ks4 = {"gcse_pct_7_9": 90.0, "gcses_per_pupil": 8, "att8": 29.9, "engmath_97": 0.0}
        self.assertEqual(build.private_results(ks4), {"gcse_pct_7_9": 90.0})

    def test_failed_standards_are_reported_with_any_later_check(self):
        def row(outcome, check="NULL"):
            return {"Most recent standard inspection: Overall compliance with ISS": outcome,
                    "Most recent progress monitoring: overall outcome": check,
                    "Most recent progress monitoring: start date": "01/02/2026"}
        self.assertEqual(build.standards_failure(row("All standards Met")), {})
        self.assertEqual(build.standards_failure(row("Did not meet all standards")), {"standards_not_met": True})
        self.assertEqual(build.standards_failure(row("Did not meet all standards", "Met all standards that were checked")),
                         {"standards_not_met": True, "standards_recheck": {"outcome": "Met all standards that were checked", "date": "01/02/2026"}})

    def test_website_gets_a_scheme(self):
        self.assertEqual(build.website_url("www.a.org"), "http://www.a.org")
        self.assertEqual(build.website_url("https://a.org"), "https://a.org")
        self.assertIsNone(build.website_url(" "))


class Ranking(unittest.TestCase):
    def test_equal_figures_share_a_rank(self):
        schools = [{"gcse_pct_7_9": v} for v in (50.0, 40.0, 40.0, 30.0)] + [{}]
        build.add_ranks(schools)
        self.assertEqual([s.get("rank") for s in schools], [1, 2, 2, 4, None])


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
