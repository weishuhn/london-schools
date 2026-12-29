#!/usr/bin/env python3
"""Build datasets of the state and private secondary schools in England.

Combines:
- GIAS (Get Information About Schools) - school metadata, coordinates
- Ofsted - report cards and older graded inspections
- DfE Key Stage 4 - GCSE results, Attainment 8, Progress 8
- DfE 16-18 - A-level and IB results, and progress
- DfE admissions - applications and offers
- data/last_distance_offered.csv - last distance offered, copied by hand from council documents

Run 00_fetch_data.py first to download the DfE and Ofsted files to data/raw/.
"""

import csv
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path

DATA_DIR = Path("data")
GIAS_CSV = DATA_DIR / "gias_all.csv"
RAW_DIR = DATA_DIR / "raw"
OFSTED_CSV = RAW_DIR / "ofsted.csv"
OFSTED_PRIVATE_CSV = RAW_DIR / "ofsted_private.csv"
OFSTED_AS_AT = RAW_DIR / "ofsted_as_at.json"
# July 2024 file: the current one leaves out graded inspections from before September 2019
OFSTED_2024_CSV = DATA_DIR / "ofsted_schools.csv"
KS4_CSV = RAW_DIR / "ks4_performance.csv"
KS4_SUBJECT_CSV = RAW_DIR / "ks4_subject_grades.csv"
KS5_CSV = RAW_DIR / "ks5_performance.csv"
KS5_SUBJECT_CSV = RAW_DIR / "ks5_subject_grades.csv"
ADMISSIONS_CSV = RAW_DIR / "admissions.csv"
LAST_DISTANCE_CSV = DATA_DIR / "last_distance_offered.csv"
OUTPUT = DATA_DIR / "all_state_secondaries.json"
PRIVATE_OUTPUT = DATA_DIR / "private_schools.json"
SOURCES_OUTPUT = DATA_DIR / "data_sources.json"

OFSTED_LABELS = {"1": "Outstanding", "2": "Good", "3": "Requires Improvement", "4": "Inadequate"}

# Column in Ofsted's file -> label on the page
REPORT_CARD_AREAS = {
    "Inclusion": "Inclusion",
    "Curriculum and teaching": "Curriculum and teaching",
    "Achievement": "Achievement",
    "Attendance and behaviour": "Attendance and behaviour",
    "Personal development and wellbeing": "Personal development",
    "Post-16 provision (where applicable)": "Sixth form",
    "Leadership and governance": "Leadership",
}
OEIF_AREAS = {
    "Latest OEIF quality of education": "Quality of education",
    "Latest OEIF behaviour and attitudes": "Behaviour",
    "Latest OEIF personal development": "Personal development",
    "Latest OEIF effectiveness of leadership and management": "Leadership",
    "Latest OEIF sixth form provision (where applicable)": "Sixth form",
}
METRES_PER_MILE = 1609.344

