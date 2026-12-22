#!/usr/bin/env python3
"""Build a comprehensive dataset of all state secondary schools in England.

Combines:
- GIAS (Get Information About Schools) - school metadata, coordinates
- Ofsted ratings CSV - inspection outcomes
- KS4 XLSX - GCSE results (% grades 7-9)
"""

import csv
import json
import math
from collections import defaultdict
from pathlib import Path

DATA_DIR = Path("data")
GIAS_CSV = DATA_DIR / "gias_all.csv"
OFSTED_CSV = DATA_DIR / "ofsted_schools.csv"
KS4_XLSX = DATA_DIR / "ks4_2024.xlsx"
OUTPUT = DATA_DIR / "all_state_secondaries.json"

OFSTED_LABELS = {"1": "Outstanding", "2": "Good", "3": "Requires Improvement", "4": "Inadequate"}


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


def load_gias():
    """Load open state secondary schools from GIAS CSV."""
    schools = {}
    state_types = {
        "Academies", "Local authority maintained schools", "Free Schools"
    }

    with open(GIAS_CSV, encoding="latin-1") as f:
        reader = csv.DictReader(f)
        for row in reader:
            phase = row.get("PhaseOfEducation (name)", "")
            status = row.get("EstablishmentStatus (name)", "")
            group = row.get("EstablishmentTypeGroup (name)", "")

            if "Secondary" not in phase or status != "Open" or group not in state_types:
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
                "group": group,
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
    return schools


def load_ofsted():
    """Load Ofsted ratings indexed by URN."""
    ratings = {}
    with open(OFSTED_CSV, encoding="latin-1") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("Ofsted phase", "") != "Secondary":
                continue
            urn = row.get("URN", "").strip()
            if not urn:
                continue
            rating_num = row.get("Overall effectiveness", "").strip()
            ratings[int(urn)] = {
                "ofsted_rating": OFSTED_LABELS.get(rating_num),
                "ofsted_date": row.get("Inspection start date", "").strip(),
            }
    return ratings


KS4_API_CSV = DATA_DIR / "ks4_2025_api.csv"
KS5_CSV = DATA_DIR / "ks5_performance.csv"


def load_ks4_subject():
    """Compute GCSE % grades 7-9 per school from KS4 subject-level XLSX (2023/24)."""
    import openpyxl

    wb = openpyxl.load_workbook(KS4_XLSX, read_only=True)
    ws = wb["Institution_results"]

    school_grades = defaultdict(lambda: {"total": 0, "high": 0})
    for row in ws.iter_rows(min_row=2, values_only=True):
        urn, qual = row[0], row[4]
        grade, entries = row[10], row[12]

        if not isinstance(urn, (int, float)) or urn is None:
            continue
        if qual != "GCSE (9-1) Full Course":
            continue
        if not isinstance(entries, (int, float)) or entries <= 0:
            continue

        school_grades[int(urn)]["total"] += entries
        if isinstance(grade, (int, float)) and grade >= 7:
            school_grades[int(urn)]["high"] += entries

    wb.close()

    results = {}
    for urn, d in school_grades.items():
        if d["total"] > 0:
            results[urn] = round(100 * d["high"] / d["total"], 1)
    return results


def load_ks4_api():
    """Load Attainment 8 and GCSE % grades 7-9 from 2024/25 API CSV."""
    results = {}
    if not KS4_API_CSV.exists():
        return results

    with open(KS4_API_CSV, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("breakdown") != "Total":
                continue
            urn = row.get("school_urn", "").strip()
            if not urn:
                continue
            try:
                urn = int(urn)
            except ValueError:
                continue

            att8 = row.get("attainment8_average", "")
            try:
                att8 = round(float(att8), 1)
            except (ValueError, TypeError):
                att8 = None

            results[urn] = {"att8_2025": att8}
    return results


def load_ks5():
    """Load A-level performance data (4 years) from KS5 CSV."""
    results = {}
    if not KS5_CSV.exists():
        return results

    with open(KS5_CSV, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("disadvantage_status") != "Total":
                continue
            if row.get("exam_cohort") != "Academic":
                continue
            urn = row.get("school_urn", "").strip()
            if not urn:
                continue
            try:
                urn = int(urn)
            except ValueError:
                continue

            tp = row.get("time_period", "")
            aps = row.get("aps_per_entry", "")
            grade = row.get("aps_per_entry_grade", "")

            try:
                aps = round(float(aps), 1)
            except (ValueError, TypeError):
                aps = None

            if urn not in results:
                results[urn] = {}
            results[urn][tp] = {"aps": aps, "grade": grade}

    # Compute summary per school: latest grade + trend
    summary = {}
    for urn, years in results.items():
        sorted_years = sorted(years.keys())
        latest = years[sorted_years[-1]]
        # Build APS history for trend
        aps_history = {y: years[y]["aps"] for y in sorted_years if years[y]["aps"] is not None}

        trend = None
        if len(aps_history) >= 2:
            vals = [aps_history[y] for y in sorted(aps_history.keys())]
            first, last = vals[0], vals[-1]
            diff = last - first
            if diff > 2:
                trend = "up"
            elif diff < -2:
                trend = "down"
            else:
                trend = "stable"

        summary[urn] = {
            "alevel_grade": latest["grade"] if latest["grade"] not in ("", "z", "x") else None,
            "alevel_aps": latest["aps"],
            "alevel_trend": trend,
            "alevel_history": {y: years[y]["aps"] for y in sorted_years if years[y]["aps"] is not None},
        }
    return summary


def main():
    print("Loading GIAS data...")
    schools = load_gias()
    print(f"  {len(schools)} open state secondary schools")

    print("Loading Ofsted ratings...")
    ofsted = load_ofsted()
    print(f"  {len(ofsted)} secondary Ofsted records")

    print("Loading KS4 GCSE results (2023/24 subject data)...")
    ks4_subject = load_ks4_subject()
    print(f"  {len(ks4_subject)} schools with 2023/24 GCSE data")

    print("Loading KS4 results (2024/25 API)...")
    ks4_api = load_ks4_api()
    print(f"  {len(ks4_api)} schools with 2024/25 data")

    print("Loading KS5 A-level results (2021/22-2024/25)...")
    ks5 = load_ks5()
    print(f"  {len(ks5)} schools with A-level data")

    # Merge
    matched_ofsted = 0
    matched_ks4 = 0
    matched_api = 0
    matched_ks5 = 0
    for urn, school in schools.items():
        if urn in ofsted:
            school.update(ofsted[urn])
            matched_ofsted += 1
        if urn in ks4_subject:
            school["gcse_pct_7_9"] = ks4_subject[urn]
            matched_ks4 += 1
        if urn in ks4_api:
            school.update(ks4_api[urn])
            matched_api += 1
        if urn in ks5:
            school.update(ks5[urn])
            matched_ks5 += 1

    print(f"\nMatched: {matched_ofsted} Ofsted, {matched_ks4} GCSE, {matched_api} Att8, {matched_ks5} A-level")

    # Convert to sorted list
    result = sorted(schools.values(), key=lambda s: -(s.get("gcse_pct_7_9") or 0))

    # Add rank based on GCSE %7-9
    rank = 1
    for s in result:
        if s.get("gcse_pct_7_9") is not None:
            s["rank"] = rank
            rank += 1

    OUTPUT.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print(f"\nWrote {len(result)} schools to {OUTPUT} ({OUTPUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
