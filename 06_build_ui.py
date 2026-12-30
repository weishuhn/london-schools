#!/usr/bin/env python3
"""Build a self-contained HTML dashboard for England schools + properties."""

import json
from pathlib import Path

DATA_DIR = Path("data")
OUTPUT = DATA_DIR / "london_schools.html"


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def script_json(value):
    """JSON that is safe inside a <script> block: no text in it can close the block."""
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")


def main():
    # --- Load data ---
    all_schools_file = DATA_DIR / "all_state_secondaries.json"
    if all_schools_file.exists():
        schools = load_json(all_schools_file)
    else:
        geocoded_file = DATA_DIR / "england_schools_geocoded.json"
        if not geocoded_file.exists():
            geocoded_file = DATA_DIR / "london_schools_geocoded.json"
        schools = load_json(geocoded_file)
    # Private schools are kept apart so that they do not affect the state ranking
    schools += load_json(DATA_DIR / "private_schools.json")
    # Filter out schools without coordinates
    schools = [s for s in schools if s.get("lat") and s.get("lon")]
    # School names are not unique, so the page looks schools up by id
    for i, s in enumerate(schools):
        s["id"] = str(s.get("urn") or f"n{i}")

    # Years and dates of the published figures, shown next to them on the page
    sources = load_json(DATA_DIR / "data_sources.json")

    # Load stations
    stations_file = DATA_DIR / "london_stations.json"
    stations = load_json(stations_file) if stations_file.exists() else []

    # Load transport lines GeoJSON
    lines_file = DATA_DIR / "london_lines.json"
    lines_geojson = load_json(lines_file) if lines_file.exists() else {"type": "FeatureCollection", "features": []}

    print(f"Loaded {len(schools)} schools, {len(stations)} stations, {len(lines_geojson.get('features', []))} transport lines")

    # --- Build HTML ---
    schools_json = script_json(schools)
    stations_json = script_json(stations)
    lines_json = script_json(lines_geojson)

    html = build_html(schools_json, stations_json, lines_json, script_json(sources))
    OUTPUT.write_text(html, encoding="utf-8")
    print(f"Written to {OUTPUT} ({len(html):,} bytes)")


def build_html(schools_json, stations_json, lines_json, sources_json):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>England Schools Property Finder</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Oxygen,Ubuntu,sans-serif; background:#0f172a; color:#e2e8f0; }}