# Very small private schools are mostly specialist or alternative provision
MIN_PRIVATE_PUPILS = 50
# DfE leaves out most International GCSEs, so below this many counted GCSEs per pupil
# a private school's figure describes only a few of its exams
MIN_GCSES_PER_PUPIL = 5


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def number(value):
    """Convert a DfE value to a float; suppressed and missing values are letters such as 'z'."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def academic_year(time_period):
    """'202526' -> '2025/26'"""
    return f"{time_period[:4]}/{time_period[4:]}"


def osgb36_to_wgs84(easting, northing):
    """Convert OS National Grid (OSGB36) to WGS84 lat/lon.

    Uses the OS Helmert transformation, accurate to ~5m.
    """
    # Airy 1830 ellipsoid
    a, b = 6377563.396, 6356256.909
    F0 = 0.9996012717
    lat0, lon0 = math.radians(49), math.radians(-2)
    N0, E0 = -100000, 400000
    e2 = 1 - (b * b) / (a * a)
    n = (a - b) / (a + b)

    dN = northing - N0
    phi = lat0 + dN / (a * F0)

    for _ in range(10):
        M = b * F0 * (
            (1 + n + 5 / 4 * n**2 + 5 / 4 * n**3) * (phi - lat0)
            - (3 * n + 3 * n**2 + 21 / 8 * n**3) * math.sin(phi - lat0) * math.cos(phi + lat0)
            + (15 / 8 * n**2 + 15 / 8 * n**3) * math.sin(2 * (phi - lat0)) * math.cos(2 * (phi + lat0))
            - (35 / 24 * n**3) * math.sin(3 * (phi - lat0)) * math.cos(3 * (phi + lat0))
        )
        if abs(northing - N0 - M) < 0.00001:
            break
        phi += (northing - N0 - M) / (a * F0)

    sin_phi = math.sin(phi)
    cos_phi = math.cos(phi)
    tan_phi = math.tan(phi)
    nu = a * F0 / math.sqrt(1 - e2 * sin_phi**2)
    rho = a * F0 * (1 - e2) / (1 - e2 * sin_phi**2) ** 1.5
    eta2 = nu / rho - 1

    dE = easting - E0
    VII = tan_phi / (2 * rho * nu)
    VIII = tan_phi / (24 * rho * nu**3) * (5 + 3 * tan_phi**2 + eta2 - 9 * tan_phi**2 * eta2)
    IX = tan_phi / (720 * rho * nu**5) * (61 + 90 * tan_phi**2 + 45 * tan_phi**4)
    X = 1 / (cos_phi * nu)
    XI = 1 / (6 * cos_phi * nu**3) * (nu / rho + 2 * tan_phi**2)
    XII = 1 / (120 * cos_phi * nu**5) * (5 + 28 * tan_phi**2 + 24 * tan_phi**4)

    lat = phi - VII * dE**2 + VIII * dE**4 - IX * dE**6
    lon = lon0 + X * dE - XI * dE**3 + XII * dE**5

    lat, lon = airy1830_to_wgs84(lat, lon)
    return round(math.degrees(lat), 6), round(math.degrees(lon), 6)


def airy1830_to_wgs84(lat, lon):
    """Shift OSGB36 lat/lon (radians) to WGS84 with OS's 7-parameter Helmert transform."""
    a, b = 6377563.396, 6356256.909
    e2 = 1 - (b * b) / (a * a)
    nu = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
    x = nu * math.cos(lat) * math.cos(lon)
    y = nu * math.cos(lat) * math.sin(lon)
    z = (1 - e2) * nu * math.sin(lat)

    scale = 1 - 20.4894e-6
    rx, ry, rz = (math.radians(sec / 3600) for sec in (0.1502, 0.2470, 0.8421))
    x2 = 446.448 + scale * x - rz * y + ry * z
    y2 = -125.157 + rz * x + scale * y - rx * z
    z2 = 542.060 - ry * x + rx * y + scale * z

    a, b = 6378137.0, 6356752.3142
    e2 = 1 - (b * b) / (a * a)
    p = math.hypot(x2, y2)
    lat = math.atan2(z2, p * (1 - e2))
    for _ in range(10):
        nu = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
        lat = math.atan2(z2 + e2 * nu * math.sin(lat), p)
    return lat, math.atan2(y2, x2)


STATE_GROUPS = {"Academies", "Local authority maintained schools", "Free Schools"}


def is_state_secondary(row):
    """True for open state schools with secondary pupils, including all-through schools."""
    if not row["EstablishmentStatus (name)"].startswith("Open"):  # also "Open, but proposed to close"
        return False
    if row["TypeOfEstablishment (name)"] == "City technology college":  # state-funded, listed as independent
        return True
    phase = row["PhaseOfEducation (name)"]
    return ("Secondary" in phase or phase == "All-through") and row["EstablishmentTypeGroup (name)"] in STATE_GROUPS


def is_private_secondary(row):
    """True for open mainstream private schools that teach from age 13 or younger to 16 or older."""
    if row["TypeOfEstablishment (name)"] != "Other independent school":
        return False
    if not row["EstablishmentStatus (name)"].startswith("Open"):
        return False
    low, high = number(row["StatutoryLowAge"]), number(row["StatutoryHighAge"])
    if low is None or high is None or low > 13 or high < 16:
        return False
    pupils = number(row["NumberOfPupils"])
    return pupils is None or pupils >= MIN_PRIVATE_PUPILS


