#!/usr/bin/env python3
"""Download the official school datasets used by 07_build_all_schools.py.

Everything is published by the DfE or Ofsted and needs no key. Files go to data/raw/,
which is not committed because some are over GitHub's size limit.
"""

import io
import json
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import requests

RAW_DIR = Path("data/raw")
EES_API = "https://api.education.gov.uk/statistics/v1/data-sets/{}/csv"
EES_DATA_SETS = {
    "ks4_performance.csv": "19e39901-a96c-be76-b9c2-6af54ae076d2",
    "ks4_subject_grades.csv": "1ae39901-b462-df76-b108-640a078d7944",
    "ks5_performance.csv": "019c2960-81e3-70c2-8d65-72c3718ae4fd",
    "ks5_subject_grades.csv": "019c2960-df54-772f-8ad4-a2bc3d3b134f",
}
OFSTED_LISTING = (
    "https://www.gov.uk/api/content/government/statistical-data-sets/"
    "monthly-management-information-ofsteds-school-inspections-outcomes"
)
# Private schools that Ofsted inspects; most others are inspected by ISI, which gives no grades
OFSTED_PRIVATE_LISTING = (
    "https://www.gov.uk/api/content/government/statistical-data-sets/"
    "non-association-independent-schools-inspections-and-outcomes-management-information"
)
# Redirects to the latest year's release
ADMISSIONS_PAGE = (
    "https://explore-education-statistics.service.gov.uk/find-statistics/"
    "primary-and-secondary-school-applications-and-offers"
)
ADMISSIONS_ZIP = "https://content.explore-education-statistics.service.gov.uk/api/releases/{}/files?fromPage=ReleaseDownloads"


def get(url):
    response = requests.get(url, timeout=300)
    response.raise_for_status()
    return response


def save(name, content):
    # Write to a temporary name first, so a failed run never leaves half a file
    partial = RAW_DIR / f"{name}.part"
    partial.write_bytes(content)
    partial.replace(RAW_DIR / name)
    print(f"  {name} ({len(content) / 1e6:.0f} MB)")


def fetch_ees(name, data_set_id):
    save(name, get(EES_API.format(data_set_id)).content)


def newest_ofsted_file(listing, title_pattern):
    """Return the date and URL of the newest CSV whose title matches; the pattern captures its date."""
    pattern = re.compile(title_pattern)
    releases = []
    for attachment in get(listing).json()["details"]["attachments"]:
        match = pattern.search(attachment.get("title", ""))
        if match and attachment["url"].endswith(".csv"):
            releases.append((datetime.strptime(" ".join(match.groups()), "%d %b %Y"), attachment["url"]))
    return max(releases)


def fetch_ofsted_private():
    _, url = newest_ofsted_file(OFSTED_PRIVATE_LISTING, r"as at \d+ \w+ \d{4}: most recent inspections data as at (\d+ \w{3})\w* (\d{4})$")
    content = get(url).content
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        content = content.decode("cp1252").encode("utf-8")
    save("ofsted_private.csv", content)


def fetch_ofsted():
    as_at, url = newest_ofsted_file(OFSTED_LISTING, r"state-funded schools - latest inspections as at (\d+ \w{3})\w* (\d{4})$")
    save("ofsted.csv", get(url).content)
    save("ofsted_as_at.json", json.dumps({"as_at": as_at.strftime("%d %B %Y").lstrip("0")}).encode())


def fetch_admissions():
    page = get(ADMISSIONS_PAGE).text
    release_id = re.search(r'"id":"([0-9a-f-]{36})","releaseId":"[0-9a-f-]{36}","isLatestRelease":true', page).group(1)
    with zipfile.ZipFile(io.BytesIO(get(ADMISSIONS_ZIP.format(release_id)).content)) as archive:
        school_level = [n for n in archive.namelist() if "schoollevel" in n.lower() and n.endswith(".csv")]
        if len(school_level) != 1:
            raise RuntimeError(f"Expected one school-level admissions file, found {school_level}")
        save("admissions.csv", archive.read(school_level[0]))


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Downloading to {RAW_DIR}/ ...")
    with ThreadPoolExecutor() as pool:
        jobs = [pool.submit(fetch_ees, name, data_set_id) for name, data_set_id in EES_DATA_SETS.items()]
        jobs += [pool.submit(fetch_ofsted), pool.submit(fetch_ofsted_private), pool.submit(fetch_admissions)]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    main()