/* Tabs */
.tab-bar {{ display:flex; background:#1e293b; border-bottom:2px solid #334155; }}
.tab-btn {{ padding:12px 24px; cursor:pointer; border:none; background:none; color:#94a3b8; font-size:14px; font-weight:600; transition:all .2s; }}
.tab-btn:hover {{ color:#e2e8f0; background:#334155; }}
.tab-btn.active {{ color:#38bdf8; border-bottom:2px solid #38bdf8; margin-bottom:-2px; }}
.tab-page {{ display:none; height:calc(100vh - 46px); }}
.tab-page.active {{ display:flex; }}

/* Page 1: Schools Map */
.sidebar {{ width:320px; min-width:320px; background:#1e293b; overflow-y:auto; border-right:1px solid #334155; }}
.sidebar-header {{ padding:16px; border-bottom:1px solid #334155; }}
.sidebar-header h2 {{ font-size:16px; color:#f1f5f9; margin-bottom:8px; }}
.search-box {{ width:100%; padding:8px 12px; border:1px solid #475569; border-radius:6px; background:#0f172a; color:#e2e8f0; font-size:13px; }}
.search-box::placeholder {{ color:#64748b; }}
.borough-group {{ border-bottom:1px solid #334155; }}
.borough-title {{ padding:10px 16px; font-size:12px; font-weight:700; color:#94a3b8; text-transform:uppercase; letter-spacing:.5px; background:#1a2332; cursor:pointer; }}
.borough-title:hover {{ background:#253347; }}
.school-item {{ padding:10px 16px; cursor:pointer; display:flex; align-items:center; gap:10px; transition:background .15s; border-bottom:1px solid #1a2332; }}
.school-item:hover {{ background:#334155; }}
.rank-badge {{ min-width:28px; height:28px; border-radius:50%; display:flex; align-items:center; justify-content:center; font-size:11px; font-weight:700; color:#fff; }}
.school-info {{ flex:1; min-width:0; }}
.school-name {{ font-size:13px; font-weight:600; color:#f1f5f9; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.school-meta {{ font-size:11px; color:#94a3b8; margin-top:2px; }}
#main-map {{ flex:1; }}
#main-map, #props-map {{ position:relative; z-index:0; }}
.map-select {{ padding:4px; border-radius:4px; border:1px solid #475569; background:#1e293b; color:#e2e8f0; font-size:12px; }}
#filter-sector {{ width:100%; margin-top:6px; }}
.filter-row {{ display:flex; gap:6px; margin-top:6px; align-items:center; }}
.filter-row .map-select {{ flex:1; min-width:0; }}
.filter-check {{ display:flex; align-items:center; gap:4px; font-size:12px; color:#e2e8f0; cursor:pointer; }}
.filter-check input, .filter-row input[type=range] {{ accent-color:#38bdf8; }}
.filter-row input[type=range] {{ flex:1; min-width:0; }}
.gcse-label {{ font-size:11px; color:#94a3b8; white-space:nowrap; }}
#reset-filters {{ margin-top:6px; padding:4px 8px; border-radius:4px; border:1px solid #f59e0b; background:transparent; color:#f59e0b; font-size:12px; cursor:pointer; }}
.popup-link {{ font-size:12px; }}

/* School picker */
.picker {{ position:relative; }}
.picker input {{ width:100%; padding:8px 10px; border:1px solid #475569; border-radius:6px; background:#0f172a; color:#e2e8f0; font-size:13px; }}
.picker-list {{ position:absolute; left:0; right:0; top:calc(100% + 4px); z-index:5; max-height:320px; overflow-y:auto; background:#0f172a; border:1px solid #475569; border-radius:6px; box-shadow:0 8px 24px rgba(0,0,0,.5); }}
.picker-option {{ padding:8px 10px; font-size:13px; cursor:pointer; border-bottom:1px solid #1e293b; }}
.picker-option small {{ display:block; color:#94a3b8; font-size:11px; }}
.picker-option:hover, .picker-option[aria-selected=true] {{ background:#334155; }}

/* Page 2: Properties */
.props-panel {{ width:320px; min-width:320px; background:#1e293b; overflow-y:auto; border-right:1px solid #334155; padding:16px; }}
.props-panel h2 {{ font-size:16px; color:#f1f5f9; margin-bottom:12px; }}
.props-panel label {{ display:block; font-size:12px; color:#94a3b8; margin-bottom:4px; margin-top:12px; }}
.props-panel select, .props-panel input[type=number] {{ width:100%; padding:8px 10px; border:1px solid #475569; border-radius:6px; background:#0f172a; color:#e2e8f0; font-size:13px; }}
.school-card {{ background:#0f172a; border:1px solid #334155; border-radius:8px; padding:14px; margin-top:14px; }}
.school-card h3 {{ font-size:14px; color:#f1f5f9; margin-bottom:8px; }}
.school-card .stat {{ display:flex; justify-content:space-between; font-size:12px; padding:3px 0; }}
.school-card .stat-label {{ color:#94a3b8; }}
.school-card .stat-value {{ color:#e2e8f0; font-weight:600; }}
.filter-section {{ margin-top:16px; padding-top:16px; border-top:1px solid #334155; }}
.result-count {{ margin-top:12px; font-size:13px; color:#38bdf8; font-weight:600; }}

.props-right {{ flex:1; display:flex; flex-direction:column; }}
#props-map {{ height:40%; min-height:250px; }}
.props-list {{ flex:1; overflow-y:auto; padding:16px; background:#0f172a; }}
.prop-card {{ background:#1e293b; border:1px solid #334155; border-radius:8px; overflow:hidden; margin-bottom:12px; transition:border-color .15s; display:flex; }}
.prop-card:hover {{ border-color:#38bdf8; }}
.prop-thumb {{ width:140px; min-width:140px; height:140px; object-fit:cover; background:#0f172a; }}
.prop-body {{ padding:14px; flex:1; min-width:0; }}
.prop-price {{ font-size:18px; font-weight:700; color:#f1f5f9; }}
.prop-distance {{ font-size:12px; color:#38bdf8; margin-left:8px; }}
.prop-address {{ font-size:13px; color:#94a3b8; margin-top:4px; }}
.prop-details {{ display:flex; gap:12px; margin-top:8px; font-size:12px; color:#cbd5e1; }}
.prop-summary {{ font-size:12px; color:#64748b; margin-top:6px; line-height:1.4; }}
.prop-link {{ display:inline-block; margin-top:8px; font-size:12px; color:#38bdf8; text-decoration:none; }}
.prop-link:hover {{ text-decoration:underline; }}
.data-note {{ padding:12px 16px; font-size:11px; line-height:1.5; color:#94a3b8; }}
.stat-note {{ font-size:11px; color:#94a3b8; font-weight:400; }}
.stat-detail {{ font-size:11px; color:#94a3b8; line-height:1.5; padding:0 0 4px; }}
.stat-detail a {{ color:#38bdf8; }}
.no-results {{ text-align:center; padding:40px; color:#64748b; }}

/* Scrollbar */
::-webkit-scrollbar {{ width:6px; }}
::-webkit-scrollbar-track {{ background:#0f172a; }}
::-webkit-scrollbar-thumb {{ background:#475569; border-radius:3px; }}

/* Leaflet popup */
.leaflet-popup-content-wrapper {{ background:#1e293b; color:#e2e8f0; border-radius:8px; }}
.leaflet-popup-tip {{ background:#1e293b; }}
.leaflet-popup-content {{ font-size:13px; line-height:1.5; }}
.leaflet-popup-content a {{ color:#38bdf8; }}
.station-icon {{ filter: drop-shadow(0 1px 2px rgba(0,0,0,.5)); }}
.popup-title {{ font-weight:700; font-size:14px; margin-bottom:6px; }}
.popup-stat {{ font-size:12px; color:#94a3b8; }}

/* Phone-only controls */
.phone-only {{ display:none; }}

/* --- Phones, upright or sideways (keep in step with PHONE below) --- */
@media (max-width: 768px), (max-height: 500px) {{
  body {{ height:100vh; height:100dvh; display:flex; flex-direction:column; overflow:hidden; }}
  .phone-only {{ display:block; }}
  .tab-bar {{ flex:none; }}
  .tab-btn {{ flex:1; text-align:center; min-height:44px; padding:8px; }}
  .tab-page {{ flex:1; min-height:0; height:auto; }}
  button, select, input {{ touch-action:manipulation; }}
  .phone-btn {{ min-height:44px; padding:0 14px; border:1px solid #475569; border-radius:8px; background:#0f172a; color:#e2e8f0; font-size:15px; font-weight:600; cursor:pointer; }}
  .phone-btn[aria-expanded=true] {{ border-color:#38bdf8; color:#38bdf8; }}
  .phone-btn.filters-on {{ border-color:#f59e0b; color:#f59e0b; }}

  /* Page 1: the map fills the page and the list opens over it */
  #page-schools.active {{ display:grid; grid-template:auto minmax(0,1fr) / minmax(0,1fr); }}
  .sidebar {{ display:contents; }}
  .sidebar-header {{ grid-area:1/1; position:relative; z-index:3; display:flex; gap:8px; padding:8px 12px; background:#1e293b; }}
  .sidebar-header h2 {{ display:none; }}
  .search-box {{ flex:1; min-width:0; min-height:44px; font-size:16px; }}
  #main-map {{ grid-area:2/1; }}
  #list-panel {{ grid-area:2/1; z-index:1; overflow-y:auto; background:#1e293b; padding-bottom:80px; visibility:hidden; }}
  .list-open #list-panel {{ visibility:visible; }}
  #list-summary {{ padding:12px 16px; font-size:14px; color:#38bdf8; }}
  #view-toggle {{ grid-area:2/1; z-index:2; align-self:end; justify-self:center; margin-bottom:26px; border-radius:22px; padding:0 22px; background:#38bdf8; border-color:#38bdf8; color:#0f172a; box-shadow:0 3px 12px rgba(0,0,0,.45); }}
  .school-item {{ min-height:56px; }}
  .school-name {{ font-size:15px; }}
  .school-meta {{ font-size:12px; }}

  #map-filters {{ display:none; position:absolute; top:100%; left:0; right:0; max-height:calc(100vh - 110px); max-height:calc(100dvh - 110px); overflow-y:auto; padding:4px 12px 12px; background:#1e293b; border-bottom:1px solid #475569; box-shadow:0 10px 24px rgba(0,0,0,.5); }}
  .filters-open #map-filters {{ display:block; }}
  .map-select {{ min-height:44px; padding:8px; font-size:16px; border-radius:8px; }}
  .filter-row {{ flex-wrap:wrap; }}
  .filter-row .map-select {{ flex:1 1 40%; }}
  .filter-check {{ min-height:44px; padding-right:12px; gap:8px; font-size:15px; }}
  .filter-check input {{ width:22px; height:22px; }}
  .filter-row input[type=range] {{ height:44px; }}
  .gcse-label {{ font-size:14px; }}
  #reset-filters {{ min-height:44px; padding:0 14px; font-size:15px; border-radius:8px; }}
  #close-filters {{ width:100%; margin-top:10px; background:#38bdf8; border-color:#38bdf8; color:#0f172a; }}

  .popup-link {{ display:inline-block; padding:12px 24px 12px 0; font-size:15px; }}

  /* Page 2: one scrolling page */
  #page-properties.active {{ display:block; overflow-y:auto; }}
  .props-panel {{ width:100%; min-width:0; overflow:visible; border-right:none; padding:10px 12px 12px; }}
  .props-panel h2, .picker-label {{ display:none !important; }}
  .picker input, .props-panel select, .props-panel input[type=number] {{ min-height:44px; font-size:16px; }}
  .picker-list {{ max-height:50vh; max-height:50dvh; }}
  .picker-option {{ min-height:48px; font-size:15px; }}
  .picker-option small {{ font-size:12px; }}
  #school-summary {{ margin-top:10px; font-size:14px; line-height:1.6; color:#cbd5e1; }}
  .panel-buttons {{ display:flex; gap:8px; margin-top:10px; }}
  .panel-buttons .phone-btn {{ flex:1; }}
  #school-detail-card, .filter-section {{ display:none; }}
  .show-details #school-detail-card, .show-filters .filter-section {{ display:block; }}
  .school-card .stat {{ font-size:14px; gap:12px; }}
  .school-card .stat-value {{ text-align:right; }}
  .stat-note, .stat-detail {{ font-size:12px; }}
  .result-count {{ font-size:14px; }}
  .props-right {{ display:block; }}
  #props-map {{ height:34vh; min-height:170px; }}
  .props-list {{ overflow:visible; padding:12px; }}
  .prop-thumb {{ width:112px; min-width:112px; height:auto; min-height:124px; }}
  .prop-body {{ padding:10px 12px 0; }}
  .prop-price {{ font-size:17px; }}
  .prop-details {{ flex-wrap:wrap; gap:2px 10px; margin-top:4px; }}
  .prop-summary {{ display:none; }}
  .prop-link {{ margin-top:0; padding:14px 12px 14px 0; font-size:14px; }}
}}
/* Sideways phone: keep the button clear of the chosen school in the middle */
@media (max-height: 500px) {{
  #view-toggle {{ justify-self:start; margin:0 0 12px 12px; }}
}}
</style>
</head>
<body>

<div class="tab-bar">
  <button class="tab-btn active" data-tab="page-schools">Schools Map</button>
  <button class="tab-btn" data-tab="page-properties">School Properties</button>
</div>

<div id="page-schools" class="tab-page active">
  <div class="sidebar">
    <div class="sidebar-header">
      <h2>England Schools</h2>
      <input type="search" class="search-box" id="school-search" placeholder="Search schools..." aria-label="Search schools" autocomplete="off">
      <button type="button" class="phone-only phone-btn" id="open-filters" aria-expanded="false" aria-controls="map-filters">Filters</button>
      <div id="map-filters">
        <select id="filter-sector" class="map-select" aria-label="State or private">
          <option value="">State and private schools</option>
          <option value="state">State schools only</option>
          <option value="private">Private schools only (blue)</option>
          <option value="unscored">Private schools with no scores</option>
        </select>
        <div class="filter-row">
          <select id="filter-ofsted" class="map-select" aria-label="Ofsted">
            <option value="">All Ofsted</option>
            <optgroup label="Older grades">
              <option value="Outstanding">Outstanding (overall or education)</option>
              <option value="Good">Good (overall or education)</option>
            </optgroup>
            <optgroup label="New report cards">
              <option value="card-expected">All areas expected or better</option>
              <option value="card-strong">Mostly strong or better</option>
            </optgroup>
          </select>
          <label class="filter-check"><input type="checkbox" id="filter-boys" checked> Boys</label>
          <label class="filter-check"><input type="checkbox" id="filter-girls" checked> Girls</label>
          <select id="filter-admissions" class="map-select" aria-label="Admissions">
            <option value="">All Admissions</option>
            <option value="Non-selective">Non-selective</option>
            <option value="Selective">Selective</option>
          </select>
        </div>
        <div class="filter-row">
          <label class="gcse-label" for="filter-gcse">GCSE 7-9 min:</label>
          <input type="range" id="filter-gcse" min="0" max="100" value="0">
          <span class="gcse-label" id="filter-gcse-val" style="min-width:30px;">0%</span>
        </div>
        <label class="filter-check" style="margin-top:4px;"><input type="checkbox" id="filter-progress"> Above-average A-level progress</label>
        <button type="button" id="reset-filters" hidden>Filters are on &ndash; reset</button>
        <button type="button" class="phone-only phone-btn" id="close-filters">Done</button>
      </div>
    </div>
    <div id="list-panel">
      <div class="phone-only" id="list-summary"></div>
      <div id="school-list"></div>
      <div class="data-note" id="data-note"></div>
    </div>
  </div>
  <button type="button" class="phone-only phone-btn" id="view-toggle">List</button>
  <div id="main-map"></div>
</div>

<div id="page-properties" class="tab-page">
  <div class="props-panel">
    <h2>School Properties</h2>
    <label class="picker-label" for="school-picker">Select School</label>
    <div class="picker">
      <input type="search" id="school-picker" role="combobox" aria-label="Select school" aria-expanded="false" aria-controls="picker-list" aria-autocomplete="list" autocomplete="off" placeholder="School name, area or postcode">
      <div class="picker-list" id="picker-list" role="listbox" hidden></div>
    </div>
    <div class="phone-only" id="school-summary"></div>
    <div class="phone-only"><div class="panel-buttons">
      <button type="button" class="phone-btn" data-panel="show-details" aria-expanded="false">School details</button>
      <button type="button" class="phone-btn" data-panel="show-filters" aria-expanded="false">Filters &amp; sort</button>
    </div></div>
    <div id="school-detail-card"></div>
    <div class="filter-section">
      <label for="filter-min-price">Min Price (&pound;)</label>
      <input type="number" id="filter-min-price" value="750000" min="0" placeholder="No minimum" step="50000">
      <label for="filter-max-price">Max Price (&pound;)</label>
      <input type="number" id="filter-max-price" value="3000000" min="0" placeholder="No maximum" step="50000">
      <label for="filter-beds">Min Bedrooms</label>
      <select id="filter-beds">
        <option value="0">Any</option>
        <option value="1">1+</option>
        <option value="2">2+</option>
        <option value="3">3+</option>
        <option value="4" selected>4+</option>
        <option value="5">5+</option>
        <option value="6">6+</option>
      </select>
      <label for="filter-type">Property Type</label>
      <select id="filter-type">
        <option value="">All</option>
        <option value="Flat">Flat / Apartment</option>
        <option value="Terraced">Terraced</option>
        <option value="Semi-Detached">Semi-Detached</option>
        <option value="Detached">Detached</option>
        <option value="End of Terrace">End of Terrace</option>
      </select>
      <label for="sort-by">Sort By</label>
      <select id="sort-by">
        <option value="distance">Distance (nearest)</option>
        <option value="price-asc">Price (low to high)</option>
        <option value="price-desc">Price (high to low)</option>
        <option value="date-desc">Date listed (newest)</option>
        <option value="date-asc">Date listed (oldest)</option>
        <option value="beds-desc">Bedrooms (most)</option>
      </select>
    </div>
    <div class="result-count" id="result-count"></div>
  </div>
  <div class="props-right">
    <div id="props-map"></div>
    <div class="props-list" id="props-list"></div>
  </div>
</div>

<script>
const SCHOOLS = {schools_json};
const SOURCES = {sources_json};
const STATIONS = {stations_json};
const LINES = {lines_json};

const UNIVERSITIES = [
  {{ name: 'University of Birmingham', lat: 52.4508, lon: -1.9305, desc: 'Russell Group' }},
  {{ name: 'University of Bristol', lat: 51.4590, lon: -2.6026, desc: 'Russell Group' }},
  {{ name: 'University of Cambridge', lat: 52.2043, lon: 0.1149, desc: 'Russell Group' }},
  {{ name: 'Cardiff University', lat: 51.4876, lon: -3.1783, desc: 'Russell Group' }},
  {{ name: 'Durham University', lat: 54.7681, lon: -1.5720, desc: 'Russell Group' }},
  {{ name: 'University of Edinburgh', lat: 55.9445, lon: -3.1892, desc: 'Russell Group' }},
  {{ name: 'University of Exeter', lat: 50.7352, lon: -3.5343, desc: 'Russell Group' }},
  {{ name: 'University of Glasgow', lat: 55.8723, lon: -4.2882, desc: 'Russell Group' }},
  {{ name: 'Imperial College London', lat: 51.4988, lon: -0.1749, desc: 'Russell Group' }},
  {{ name: "King's College London", lat: 51.5115, lon: -0.1160, desc: 'Russell Group' }},
  {{ name: 'University of Leeds', lat: 53.8067, lon: -1.5551, desc: 'Russell Group' }},
  {{ name: 'University of Liverpool', lat: 53.4066, lon: -2.9650, desc: 'Russell Group' }},
  {{ name: 'LSE', lat: 51.5144, lon: -0.1165, desc: 'Russell Group' }},
  {{ name: 'University of Manchester', lat: 53.4668, lon: -2.2339, desc: 'Russell Group' }},
  {{ name: 'Newcastle University', lat: 54.9801, lon: -1.6148, desc: 'Russell Group' }},
  {{ name: 'University of Nottingham', lat: 52.9388, lon: -1.1958, desc: 'Russell Group' }},
  {{ name: 'University of Oxford', lat: 51.7577, lon: -1.2534, desc: 'Russell Group' }},
  {{ name: "Queen Mary University of London", lat: 51.5243, lon: -0.0399, desc: 'Russell Group' }},
  {{ name: "Queen's University Belfast", lat: 54.5847, lon: -5.9345, desc: 'Russell Group' }},
  {{ name: 'University of Sheffield', lat: 53.3811, lon: -1.4883, desc: 'Russell Group' }},
  {{ name: 'University of Southampton', lat: 50.9346, lon: -1.3964, desc: 'Russell Group' }},
  {{ name: 'UCL', lat: 51.5246, lon: -0.1340, desc: 'Russell Group' }},
  {{ name: 'University of Warwick', lat: 52.3793, lon: -1.5615, desc: 'Russell Group' }},
  {{ name: 'University of York', lat: 53.9471, lon: -1.0530, desc: 'Russell Group' }}
];

const PROPERTY_API = 'https://london-schools-api.weishuhn.net';
const SEARCH_RADII = ['0.5', '1', '3', '5'];  // miles; Rightmove rejects most other values
const PAGE_SIZE = 24;
const MAX_PER_RADIUS = 96;
const ENOUGH_RESULTS = 50;
const FLAT_TYPES = ['Flat', 'Apartment', 'Studio', 'Maisonette', 'Penthouse', 'Ground Flat', 'Ground Maisonette', 'Duplex', 'Block of Apartments'];
const postcodeCache = {{}};
const propertiesCache = {{}};

function esc(value) {{
  return String(value ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
}}

function slimProperty(p) {{
  const priceObj = p.price || {{}};
  const displayPrices = priceObj.displayPrices || [];
  const propImages = p.propertyImages || {{}};
  let imageUrl = propImages.mainImageSrc;
  if (!imageUrl) {{
    const imgs = propImages.images || p.images || [];
    if (imgs.length) imageUrl = imgs[0].srcUrl;
  }}
  const loc = p.location || {{}};
  return {{
    id: p.id,
    price: priceObj.amount,
    price_display: displayPrices.length ? displayPrices[0].displayPrice : null,
    address: p.displayAddress || '',
    property_type: p.propertySubType,
    bedrooms: p.bedrooms,
    bathrooms: p.bathrooms,
    summary: p.summary,
    image_url: imageUrl,
    url: p.id ? 'https://www.rightmove.co.uk/properties/' + p.id : null,
    latitude: loc.latitude,
    longitude: loc.longitude,
    firstVisibleDate: p.firstVisibleDate || p.listingUpdate?.listingUpdateDate || null,
  }};
}}

async function callPropertyApi(path, params) {{
  const resp = await fetch(PROPERTY_API + path + '?' + new URLSearchParams(params));
  const data = await resp.json().catch(() => ({{}}));
  if (!resp.ok) throw new Error(data.error || 'Property service returned ' + resp.status);
  return data;
}}

async function resolvePostcodeId(postcode) {{
  if (!postcodeCache[postcode]) {{
    const data = await callPropertyApi('/postcode', {{ postcode }});
    postcodeCache[postcode] = data.locationIdentifier;
  }}
  return postcodeCache[postcode];
}}

// Filters that Rightmove applies for us, so results are not limited to a preset range
function searchFilters() {{
  const filters = {{}};
  const minPrice = parseInt(document.getElementById('filter-min-price').value);
  const maxPrice = parseInt(document.getElementById('filter-max-price').value);
  const minBedrooms = parseInt(document.getElementById('filter-beds').value);
  if (minPrice > 0) filters.minPrice = minPrice;
  if (maxPrice > 0) filters.maxPrice = maxPrice;
  if (minBedrooms > 0) filters.minBedrooms = minBedrooms;
  return filters;
}}

async function fetchProperties(school) {{
  if (!school.postcode) return [];
  const filters = searchFilters();
  const type = document.getElementById('filter-type').value;
  const cacheKey = school.id + '?' + new URLSearchParams({{ ...filters, type }});
  if (propertiesCache[cacheKey]) return propertiesCache[cacheKey];

  const locationIdentifier = await resolvePostcodeId(school.postcode);
  // Widen the search until there are enough homes, keeping the nearer ones already found
  const found = new Map();
  let limitedTo = null;  // set when there were more homes than we fetch
  for (const radius of SEARCH_RADII) {{
    for (let index = 0; index < MAX_PER_RADIUS; index += PAGE_SIZE) {{
      const data = await callPropertyApi('/search', {{
        postcode: school.postcode, locationIdentifier, radius, index, ...filters
      }});
      data.properties.forEach(p => {{ if (p.id) found.set(p.id, slimProperty(p)); }});
      const total = parseInt(String(data.resultCount).replace(/,/g, '')) || 0;
      limitedTo = total > MAX_PER_RADIUS ? {{ radius, total }} : null;
      if (data.properties.length === 0 || index + PAGE_SIZE >= total) break;
    }}
    if (applyPropertyFilters([...found.values()], type).length >= ENOUGH_RESULTS) break;
  }}

  propertiesCache[cacheKey] = [...found.values()];
  propertiesCache[cacheKey].limitedTo = limitedTo;
  return propertiesCache[cacheKey];
}}

const MODE_COLORS = {{
  'tube': '#000000',
  'dlr': '#00A4A7',
  'overground': '#EE7C0E',
  'elizabeth-line': '#6950A1',
  'tram': '#84B817',
  'national-rail': '#E21836'
}};

let mainMap, propsMap, mainMarkers = {{}}, propsMarkers = [];
let propsLineLayer = null;
let mainTransitMarkers = [];
let mainLineLayer = null;
let currentSchool = null;  // id of the school shown on the properties page
let renderToken = 0;       // identifies the latest render, so slower older ones can stop

function stationIcon(modes, lines) {{
  const primaryMode = modes.length > 0 ? modes[0] : '';
  let color = MODE_COLORS[primaryMode] || '#000';
  if (primaryMode === 'tube' && lines.length > 0) {{
    const lineFeature = LINES.features && LINES.features.find(f => f.properties.id === lines[0]);
    if (lineFeature) color = lineFeature.properties.color;
  }}
  let svg;
  if (primaryMode === 'tram') {{
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" width="20" height="20">'
      + '<line x1="10" y1="1" x2="10" y2="4" stroke="' + color + '" stroke-width="2"/>'
      + '<line x1="6" y1="1" x2="14" y2="1" stroke="' + color + '" stroke-width="1.5"/>'
      + '<rect x="4" y="4" width="12" height="10" rx="3" fill="' + color + '"/>'
      + '<rect x="6" y="6" width="3" height="4" rx="1" fill="#fff"/>'
      + '<rect x="11" y="6" width="3" height="4" rx="1" fill="#fff"/>'
      + '<circle cx="7" cy="17" r="1.5" fill="' + color + '"/>'
      + '<circle cx="13" cy="17" r="1.5" fill="' + color + '"/>'
      + '<line x1="4" y1="19" x2="16" y2="19" stroke="#666" stroke-width="1.5"/>'
      + '</svg>';
  }} else if (primaryMode === 'national-rail') {{
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" width="20" height="20">'
      + '<rect x="4" y="3" width="12" height="11" rx="3" ry="3" fill="' + color + '"/>'
      + '<rect x="3" y="2" width="14" height="3" rx="1.5" fill="' + color + '"/>'
      + '<rect x="6" y="6" width="3" height="3" rx="1" fill="#fff"/>'
      + '<rect x="11" y="6" width="3" height="3" rx="1" fill="#fff"/>'
      + '<circle cx="5" cy="12" r="0.8" fill="#ff0"/>'
      + '<circle cx="15" cy="12" r="0.8" fill="#ff0"/>'
      + '<rect x="5" y="14" width="2" height="3" fill="#555"/>'
      + '<rect x="13" y="14" width="2" height="3" fill="#555"/>'
      + '<circle cx="7" cy="17.5" r="1.5" fill="#333"/>'
      + '<circle cx="13" cy="17.5" r="1.5" fill="#333"/>'
      + '<line x1="3" y1="19" x2="17" y2="19" stroke="#666" stroke-width="1.5"/>'
      + '</svg>';
  }} else {{
    // Roundel for tube, dlr, overground, elizabeth-line, and default
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" width="20" height="20">'
      + '<circle cx="10" cy="10" r="8" stroke="' + color + '" stroke-width="3" fill="none"/>'
      + '<rect x="2" y="7.5" width="16" height="5" rx="1" fill="' + color + '"/>'
      + '</svg>';
  }}
  return L.divIcon({{
    className: 'station-icon',
    html: svg,
    iconSize: [20, 20],
    iconAnchor: [10, 10],
    popupAnchor: [0, -10]
  }});
}}

// --- Utilities ---
function haversineMiles(lat1, lon1, lat2, lon2) {{
  const R = 3958.8;
  const dLat = (lat2 - lat1) * Math.PI / 180;
  const dLon = (lon2 - lon1) * Math.PI / 180;
  const a = Math.sin(dLat/2)**2 + Math.cos(lat1*Math.PI/180)*Math.cos(lat2*Math.PI/180)*Math.sin(dLon/2)**2;
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1-a));
}}

function formatPrice(n) {{
  if (n == null) return 'N/A';
  return '\\u00a3' + n.toLocaleString('en-GB');
}}

const UNRANKED = 1e9;
function rankOf(s) {{ return parseInt(s.rank) || UNRANKED; }}

// A-levels, or all academic courses (such as the IB) where a school has no A-level figure
function sixthFormAps(s) {{ return s.alevel_aps ?? s.academic_aps ?? null; }}
function hasScore(s) {{ return sixthFormAps(s) != null || s.gcse_pct_7_9 != null; }}

// State schools by rank, then private schools by A-level results
function compareSchools(a, b) {{
  return (a.private ? 1 : 0) - (b.private ? 1 : 0) || rankOf(a) - rankOf(b)
    || (sixthFormAps(b) || 0) - (sixthFormAps(a) || 0) || (b.gcse_pct_7_9 || 0) - (a.gcse_pct_7_9 || 0) || a.name.localeCompare(b.name);
}}

const PRIVATE_COLOR = '#0284c7';
const PRIVATE_NO_GRADE = '#e2e8f0';
const PRIVATE = SCHOOLS.filter(s => s.private);
const descending = values => values.filter(v => v != null).sort((a, b) => b - a);
const PRIVATE_APS = descending(PRIVATE.map(sixthFormAps));
const PRIVATE_GCSE = descending(PRIVATE.map(s => s.gcse_pct_7_9));

// Position among private schools, 0 (best) to 1: by sixth-form results, or by GCSEs without them
function privatePosition(s) {{
  const [value, all] = sixthFormAps(s) != null ? [sixthFormAps(s), PRIVATE_APS] : [s.gcse_pct_7_9, PRIVATE_GCSE];
  return value == null ? null : all.indexOf(value) / Math.max(1, all.length - 1);
}}
function privateOutline(s) {{
  return !hasScore(s) ? PRIVATE_COLOR : sixthFormAps(s) == null ? '#f97316' : '#fff';
}}

// Dark blue for the best results to pale blue for the lowest
function privateColor(s) {{
  const t = privatePosition(s);
  if (t == null) return PRIVATE_NO_GRADE;
  const mix = (from, to) => Math.round(from + (to - from) * t);
  return `rgb(${{mix(23, 147)}},${{mix(37, 214)}},${{mix(120, 253)}})`;
}}
function privateTextColor(s) {{
  const t = privatePosition(s);
  return t != null && t < 0.5 ? '#fff' : '#0f172a';
}}
function schoolColor(s) {{ return s.private ? privateColor(s) : rankColor(s.rank); }}

// Rank-based green→yellow→red gradient
const RANK_MIN = SCHOOLS.reduce((m, s) => Math.min(m, parseInt(s.rank) || 999), 999);
const RANK_MAX = SCHOOLS.reduce((m, s) => Math.max(m, parseInt(s.rank) || 0), 0);

function rankColor(rank) {{
  const r = parseInt(rank);
  if (!r) return '#64748b';
  const t = Math.max(0, Math.min(1, (r - RANK_MIN) / (RANK_MAX - RANK_MIN)));
  // green(76,175,80) → yellow(255,235,59) → red(244,67,54)
  let red, green, blue;
  if (t < 0.5) {{
    const u = t * 2;
    red = Math.round(76 + (255 - 76) * u);
    green = Math.round(175 + (235 - 175) * u);
    blue = Math.round(80 + (59 - 80) * u);
  }} else {{
    const u = (t - 0.5) * 2;
    red = Math.round(255 + (244 - 255) * u);
    green = Math.round(235 + (67 - 235) * u);
    blue = Math.round(59 + (54 - 59) * u);
  }}
  return `rgb(${{red}},${{green}},${{blue}})`;
}}

const OFSTED_COLORS = {{ 'Outstanding': '#16a34a', 'Good': '#2563eb', 'Requires Improvement': '#b45309', 'Inadequate': '#dc2626' }};
const CARD_GRADES = ['Exceptional', 'Strong standard', 'Expected standard', 'Needs attention', 'Urgent improvement'];

function badge(text, color) {{
  return `<span style="display:inline-block;background:${{color}};color:#fff;padding:1px 6px;border-radius:3px;font-size:11px;font-weight:600;">${{text}}</span>`;
}}

// Report cards have no overall grade, so they are summarised by counting areas
function cardSummary(areas) {{
  const grades = Object.values(areas);
  return CARD_GRADES.map(g => [grades.filter(x => x === g).length, g.replace(' standard', '').toLowerCase()])
    .filter(([n]) => n).map(([n, g]) => n + ' ' + g).join(', ');
}}

function ofstedBadge(school) {{
  const o = school.ofsted;
  if (!o) return '';
  if (o.kind === 'card') return badge('Report card: ' + cardSummary(o.areas), '#475569');
  if (!o.rating) return '';
  return badge(o.kind === 'areas' ? 'Education: ' + o.rating : o.rating, OFSTED_COLORS[o.rating]);
}}

function matchesOfsted(school, wanted) {{
  const o = school.ofsted;
  if (!o) return false;
  if (!wanted.startsWith('card-')) return o.rating === wanted;
  if (o.kind !== 'card') return false;
  const levels = Object.values(o.areas).map(g => CARD_GRADES.indexOf(g));
  if (wanted === 'card-expected') return levels.every(l => l <= 2);
  return levels.filter(l => l <= 1).length > levels.length / 2;
}}

function stat(label, value, note) {{
  return `<div class="stat"><span class="stat-label">${{label}}</span><span class="stat-value">${{value}}${{note ? ' <span class="stat-note">' + note + '</span>' : ''}}</span></div>`;
}}

function ofstedDetails(school) {{
  const o = school.ofsted;
  if (!o) return stat('Ofsted', 'No graded inspection found');
  const title = {{ card: 'Report card', overall: badge(o.rating, OFSTED_COLORS[o.rating]), areas: 'No overall grade' }}[o.kind];
  let html = stat('Ofsted', title, '(' + o.date + ')');
  if (o.areas) html += Object.entries(o.areas).map(([area, grade]) => stat('&nbsp;&nbsp;' + esc(area), esc(grade))).join('');
  if (o.safeguarding_failed) html += '<div class="stat-detail" style="color:#fca5a5;">Did not meet safeguarding standards at this inspection.</div>';
  if (o.later_visit) html += `<div class="stat-detail">Later visit (${{o.later_visit.date}}): ${{esc(o.later_visit.outcome)}}</div>`;
  if (o.predecessor) html += '<div class="stat-detail">Inspected before the school became its current legal entity.</div>';
  return html;
}}

function gcseNote() {{ return '(' + SOURCES.gcse_year + ')'; }}

function signed(n) {{ return (n > 0 ? '+' : '') + n.toFixed(2); }}

function trendMark(school) {{
  const [mark, color] = {{ up: ['&#9650;', '#16a34a'], down: ['&#9660;', '#dc2626'], stable: ['&#9644;', '#94a3b8'] }}[school.alevel_trend] || [];
  return mark ? ` <span style="color:${{color}};">${{mark}}</span>` : '';
}}

function trendNote(school) {{
  const years = Object.keys(school.alevel_history).sort();
  const label = y => y.slice(0, 4) + '/' + y.slice(4);
  return years.length > 1 ? '(change since ' + label(years[0]) + ')' : '(' + label(years[0]) + ' only)';
}}

function firstChoiceRate(school) {{
  const a = school.admissions_data;
  // Almost no first choices means the school takes applications itself, outside the council's figures
  return a && a.first > a.places / 10 ? Math.round(100 * a.first_offers / a.first) : null;
}}

function lastDistanceText(d) {{
  if (d.outcome === 'all_offered') return 'None: all applicants offered';
  if (d.outcome === 'no_cutoff') return 'No cut-off applied';
  if (d.outcome === 'other') return 'Not set by distance alone';
  const low = Math.min(...d.miles), high = Math.max(...d.miles);
  return low === high ? low.toFixed(2) + ' mi' : low.toFixed(2) + '\u2013' + high.toFixed(2) + ' mi';
}}

function admissionsDetails(school) {{
  const a = school.admissions_data, d = school.last_distance;
  let html = '';
  if (a) {{
    const rate = firstChoiceRate(school);
    html += stat('First choices offered', rate == null ? 'N/A' : rate + '%', '(' + SOURCES.admissions_year + ')');
    html += `<div class="stat-detail">${{rate == null ? 'Too few applications in the council figures' : a.first + ' put it first'}}; ${{a.places}} places offered in total</div>`;
  }}
  if (d) {{
    html += stat('Last distance', lastDistanceText(d), '(' + d.year + ')');
    html += `<div class="stat-detail">${{d.note ? esc(d.note) + '. ' : ''}}<a href="${{esc(d.source)}}" target="_blank" rel="noopener">Council source</a></div>`;
  }}
  return html;
}}

function gcseDetails(school) {{
  if (school.private && school.gcse_pct_7_9 == null) {{
    return stat('GCSE 7-9', 'Not shown') + '<div class="stat-detail">Official figures are missing or leave out most of its exams, often because it uses International GCSEs. Ask the school.</div>';
  }}
  return stat('GCSE 7-9', school.gcse_pct_7_9 != null ? school.gcse_pct_7_9 + '%' : 'N/A', gcseNote());
}}

function privateDetails(school) {{
  const record = 'https://get-information-schools.service.gov.uk/Establishments/Establishment/Details/' + school.urn;
  return stat('Ages', school.ages[0] + '\u2013' + school.ages[1])
    + stat('Boarding', school.boarding ? 'Yes' : 'No')
    + (school.ofsted ? ofstedDetails(school) : stat('Inspected by', esc(school.inspectorate || 'N/A')))
    + (school.ofsted?.standards_not_met ? '<div class="stat-detail" style="color:#fca5a5;">Did not meet all the standards for private schools at this inspection.' + (school.ofsted.standards_recheck ? ' Later check (' + esc(school.ofsted.standards_recheck.date) + '): ' + esc(school.ofsted.standards_recheck.outcome) + '.' : '') + '</div>' : '')
    + (!school.ofsted && school.inspectorate === 'ISI' ? '<div class="stat-detail">ISI gives no overall grade, so read its report.</div>' : '')
    + (!hasScore(school) ? '<div class="stat-detail">No comparable results are published. That says nothing about quality: ask the school for its results and where leavers go.</div>' : '')
    + '<div class="stat-detail">Charges fees and runs its own admissions. '
    + (school.website ? `<a href="${{esc(school.website)}}" target="_blank" rel="noopener">School website</a> &bull; ` : '')
    + `<a href="${{record}}" target="_blank" rel="noopener">Government record</a></div>`;
}}

function rankBadge(s) {{
  const grade = s.private && (s.alevel_grade || s.academic_grade);
  const text = grade ? esc(grade) : s.gcse_pct_7_9 != null ? s.gcse_pct_7_9 + '%' : '-';
  return `<div class="rank-badge" style="${{s.private ? 'color:' + privateTextColor(s) + ';' : ''}}background:${{s.private ? privateColor(s) : s.gcse_pct_7_9 != null ? rankColor(s.rank) : '#475569'}}">${{text}}</div>`;
}}

function sixthFormDetails(school) {{
  const year = '(' + SOURCES.sixth_form_year + ')';
  let html = school.alevel_grade ? stat('A-level avg', esc(school.alevel_grade) + trendMark(school), trendNote(school)) : '';
  if (school.academic_grade) html += stat('Sixth-form avg', esc(school.academic_grade), year) + '<div class="stat-detail">All academic courses, such as the IB. No A-level figure.</div>';
  if (school.ib_points) html += stat('IB Diploma avg', school.ib_points + ' points', year) + `<div class="stat-detail">${{school.ib_diplomas}} diplomas awarded; the maximum is 45</div>`;
  if (school.progress != null) html += stat('A-level progress', esc(school.progress_band), signed(school.progress)) + `<div class="stat-detail">Compared with students who had similar GCSE results ${{year}}; 0 is average</div>`;
  return html;
}}

// --- Tab switching ---
// --- Remembered between visits, in this browser only ---
function remember(key, value) {{
  try {{ localStorage.setItem('london-schools:' + key, JSON.stringify(value)); }} catch (err) {{ /* storage blocked or full */ }}
}}

function recall(key) {{
  try {{ return JSON.parse(localStorage.getItem('london-schools:' + key)); }} catch (err) {{ return null; }}
}}

function validView(view) {{
  return Array.isArray(view?.center) && view.center.length === 2 && [...view.center, view.zoom].every(Number.isFinite) ? view : null;
}}

const DEFAULT_FILTERS = {{
  'filter-sector': '', 'filter-ofsted': '', 'filter-boys': true, 'filter-girls': true,
  'filter-admissions': '', 'filter-gcse': '0', 'filter-progress': false
}};
const MAP_FILTERS = Object.keys(DEFAULT_FILTERS);

function readMapFilters() {{
  return Object.fromEntries(MAP_FILTERS.map(id => {{
    const el = document.getElementById(id);
    return [id, el.type === 'checkbox' ? el.checked : el.value];
  }}));
}}

function setMapFilters(values) {{
  MAP_FILTERS.forEach(id => {{
    const el = document.getElementById(id);
    if (values?.[id] === undefined) return;
    if (el.type === 'checkbox') el.checked = values[id] === true;
    else el.value = values[id];
    if (el.selectedIndex === -1) el.selectedIndex = 0;  // an option that no longer exists
  }});
}}

// --- Navigation ---
// Each view has its own address, so Back, Forward, reload and shared links work:
//   #map        the schools map
//   #map/<id>   the map with one school open
//   #<id>       properties near a school
// The map position is kept in history.state, so Back returns to the same place.
// The phone layout also keeps there whether the list was open and how far it was scrolled.
const PHONE = window.matchMedia('(max-width: 768px), (max-height: 500px)');
const PAGE_TITLE = document.title;
const START_VIEW = {{ center: [52.5, -1.5], zoom: 7 }};
let mainView = validView(recall('mapView')) || START_VIEW;
let mainSchool = null;    // school open on the map
let listOpen = false;     // phone layout: the list is covering the map
let loadedSchool = null;  // school whose properties have finished loading

function goTo(hash, view) {{
  if (listOpen) history.replaceState({{ ...history.state, scroll: document.getElementById('list-panel').scrollTop }}, '');
  const state = {{ view: view || null }};
  if (window.location.hash === hash) history.replaceState(state, '', hash);
  else history.pushState(state, '', hash);
  showAddress();
}}

function findSchool(key) {{
  // Older links used the school name instead of its id
  return SCHOOLS.find(s => s.id === key) || SCHOOLS.find(s => s.name === key);
}}

function showAddress() {{
  let key = '';
  try {{ key = decodeURIComponent(window.location.hash.slice(1)); }} catch (err) {{ /* malformed link: show the map */ }}
  const onMap = key.startsWith('map/');
  const school = findSchool(onMap ? key.slice(4) : key);
  if (school && !onMap) showProperties(school);
  else showMap(school, history.state || {{}});
  document.title = school ? school.name + (onMap ? ' - Map' : ' - Properties') : PAGE_TITLE;
}}

function showTab(pageId) {{
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === pageId));
  document.querySelectorAll('.tab-page').forEach(p => p.classList.toggle('active', p.id === pageId));
}}

function setListOpen(open) {{
  listOpen = open;
  document.getElementById('page-schools').classList.toggle('list-open', open);
  document.getElementById('view-toggle').textContent = open ? 'Map' : 'List';
}}

function setFiltersOpen(open) {{
  document.getElementById('page-schools').classList.toggle('filters-open', open);
  document.getElementById('open-filters').setAttribute('aria-expanded', open);
}}

function showMap(school, {{ view: savedView, list, scroll }}) {{
  const lastView = mainView;  // resizing the map can change mainView
  showTab('page-schools');
  mainMap.invalidateSize({{ animate: false }});
  mainSchool = school ? school.id : null;
  if (savedView) mainView = savedView;
  else if (school) mainView = {{ center: [school.lat, school.lon], zoom: 14 }};
  else mainView = lastView;
  mainMap.closePopup();
  // Mid-animation, Leaflet cannot shift a small map to fit the popup
  mainMap.setView(mainView.center, mainView.zoom, savedView || PHONE.matches ? {{ animate: false }} : {{}});
  if (school) mainMarkers[school.id].openPopup();
  showMainTransit(mainSchool);
  setFiltersOpen(false);
  setListOpen(!!list);
  if (list) document.getElementById('list-panel').scrollTop = scroll || 0;
}}

function saveMapView() {{
  if (!document.getElementById('page-schools').classList.contains('active')) return;
  const c = mainMap.getCenter();
  mainView = {{ center: [c.lat, c.lng], zoom: mainMap.getZoom() }};
  history.replaceState({{ ...history.state, view: mainView }}, '');
  remember('mapView', mainView);
}}

function showProperties(school) {{
  showTab('page-properties');
  if (propsMap) propsMap.invalidateSize({{ animate: false }});
  document.getElementById('school-picker').value = pickerLabel(school);
  if (loadedSchool !== school.id) {{
    document.getElementById('page-properties').scrollTop = 0;
    renderSchoolProperties(school.id);
  }}
}}

function initTabs() {{
  document.querySelectorAll('.tab-btn').forEach(btn => {{
    btn.addEventListener('click', () => {{
      if (btn.classList.contains('active')) return;
      if (btn.dataset.tab === 'page-properties') switchToProperties(currentSchool || [...SCHOOLS].sort(compareSchools)[0].id);
      else goTo(mainSchool ? '#map/' + mainSchool : '#map', mainView);
    }});
  }});
}}

// --- Page 1: Schools Map ---
function initMainMap() {{
  mainMap = L.map('main-map').setView(START_VIEW.center, START_VIEW.zoom);
  L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 18
  }}).addTo(mainMap);

  SCHOOLS.forEach(s => {{
    const color = schoolColor(s);
    const marker = L.circleMarker([s.lat, s.lon], {{
      radius: 8, fillColor: color, color: s.private ? privateOutline(s) : '#fff', weight: 2, fillOpacity: 0.9
    }});
    marker._schoolData = s;

    marker.bindPopup(`
      <div class="popup-title">${{esc(s.name)}}</div>
      <div class="popup-stat">${{s.private ? badge('Private', PRIVATE_COLOR) + ' &bull; ages ' + s.ages.join('\u2013') + ' &bull; ' : ''}}${{s.ofsted ? ofstedBadge(s) + ' &bull; ' : ''}}${{s.rank ? '#' + s.rank + ' &bull; ' : ''}}${{s.pupils ? s.pupils + ' pupils' : ''}}</div>
      <div class="popup-stat">GCSE 7-9: ${{s.gcse_pct_7_9 != null ? s.gcse_pct_7_9 + '%' : s.private ? 'not shown' : 'N/A'}}${{s.att8 != null ? ' &bull; Att8: ' + s.att8 : ''}}${{s.alevel_grade ? ' &bull; A-level: ' + esc(s.alevel_grade) + (s.alevel_trend === 'up' ? ' &#9650;' : s.alevel_trend === 'down' ? ' &#9660;' : '') : ''}}</div>
      ${{firstChoiceRate(s) != null ? '<div class="popup-stat">First choices offered: ' + firstChoiceRate(s) + '%' + (s.last_distance?.miles ? ' &bull; Last distance: ' + lastDistanceText(s.last_distance) : '') + '</div>' : ''}}
      <div class="popup-stat">${{esc(s.location)}} &bull; ${{esc(s.postcode)}}${{s.gender ? ' &bull; ' + esc(s.gender) : ''}}</div>
      ${{s.postcode ? '<a href="#" onclick="switchToProperties(\\'' + s.id + '\\');return false;" class="popup-link">View Properties &rarr;</a>' : ''}}
    `);
    // The click has already opened or closed the popup
    marker.on('click', () => {{ if (marker.isPopupOpen()) goTo('#map/' + s.id, mainView); }});
    mainMarkers[s.id] = marker;
  }});

  sizeMarkers();
  mainMap.on('zoomend', sizeMarkers);
  PHONE.addEventListener('change', sizeMarkers);

  // A fingertip often misses a dot: open the nearest one
  mainMap.on('click', e => {{
    if (!window.matchMedia('(pointer: coarse)').matches || e.originalEvent.target.closest('.leaflet-interactive')) return;
    let nearest = null, best = 24;  // pixels
    Object.values(mainMarkers).forEach(marker => {{
      if (!mainMap.hasLayer(marker)) return;
      const d = mainMap.latLngToContainerPoint(marker.getLatLng()).distanceTo(e.containerPoint);
      if (d < best) {{ best = d; nearest = marker; }}
    }});
    if (nearest) goTo('#map/' + nearest._schoolData.id, mainView);
  }});

  // University markers
  UNIVERSITIES.forEach(u => {{
    const m = L.marker([u.lat, u.lon], {{
      icon: L.divIcon({{
        className: '',
        html: '<div style="background:#7c3aed;color:#fff;width:24px;height:24px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:14px;font-weight:700;border:2px solid #fff;box-shadow:0 2px 4px rgba(0,0,0,.3);">&#x1F393;</div>',
        iconSize: [24, 24],
        iconAnchor: [12, 12]
      }})
    }}).addTo(mainMap);
    m.bindPopup(`<div class="popup-title">${{u.name}}</div><div class="popup-stat">${{u.desc}}</div>`);
  }});

}}

let markerRadius = 8;
function sizeMarkers() {{
  // Small screens cannot show thousands of full-size dots at once
  const zoom = mainMap.getZoom();
  const radius = !PHONE.matches ? 8 : zoom < 9 ? 4 : zoom < 11 ? 6 : 9;
  if (radius === markerRadius) return;
  markerRadius = radius;
  Object.values(mainMarkers).forEach(m => m.setStyle({{ radius, weight: radius < 6 ? 1 : 2 }}));
}}

function renderSidebar(visibleSchools) {{
  // Note: innerHTML usage below is safe — all school data is from our own
  // build-time JSON (not user input), and values are escaped where needed.
  const list = visibleSchools || SCHOOLS;

  // Group by location
  const byLocation = {{}};
  list.forEach(s => {{
    const loc = s.location || s.borough || 'Unknown';
    if (!byLocation[loc]) byLocation[loc] = [];
    byLocation[loc].push(s);
  }});

  // Sort locations by their best school
  Object.values(byLocation).forEach(schools => schools.sort(compareSchools));
  const locKeys = Object.keys(byLocation).sort((a, b) => compareSchools(byLocation[a][0], byLocation[b][0]));

  const container = document.getElementById('school-list');
  let html = '';
  locKeys.forEach(loc => {{
    const schools = byLocation[loc];
    html += `<div class="borough-group" data-borough="${{esc(loc)}}">`;
    html += `<div class="borough-title">${{esc(loc)}} (${{schools.length}})</div>`;
    schools.forEach(s => {{
      html += `<div class="school-item" data-id="${{s.id}}">
        ${{rankBadge(s)}}
        <div class="school-info">
          <div class="school-name">${{esc(s.name)}}</div>
          <div class="school-meta">${{s.private ? badge('Private', PRIVATE_COLOR) + ' ages ' + s.ages.join('\u2013') + ' ' : ''}}${{s.ofsted ? ofstedBadge(s) + ' ' : ''}}${{s.alevel_grade ? 'A-lev: ' + esc(s.alevel_grade) + (s.alevel_trend === 'up' ? ' &#9650;' : s.alevel_trend === 'down' ? ' &#9660;' : '') : ''}}</div>
        </div>
      </div>`;
    }});
    html += `</div>`;
  }});
  container.innerHTML = html || '<div class="no-results">No matching schools. Pan the map or change the search and filters.</div>';

  // Click to pan
  container.querySelectorAll('.school-item').forEach(el => {{
    el.addEventListener('click', () => panToSchool(el.dataset.id));
  }});
}}

function initSearchFilter() {{
  const search = document.getElementById('school-search');
  // Showing or hiding the list is not a new step for the Back button
  const switchList = open => {{ setListOpen(open); history.replaceState({{ ...history.state, list: open }}, ''); }};
  search.addEventListener('focus', () => setFiltersOpen(false));
  search.addEventListener('input', () => {{
    updateSidebarFromMap();
    if (PHONE.matches && search.value.trim() && !listOpen) switchList(true);
    document.getElementById('list-panel').scrollTop = 0;
  }});
  search.addEventListener('keydown', e => {{ if (e.key === 'Enter') search.blur(); }});  // hides the phone keyboard
  document.getElementById('view-toggle').addEventListener('click', () => {{ setFiltersOpen(false); switchList(!listOpen); }});
  document.getElementById('open-filters').addEventListener('click', function() {{ setFiltersOpen(this.getAttribute('aria-expanded') !== 'true'); }});
  document.getElementById('close-filters').addEventListener('click', () => setFiltersOpen(false));
}}

function applyFilters(schools) {{
  const sector = document.getElementById('filter-sector').value;
  const aboveAverage = document.getElementById('filter-progress').checked;
  const ofsted = document.getElementById('filter-ofsted').value;
  const admitsBoys = document.getElementById('filter-boys').checked;
  const admitsGirls = document.getElementById('filter-girls').checked;
  const admissions = document.getElementById('filter-admissions').value;
  const gcseMin = parseInt(document.getElementById('filter-gcse').value) || 0;

  return schools.filter(s => {{
    if (sector && (sector === 'state') === !!s.private) return false;
    if (sector === 'unscored' && hasScore(s)) return false;
    if (aboveAverage && !/^(Well a|A)bove average$/.test(s.progress_band || '')) return false;
    if (ofsted && !matchesOfsted(s, ofsted)) return false;
    // Gender: Mixed admits both, Boys/Girls are single-gender
    const isBoys = s.gender === 'Boys' || s.gender === 'Mixed';
    const isGirls = s.gender === 'Girls' || s.gender === 'Mixed';
    if (!admitsBoys && !admitsGirls) return false;
    if (!admitsBoys && !isGirls) return false;
    if (!admitsGirls && !isBoys) return false;
    if (admissions && s.admissions !== admissions) return false;
    if (gcseMin > 0 && (s.gcse_pct_7_9 == null || s.gcse_pct_7_9 < gcseMin)) return false;
    return true;
  }});
}}

function updateMapMarkers() {{
  const filtered = new Set(applyFilters(SCHOOLS).map(s => s.id));
  Object.entries(mainMarkers).forEach(([id, marker]) => {{
    if (filtered.has(id)) {{
      if (!mainMap.hasLayer(marker)) mainMap.addLayer(marker);
    }} else {{
      if (mainMap.hasLayer(marker)) mainMap.removeLayer(marker);
    }}
  }});
}}

function updateSidebarFromMap() {{
  // A search covers every school; without one, list the schools in view
  const query = document.getElementById('school-search').value.trim().toLowerCase();
  const bounds = mainMap.getBounds();
  const visible = SCHOOLS.filter(s => query ? s.name.toLowerCase().includes(query) : bounds.contains([s.lat, s.lon]));
  const filtered = applyFilters(visible);
  renderSidebar(filtered);
  const count = filtered.length.toLocaleString('en-GB') + (filtered.length === 1 ? ' school' : ' schools');
  document.getElementById('list-summary').textContent = count + (query ? ' matching your search' : ' in the map area');
}}

function panToSchool(id) {{
  goTo('#map/' + id);
}}

function showMainTransit(id) {{
  // Clear previous transit overlay
  mainTransitMarkers.forEach(m => mainMap.removeLayer(m));
  mainTransitMarkers = [];
  if (mainLineLayer) {{ mainMap.removeLayer(mainLineLayer); mainLineLayer = null; }}

  const school = SCHOOLS.find(s => s.id === id);
  if (!school) return;

  // Find nearby line IDs
  const nearbyLineIds = new Set();
  STATIONS.forEach(st => {{
    const d = haversineMiles(school.lat, school.lon, st.lat, st.lon);
    if (d <= 1.5) {{
      (st.lines || []).forEach(lid => nearbyLineIds.add(lid));
    }}
  }});

  // Draw lines
  if (LINES.features && LINES.features.length > 0) {{
    const filtered = {{
      type: 'FeatureCollection',
      features: LINES.features.filter(f => nearbyLineIds.has(f.properties.id))
    }};
    mainLineLayer = L.geoJSON(filtered, {{
      style: function(feature) {{
        return {{ color: feature.properties.color || '#888', weight: 3, opacity: 0.6 }};
      }}
    }}).addTo(mainMap);
    mainLineLayer.bringToBack();
  }}

  // Draw station markers
  STATIONS.forEach(st => {{
    const d = haversineMiles(school.lat, school.lon, st.lat, st.lon);
    if (d <= 1.5) {{
      const modes = st.modes || [];
      const lines = st.lines || [];
      const m = L.marker([st.lat, st.lon], {{ icon: stationIcon(modes, lines) }}).addTo(mainMap);
      const modeStr = modes.join(', ');
      const lineStr = lines.join(', ');
      m.bindPopup(`<b>${{esc(st.name)}}</b><br>Mode: ${{esc(modeStr)}}<br>Lines: ${{esc(lineStr)}}<br>${{d.toFixed(2)}} mi from school`);
      mainTransitMarkers.push(m);
    }}
  }});
}}

// --- Page 2: Properties ---
function pickerLabel(s) {{
  return s.name + ' (' + s.location + ')';
}}

function schoolSummary(s) {{
  return [
    s.private ? badge('Private', PRIVATE_COLOR) + ' ages ' + s.ages.join(' to ') : s.rank ? 'Rank #' + s.rank : '',
    s.ofsted ? ofstedBadge(s) : '',
    s.gcse_pct_7_9 != null ? 'GCSE 7-9: <b>' + s.gcse_pct_7_9 + '%</b>' : '',
    s.alevel_grade ? 'A-level: <b>' + esc(s.alevel_grade) + '</b>' : '',
    s.last_distance?.miles ? 'Last distance: <b>' + lastDistanceText(s.last_distance) + '</b>' : '',
    s.gender ? esc(s.gender) : ''
  ].filter(Boolean).join(' &bull; ');
}}

function initSchoolPicker() {{
  const MAX_OPTIONS = 30;
  const input = document.getElementById('school-picker');
  const list = document.getElementById('picker-list');
  const sorted = [...SCHOOLS].sort(compareSchools);
  const simplify = text => text.toLowerCase().replace(/['’.]/g, '');  // so "st pauls" finds "St Paul's"
  const searchText = new Map(sorted.map(s => [s.id, simplify([s.name, s.location, s.postcode].join(' '))]));
  let active = -1;

  const options = () => [...list.querySelectorAll('.picker-option')];
  function close() {{
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
  }}
  function setActive(i) {{
    active = i;
    options().forEach((o, n) => o.setAttribute('aria-selected', n === i));
    const option = options()[i];
    if (option) {{ option.scrollIntoView({{ block: 'nearest' }}); input.setAttribute('aria-activedescendant', option.id); }}
  }}
  function show(query) {{
    const words = simplify(query).split(/\\s+/).filter(Boolean);
    const nameStarts = s => simplify(s.name).startsWith(words.join(' '));
    const found = sorted.filter(s => words.every(w => searchText.get(s.id).includes(w)));
    const closeness = s => simplify(s.name) === words.join(' ') ? 0 : nameStarts(s) ? 1 : 2;
    if (words.length) found.sort((a, b) => closeness(a) - closeness(b));
    list.innerHTML = found.slice(0, MAX_OPTIONS).map(s => `<div class="picker-option" role="option" id="pick-${{s.id}}" data-id="${{s.id}}" aria-selected="false">${{esc(s.name)}}<small>${{s.private ? 'Private' : s.rank ? '#' + s.rank : 'Unranked'}} &bull; ${{esc(s.location)}} &bull; ${{esc(s.postcode)}}</small></div>`).join('')
      + (found.length > MAX_OPTIONS ? '<div class="data-note">Type more to narrow ' + found.length.toLocaleString('en-GB') + ' schools</div>' : '')
      || '<div class="data-note">No matching schools</div>';
    list.hidden = false;
    list.scrollTop = 0;
    input.setAttribute('aria-expanded', 'true');
    active = -1;
  }}
  function pick(id) {{
    close();
    input.blur();
    switchToProperties(id);
  }}

  input.addEventListener('focus', () => {{ input.select(); show(''); }});
  input.addEventListener('input', () => show(input.value));
  input.addEventListener('blur', () => {{
    close();
    const school = findSchool(currentSchool);
    if (school) input.value = pickerLabel(school);  // drop an unfinished search
  }});
  input.addEventListener('keydown', e => {{
    const n = options().length;
    if (e.key === 'ArrowDown' && n) {{ e.preventDefault(); setActive((active + 1) % n); }}
    else if (e.key === 'ArrowUp' && n) {{ e.preventDefault(); setActive((active - 1 + n) % n); }}
    else if (e.key === 'Enter' && n && !list.hidden) pick(options()[Math.max(active, 0)].dataset.id);
    else if (e.key === 'Escape') input.blur();
  }});
  list.addEventListener('mousedown', e => e.preventDefault());  // keep focus until the click lands
  list.addEventListener('click', e => {{
    const option = e.target.closest('.picker-option');
    if (option) pick(option.dataset.id);
  }});
}}

function initPropsPage() {{
  initSchoolPicker();

  // Phone buttons: open one panel at a time
  const panel = document.querySelector('.props-panel');
  const buttons = [...document.querySelectorAll('[data-panel]')];
  buttons.forEach(btn => btn.addEventListener('click', () => {{
    const open = btn.getAttribute('aria-expanded') !== 'true';
    buttons.forEach(b => {{
      const show = b === btn && open;
      b.setAttribute('aria-expanded', show);
      panel.classList.toggle(b.dataset.panel, show);
    }});
  }}));

  // Filter listeners
  ['filter-min-price','filter-max-price','filter-beds','filter-type','sort-by'].forEach(id => {{
    document.getElementById(id).addEventListener('change', () => {{
      if (currentSchool) {{ renderSchoolProperties(currentSchool); }}
    }});
  }});
}}

function initPropsMap() {{
  propsMap = L.map('props-map').setView([51.509, -0.118], 13);
  L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 18
  }}).addTo(propsMap);
}}

function switchToProperties(id) {{
  goTo('#' + id);
}}

function applyPropertyFilters(props, propType) {{
  return props.filter(p => {{
    if (propType === 'Flat') return FLAT_TYPES.includes(p.property_type);
    if (propType && p.property_type !== propType) return false;
    return true;
  }});
}}

async function renderSchoolProperties(id) {{
  const school = SCHOOLS.find(s => s.id === id);
  if (!school) return;
  currentSchool = id;
  loadedSchool = null;
  const token = ++renderToken;

  // Ensure map exists
  if (!propsMap) initPropsMap();

  document.getElementById('school-summary').innerHTML = schoolSummary(school);

  // School detail card
  const card = document.getElementById('school-detail-card');
  card.innerHTML = `<div class="school-card">
    <h3>${{esc(school.name)}}</h3>
    ${{school.private ? privateDetails(school) : ofstedDetails(school)}}
    ${{gcseDetails(school)}}
    ${{school.engmath_97 != null ? stat('English &amp; maths 7+', school.engmath_97 + '%', gcseNote()) : ''}}
    ${{school.att8 != null ? stat('Attainment 8', school.att8, gcseNote()) : ''}}
    ${{school.p8 != null ? stat('Progress 8', signed(school.p8), '(' + SOURCES.progress8_year + ')') + '<div class="stat-detail">Likely range ' + signed(school.p8_low) + ' to ' + signed(school.p8_high) + '; 0 is average</div>' : ''}}
    ${{sixthFormDetails(school)}}
    ${{admissionsDetails(school)}}
    <div class="stat"><span class="stat-label">Location</span><span class="stat-value">${{esc(school.location)}}</span></div>
    <div class="stat"><span class="stat-label">Postcode</span><span class="stat-value">${{esc(school.postcode)}}</span></div>
    <div class="stat"><span class="stat-label">Pupils</span><span class="stat-value">${{school.pupils || 'N/A'}}</span></div>
    <div class="stat"><span class="stat-label">Type</span><span class="stat-value">${{esc(school.type || 'N/A')}}</span></div>
    <div class="stat"><span class="stat-label">Gender</span><span class="stat-value">${{esc(school.gender || 'N/A')}}</span></div>
    ${{school.religion ? '<div class="stat"><span class="stat-label">Religion</span><span class="stat-value">' + esc(school.religion) + '</span></div>' : ''}}
    ${{school.postcode ? '<a href="https://www.rightmove.co.uk/property-for-sale/search.html?searchLocation=' + encodeURIComponent(school.postcode) + '&' + new URLSearchParams({{ radius: '0.5', ...searchFilters() }}) + '" target="_blank" rel="noopener" style="display:block;margin-top:8px;text-align:center;color:#38bdf8;font-size:13px;">View all on Rightmove &rarr;</a>' : ''}}
  </div>`;

  // Move the map to the school now; listings are added when they arrive
  propsMarkers.forEach(m => propsMap.removeLayer(m));
  propsMarkers = [];

  const schoolMarker = L.marker([school.lat, school.lon], {{
    icon: L.divIcon({{
      className: '',
      html: '<div style="background:#dc2626;color:#fff;padding:2px 8px;border-radius:4px;font-size:11px;font-weight:700;white-space:nowrap;border:2px solid #fff;box-shadow:0 2px 4px rgba(0,0,0,.3);">' + esc(school.name.split(' ').slice(0,3).join(' ')) + '</div>',
      iconSize: null,  // size to the label instead of Leaflet's 12px default
      iconAnchor: [40, 20]
    }})
  }}).addTo(propsMap);
  propsMarkers.push(schoolMarker);

  // Last distance offered: one circle, or the smallest and largest where it varies by ability band
  const lastMiles = school.last_distance?.miles;
  if (lastMiles) {{
    new Set([Math.min(...lastMiles), Math.max(...lastMiles)]).forEach(miles => {{
      const circle = L.circle([school.lat, school.lon], {{
        radius: miles * 1609.344, color: '#dc2626', weight: 2, dashArray: '6 6', fillOpacity: 0.04, interactive: false
      }}).addTo(propsMap);
      propsMarkers.push(circle);
    }});
  }}

  // Add transport lines (filtered to lines with at least one station within 1.5mi)
  if (propsLineLayer) {{
    propsMap.removeLayer(propsLineLayer);
    propsLineLayer = null;
  }}
  const nearbyLineIds = new Set();
  STATIONS.forEach(st => {{
    const d = haversineMiles(school.lat, school.lon, st.lat, st.lon);
    if (d <= 1.5) {{
      (st.lines || []).forEach(lid => nearbyLineIds.add(lid));
    }}
  }});
  if (LINES.features && LINES.features.length > 0) {{
    const filtered = {{
      type: 'FeatureCollection',
      features: LINES.features.filter(f => nearbyLineIds.has(f.properties.id))
    }};
    propsLineLayer = L.geoJSON(filtered, {{
      style: function(feature) {{
        return {{
          color: feature.properties.color || '#888',
          weight: 3,
          opacity: 0.6
        }};
      }}
    }}).addTo(propsMap);
    // Ensure lines render behind markers
    propsLineLayer.bringToBack();
  }}

  // Add nearby stations (within ~1.5 miles) with mode-colored markers
  STATIONS.forEach(st => {{
    const d = haversineMiles(school.lat, school.lon, st.lat, st.lon);
    if (d <= 1.5) {{
      const modes = st.modes || [];
      const lines = st.lines || [];
      const m = L.marker([st.lat, st.lon], {{ icon: stationIcon(modes, lines) }}).addTo(propsMap);
      const modeStr = modes.join(', ');
      const lineStr = lines.join(', ');
      m.bindPopup(`<b>${{esc(st.name)}}</b><br>Mode: ${{esc(modeStr)}}<br>Lines: ${{esc(lineStr)}}<br>${{d.toFixed(2)}} mi from school`);
      propsMarkers.push(m);
    }}
  }});

  // Nearby university markers (within 3 miles)
  UNIVERSITIES.forEach(u => {{
    const d = haversineMiles(school.lat, school.lon, u.lat, u.lon);
    if (d <= 3) {{
      const m = L.marker([u.lat, u.lon], {{
        icon: L.divIcon({{
          className: '',
          html: '<div style="background:#7c3aed;color:#fff;width:24px;height:24px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:14px;font-weight:700;border:2px solid #fff;box-shadow:0 2px 4px rgba(0,0,0,.3);">&#x1F393;</div>',
          iconSize: [24, 24],
          iconAnchor: [12, 12]
        }})
      }}).addTo(propsMap);
      m.bindPopup(`<b>${{u.name}}</b><br>${{u.desc}}<br>${{d.toFixed(2)}} mi from school`);
      propsMarkers.push(m);
    }}
  }});

  propsMap.setView([school.lat, school.lon], 14);

  // Show loading state
  document.getElementById('result-count').textContent = 'Fetching from Rightmove...';
  document.getElementById('props-list').innerHTML = '<div class="no-results">Fetching from Rightmove...</div>';

  let rawProps;
  try {{
    rawProps = await fetchProperties(school);
  }} catch (err) {{
    if (token !== renderToken) return;
    console.error('Failed to fetch properties:', err);
    document.getElementById('result-count').textContent = 'Error fetching properties';
    document.getElementById('props-list').innerHTML = '<div class="no-results">Failed to load properties. ' + esc(err.message) + '</div>';
    return;
  }}

  if (token !== renderToken) return;  // another school or filter was chosen meanwhile
  loadedSchool = id;

  // Get and filter properties
  let props = rawProps
    .filter(p => p.latitude != null && p.longitude != null)
    .map(p => ({{
      ...p,
      distance: haversineMiles(school.lat, school.lon, p.latitude, p.longitude)
    }}));
  props = applyPropertyFilters(props, document.getElementById('filter-type').value);
  const sortBy = document.getElementById('sort-by').value;
  if (sortBy === 'price-asc') props.sort((a, b) => (a.price || 0) - (b.price || 0));
  else if (sortBy === 'price-desc') props.sort((a, b) => (b.price || 0) - (a.price || 0));
  else if (sortBy === 'date-desc') props.sort((a, b) => (b.firstVisibleDate || '').localeCompare(a.firstVisibleDate || ''));
  else if (sortBy === 'date-asc') props.sort((a, b) => (a.firstVisibleDate || '').localeCompare(b.firstVisibleDate || ''));
  else if (sortBy === 'beds-desc') props.sort((a, b) => (b.bedrooms || 0) - (a.bedrooms || 0));
  else props.sort((a, b) => a.distance - b.distance);

  document.getElementById('result-count').textContent = `${{props.length}} properties found`
    + (rawProps.limitedTo ? `. Only the newest ${{MAX_PER_RADIUS}} of ${{rawProps.limitedTo.total}} within ${{rawProps.limitedTo.radius}} mi were checked; narrow the price or bedrooms to see others.` : '');

  const bounds = L.latLngBounds([[school.lat, school.lon]]);
  const propMarkersByIdx = [];
  props.forEach((p, idx) => {{
    const m = L.circleMarker([p.latitude, p.longitude], {{
      radius: 6, fillColor: '#2563eb', color: '#fff', weight: 1.5, fillOpacity: 0.8
    }}).addTo(propsMap);
    const popupImg = p.image_url ? `<img src="${{esc(p.image_url)}}" style="width:100%;max-width:200px;border-radius:4px;margin-bottom:6px;" loading="lazy">` : '';
    m.bindPopup(`${{popupImg}}<b>${{esc(p.price_display || 'Price on request')}}</b><br>${{esc(p.address.replace(/\\n/g, ', '))}}<br>${{p.bedrooms ?? '?'}} bed &bull; ${{esc(p.property_type || 'Property')}}<br><a href="${{p.url}}" target="_blank" rel="noopener" style="color:#38bdf8;">View on Rightmove &rarr;</a>`);
    propsMarkers.push(m);
    propMarkersByIdx[idx] = m;
    bounds.extend([p.latitude, p.longitude]);
  }});

  if (props.length > 0) propsMap.fitBounds(bounds.pad(0.1));

  // Render property cards
  const list = document.getElementById('props-list');
  if (props.length === 0) {{
    list.innerHTML = '<div class="no-results">No properties match the current filters.</div>';
    return;
  }}

  list.innerHTML = props.map((p, idx) => `
    <div class="prop-card" data-idx="${{idx}}">
      ${{p.image_url ? '<img class="prop-thumb" src="' + esc(p.image_url) + '" loading="lazy" alt="">' : ''}}
      <div class="prop-body">
        <span class="prop-price">${{esc(p.price_display || 'Price on request')}}</span>
        <span class="prop-distance">${{p.distance.toFixed(2)}} mi</span>
        <div class="prop-address">${{esc(p.address.replace(/\\n/g, ', '))}}</div>
        <div class="prop-details">
          <span>${{p.bedrooms ?? '?'}} bed</span>
          <span>${{p.bathrooms ?? '?'}} bath</span>
          <span>${{esc(p.property_type || 'Property')}}</span>
          ${{p.firstVisibleDate ? '<span>Listed ' + new Date(p.firstVisibleDate).toLocaleDateString('en-GB', {{day:'numeric',month:'short',year:'numeric'}}) + '</span>' : ''}}
        </div>
        ${{p.summary ? '<div class="prop-summary">' + esc(p.summary.slice(0, 150)) + (p.summary.length > 150 ? '...' : '') + '</div>' : ''}}
        <a class="prop-link" href="${{p.url}}" target="_blank" rel="noopener">View on Rightmove &rarr;</a>
      </div>
    </div>
  `).join('');
  list.scrollTop = 0;

  // Hover on card → highlight marker and open popup
  list.querySelectorAll('.prop-card[data-idx]').forEach(card => {{
    card.addEventListener('mouseenter', () => {{
      const m = propMarkersByIdx[parseInt(card.dataset.idx)];
      if (m) {{ m.setStyle({{ radius: 10, fillColor: '#f59e0b' }}); m.openPopup(); }}
    }});
    card.addEventListener('mouseleave', () => {{
      const m = propMarkersByIdx[parseInt(card.dataset.idx)];
      if (m) {{ m.setStyle({{ radius: 6, fillColor: '#2563eb' }}); m.closePopup(); }}
    }});
  }});
}}

// --- Init ---
document.addEventListener('DOMContentLoaded', () => {{
  initTabs();
  initMainMap();
  initSearchFilter();
  mainMap.on('moveend', () => {{ saveMapView(); updateSidebarFromMap(); }});

  // Filter controls — update both map markers and sidebar
  const resetButton = document.getElementById('reset-filters');
  function onFilterChange() {{
    const filters = readMapFilters();
    remember('mapFilters', filters);
    document.getElementById('filter-gcse-val').textContent = filters['filter-gcse'] + '%';
    const changed = MAP_FILTERS.filter(id => filters[id] !== DEFAULT_FILTERS[id]).length;
    resetButton.hidden = !changed;
    const filtersButton = document.getElementById('open-filters');
    filtersButton.textContent = changed ? 'Filters (' + changed + ')' : 'Filters';
    filtersButton.classList.toggle('filters-on', changed > 0);
    updateMapMarkers();
    document.getElementById('close-filters').textContent = 'Done (' + applyFilters(SCHOOLS).length.toLocaleString('en-GB') + ' schools match)';
    updateSidebarFromMap();
  }}
  MAP_FILTERS.forEach(id => {{
    document.getElementById(id).addEventListener(id === 'filter-gcse' ? 'input' : 'change', onFilterChange);
  }});
  resetButton.addEventListener('click', () => {{ setMapFilters(DEFAULT_FILTERS); onFilterChange(); }});
  setMapFilters(DEFAULT_FILTERS);  // some browsers refill form fields on reload
  setMapFilters(recall('mapFilters'));
  onFilterChange();

  document.getElementById('data-note').innerHTML =
    `GCSE results: ${{SOURCES.gcse_year}}${{SOURCES.gcse_provisional ? ' (provisional)' : ''}}. Progress 8: ${{SOURCES.progress8_year}}, the last year published. `
    + `Ofsted: as at ${{SOURCES.ofsted_as_at}}. Admissions: September ${{SOURCES.admissions_year}} entry. `
    + 'Last distances come from 13 London boroughs. They change every year and do not guarantee a place. '
    + 'Private schools are blue, darker for better sixth-form results. An orange outline means the shade is based on GCSEs instead, and white means no comparable results are published. They are not ranked. The Ofsted, GCSE and progress filters hide schools without that figure. Schools with under 50 pupils are left out.';

  initPropsPage();
  window.addEventListener('popstate', showAddress);
  showAddress();
}});
</script>
</body>
</html>"""


if __name__ == "__main__":
    main()