def website_url(text):
    text = text.strip()
    if not text:
        return None
    return text if text.lower().startswith(("http://", "https://")) else f"http://{text}"


def private_details(row):
    """Extra fields shown for private schools."""
    return {
        "private": True,
        "ages": [int(row["StatutoryLowAge"]), int(row["StatutoryHighAge"])],
        "boarding": row["Boarders (name)"] == "Boarding school",
        "inspectorate": row["InspectorateName (name)"].strip() or None,
        "website": website_url(row["SchoolWebsite"]),
    }


def private_results(ks4):
    """Keep only the GCSE figure that is fair to a private school.

    Attainment 8 and English and maths count a missing International GCSE as zero.
    """
    if ks4.get("gcse_pct_7_9") is None or ks4.get("gcses_per_pupil", 0) < MIN_GCSES_PER_PUPIL:
        return {}
    return {"gcse_pct_7_9": ks4["gcse_pct_7_9"]}


def load_gias(is_included):
    """Load the schools that is_included accepts from the GIAS CSV."""
    schools = {}

    with open(GIAS_CSV, encoding="latin-1") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if not is_included(row):
                continue

            urn = row.get("URN", "").strip()
            easting = row.get("Easting", "").strip()
            northing = row.get("Northing", "").strip()

            if not urn or not easting or not northing:
                continue

            try:
                lat, lon = osgb36_to_wgs84(float(easting), float(northing))
            except (ValueError, ZeroDivisionError):
                continue

            # Filter to England (rough bounds)
            if not (49.9 < lat < 55.9 and -6.5 < lon < 2.0):
                continue

            schools[int(urn)] = {
                "urn": int(urn),
                "name": row.get("EstablishmentName", "").strip(),
                "location": row.get("LA (name)", "").strip(),
                "type": row.get("TypeOfEstablishment (name)", "").strip(),
                "group": row["EstablishmentTypeGroup (name)"],
                "gender": row.get("Gender (name)", "").strip(),
                "religion": row.get("ReligiousCharacter (name)", "").strip() or None,
                "sixth_form": row.get("OfficialSixthForm (name)", "").strip(),
                "admissions": row.get("AdmissionsPolicy (name)", "").strip(),
                "pupils": int(row.get("NumberOfPupils", "0").strip() or 0),
                "fsm_pct": float(row.get("PercentageFSM", "0").strip() or 0),
                "postcode": row.get("Postcode", "").strip(),
                "lat": lat,
                "lon": lon,
            }
            if is_private_secondary(row):
                schools[int(urn)].update(private_details(row))
    return schools


def parse_ofsted(row):
    """Return the latest graded inspection as one of three kinds, or None.

    card:    report card, since November 2025. Grades by area and no overall grade.
    overall: older inspection with an overall grade.
    areas:   September 2024 to November 2025. Grades by area; quality of education leads.
    """
    if row["Inclusion"] != "NULL":
        areas = {label: row[column] for column, label in REPORT_CARD_AREAS.items()
                 if row[column] not in ("NULL", "", "Not applicable")}
        result = {"kind": "card", "date": row["Inspection start date"], "areas": areas}
        if row["Safeguarding standards"] == "Not met":
            result["safeguarding_failed"] = True
        return result

    overall = row["Latest OEIF overall effectiveness"]
    result = None
    if overall in OFSTED_LABELS:
        result = {"kind": "overall", "rating": OFSTED_LABELS[overall]}
    elif overall == "Not judged":
        areas = {label: OFSTED_LABELS[row[column]] for column, label in OEIF_AREAS.items()
                 if row[column] in OFSTED_LABELS}
        result = {"kind": "areas", "rating": areas.get("Quality of education"), "areas": areas}
    if result is None:
        return None

    result["date"] = (row.get("Inspection start date of latest OEIF graded inspection")
                      or row.get("Inspection start date of latest OEIF standard inspection"))
    if row.get("Does the latest OEIF graded inspection relate to the URN of the current school?") == "No":
        result["predecessor"] = True
    if row["Latest OEIF safeguarding is effective?"] == "No":
        result["safeguarding_failed"] = True
    add_later_visit(result, row)
    return result


def add_later_visit(result, row):
    """Add an ungraded inspection if it came after the graded one."""
    # The private school file has no ungraded inspections
    outcome = row.get("Ungraded inspection overall outcome", "NULL")
    date = row.get("Date of latest ungraded inspection", "NULL")
    if outcome in ("NULL", "") or date in ("NULL", ""):
        return
    if parse_date(date) > parse_date(result["date"]):
        result["later_visit"] = {"outcome": outcome.removesuffix(" - S5 Next"), "date": date}


def parse_date(text):
    return datetime.strptime(text, "%d/%m/%Y")


def standards_failure(row):
    """Say whether a private school failed the official standards, and how a later check went."""
    if row["Most recent standard inspection: Overall compliance with ISS"] != "Did not meet all standards":
        return {}
    result = {"standards_not_met": True}
    if row["Most recent progress monitoring: overall outcome"] not in ("NULL", ""):
        result["standards_recheck"] = {"outcome": row["Most recent progress monitoring: overall outcome"],
                                       "date": row["Most recent progress monitoring: start date"]}
    return result


def load_ofsted_private():
    """Load Ofsted's grades for the private schools it inspects."""
    results = {}
    for row in read_csv(OFSTED_PRIVATE_CSV):
        result = parse_ofsted(row)
        if result:
            result.update(standards_failure(row))
            results[int(row["URN"])] = result
    return results


def load_ofsted():
    """Load the latest inspection outcome for each school."""
    results = {}
    current = {int(row["URN"]): row for row in read_csv(OFSTED_CSV)}
    for urn, row in current.items():
        result = parse_ofsted(row)
        if result:
            results[urn] = result

    with open(OFSTED_2024_CSV, encoding="latin-1") as f:
        for row in csv.DictReader(f):
            urn, rating = int(row["URN"]), OFSTED_LABELS.get(row["Overall effectiveness"])
            if not rating or urn in results:
                continue
            results[urn] = {"kind": "overall", "rating": rating, "date": row["Inspection start date"]}
            if urn in current:
                add_later_visit(results[urn], current[urn])
    return results


def gcse_results(rows):
    """Percentage of GCSE grades at 7, 8 or 9, and GCSEs counted per pupil, for each school.

    Combined science is worth two GCSEs, so '76' is one grade 7 and one grade 6. The
    'Total exam entries' rows repeat the grade rows and must not be added to them. Where
    DfE hides the grades of a very small subject group, that group is left out.
    """
    total, high, pupils = defaultdict(int), defaultdict(int), {}
    for row in rows:
        qualification, grade = row["qualification_detailed"], row["grade"]
        if not qualification.startswith("GCSE (9-1) Full Course") or grade.startswith("Total"):
            continue
        urn, count = int(row["school_urn"]), int(row["number_achieving"])
        pupils[urn] = number(row["pupil_count"])
        if "Double Award" in qualification:
            total[urn] += 2 * count
            high[urn] += count * sum(digit in "789" for digit in grade)
        else:
            total[urn] += count
            high[urn] += count * (grade in ("7", "8", "9"))
    results = {}
    for urn in total:
        if total[urn]:
            results[urn] = {"gcse_pct_7_9": round(100 * high[urn] / total[urn], 1)}
            if pupils[urn]:
                results[urn]["gcses_per_pupil"] = total[urn] / pupils[urn]
    return results


def load_ks4():
    """Load the latest GCSE results, plus Progress 8 from the last year it was published."""
    years, versions, progress_years = set(), {}, set()
    rows = []
    for row in read_csv(KS4_CSV):
        if row["breakdown"] != "Total" or not row["school_urn"].isdigit():
            continue
        rows.append(row)
        years.add(row["time_period"])
        versions[row["time_period"]] = row["version"]
        if number(row["progress8_average"]) is not None:
            progress_years.add(row["time_period"])
    latest, progress_year = max(years), max(progress_years)

    results = defaultdict(dict)
    for row in rows:
        school = results[int(row["school_urn"])]
        if row["time_period"] == latest:
            school["att8"] = number(row["attainment8_average"])
            school["engmath_97"] = number(row["engmath_97_percent"])
        if row["time_period"] == progress_year and number(row["progress8_average"]) is not None:
            school["p8"] = number(row["progress8_average"])
            school["p8_low"] = number(row["progress8_lower_95_ci"])
            school["p8_high"] = number(row["progress8_upper_95_ci"])

    subject_rows = (row for row in read_csv(KS4_SUBJECT_CSV) if row["time_period"] == latest)
    for urn, figures in gcse_results(subject_rows).items():
        results[urn].update(figures)

    sources = {
        "gcse_year": academic_year(latest),
        "gcse_provisional": versions[latest] == "Provisional",
        "progress8_year": academic_year(progress_year),
    }
    return results, sources


def load_admissions():
    """Load applications and offers for Year 7 entry in the latest year."""
    rows = [row for row in read_csv(ADMISSIONS_CSV)
            if row["school_phase"] == "Secondary" and row["entry_year"] == "7" and row["school_urn"].isdigit()]
    latest = max(row["time_period"] for row in rows)
    results = {}
    for row in rows:
        if row["time_period"] != latest:
            continue
        results[int(row["school_urn"])] = {
            "places": int(row["total_number_places_offered"]),
            "first": int(row["times_put_as_1st_preference"]),
            "first_offers": int(row["number_1st_preference_offers"]),
        }
    return results, latest[:4]


def to_miles(value, unit):
    return round(float(value) / METRES_PER_MILE, 3) if unit == "metres" else float(value)


def read_last_distance_rows():
    return list(read_csv(LAST_DISTANCE_CSV))


def load_last_distance():
    """Load the last distance offered, where a council publishes it."""
    results = {}
    for row in read_last_distance_rows():
        entry = {"year": row["entry_year"], "outcome": row["outcome"], "source": row["source"]}
        if row["distances"]:
            entry["miles"] = [to_miles(d, row["unit"]) for d in row["distances"].split(";")]
        if row["note"]:
            entry["note"] = row["note"]
        results[int(row["urn"])] = entry
    return results


def summarise_ks5(rows):
    """Average A-level grade in the latest year for each school, and its trend."""
    grades, points = {}, defaultdict(dict)
    latest = ""
    for row in rows:
        # "Academic" also includes other courses, so use A levels alone
        if row["disadvantage_status"] != "Total" or row["exam_cohort"] != "A level" or not row["school_urn"].isdigit():
            continue
        urn, year, average = int(row["school_urn"]), row["time_period"], number(row["aps_per_entry"])
        latest = max(latest, year)
        if average is None:  # hidden or not applicable
            continue
        points[urn][year] = round(average, 1)
        grades[urn, year] = row["aps_per_entry_grade"]

    summary = {}
    for urn, history in points.items():
        if latest not in history:
            continue
        trend = None
        if len(history) >= 2:
            change = history[latest] - history[min(history)]
            trend = "up" if change > 2 else "down" if change < -2 else "stable"
        summary[urn] = {
            "alevel_grade": grades[urn, latest],
            "alevel_aps": history[latest],
            "alevel_trend": trend,
            "alevel_history": dict(sorted(history.items())),
        }
    return summary


def sixth_form_extras(rows):
    """A-level progress, and the average for all academic courses, in the latest year.

    Academic courses include the IB, so this gives a figure for schools without A levels.
    """
    rows = [row for row in rows if row["disadvantage_status"] == "Total" and row["school_urn"].isdigit()]
    latest = max(row["time_period"] for row in rows)
    results = defaultdict(dict)
    for row in rows:
        if row["time_period"] != latest:
            continue
        school = results[int(row["school_urn"])]
        if row["exam_cohort"] == "Academic" and number(row["aps_per_entry"]) is not None:
            school["academic_aps"] = round(number(row["aps_per_entry"]), 1)
            school["academic_grade"] = row["aps_per_entry_grade"]
        if row["exam_cohort"] == "A level" and number(row["value_added"]) is not None:
            school["progress"] = number(row["value_added"])
            school["progress_band"] = row["progress_banding"]
    return dict(results), latest


def ib_averages(rows):
    """Average points (24 to 45) of the full IB Diplomas awarded at each school."""
    points, awarded = defaultdict(int), defaultdict(int)
    for row in rows:
        if row["qualification_detailed"] != "International Baccalaureate" or row["subject"] != "All subjects":
            continue
        if row["grade"].isdigit() and row["entries_count"].isdigit():
            urn, count = int(row["school_urn"]), int(row["entries_count"])
            points[urn] += int(row["grade"]) * count
            awarded[urn] += count
    return {urn: {"ib_points": round(points[urn] / awarded[urn], 1), "ib_diplomas": awarded[urn]}
            for urn in awarded if awarded[urn]}


def add_sixth_form(school, extras, ib):
    urn = school["urn"]
    figures = dict(extras.get(urn, {}))
    if school.get("alevel_aps") is not None:  # the wider score is only a substitute
        figures.pop("academic_aps", None)
        figures.pop("academic_grade", None)
    school.update(figures)
    school.update(ib.get(urn, {}))


def add_ranks(schools):
    """Rank schools, sorted by GCSE share, so that equal figures share a rank."""
    previous = None
    for position, school in enumerate((s for s in schools if s.get("gcse_pct_7_9") is not None), start=1):
        if previous and previous["gcse_pct_7_9"] == school["gcse_pct_7_9"]:
            school["rank"] = previous["rank"]
        else:
            school["rank"] = position
        previous = school


def main():
    if not KS4_CSV.exists():
        raise SystemExit("data/raw/ is empty. Run: uv run python 00_fetch_data.py")

    schools = load_gias(is_state_secondary)
    private = load_gias(is_private_secondary)
    print(f"{len(schools)} open state secondary schools and {len(private)} private schools")

    ofsted = load_ofsted()
    ks4, sources = load_ks4()
    ks5 = summarise_ks5(read_csv(KS5_CSV))
    extras, sixth_form_year = sixth_form_extras(read_csv(KS5_CSV))
    ib = ib_averages(read_csv(KS5_SUBJECT_CSV))
    ofsted_private = load_ofsted_private()
    sources["sixth_form_year"] = academic_year(sixth_form_year)
    admissions, admissions_year = load_admissions()
    last_distance = load_last_distance()
    sources["admissions_year"] = admissions_year
    sources["ofsted_as_at"] = json.loads(OFSTED_AS_AT.read_text())["as_at"]

    for urn, school in schools.items():
        school.update({k: v for k, v in ks4.get(urn, {}).items() if k != "gcses_per_pupil"})
        school.update(ks5.get(urn, {}))
        add_sixth_form(school, extras, ib)
        for key, data in (("ofsted", ofsted), ("admissions_data", admissions), ("last_distance", last_distance)):
            if urn in data:
                school[key] = data[urn]

    for key in ("ofsted", "gcse_pct_7_9", "att8", "p8", "alevel_grade", "admissions_data", "last_distance"):
        print(f"  {key}: {sum(s.get(key) is not None for s in schools.values())} schools")

    for urn, school in private.items():
        school.update(private_results(ks4.get(urn, {})))
        school.update(ks5.get(urn, {}))
        add_sixth_form(school, extras, ib)
        if urn in ofsted_private:
            school["ofsted"] = ofsted_private[urn]
    for key in ("gcse_pct_7_9", "alevel_grade", "academic_grade", "progress", "ib_points", "ofsted", "website"):
        print(f"  private {key}: {sum(s.get(key) is not None for s in private.values())} schools")

    result = sorted(schools.values(), key=lambda s: -(s.get("gcse_pct_7_9") or 0))
    add_ranks(result)

    OUTPUT.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    private_result = sorted(private.values(), key=lambda s: (-(s.get("alevel_aps") or s.get("academic_aps") or 0), s["name"]))
    PRIVATE_OUTPUT.write_text(json.dumps(private_result, ensure_ascii=False), encoding="utf-8")
    SOURCES_OUTPUT.write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(result)} schools to {OUTPUT} ({OUTPUT.stat().st_size:,} bytes): {sources}")


if __name__ == "__main__":
    main()
