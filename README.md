# Goa Polling Station Geocoder

A Python toolkit that geocodes all 1,724 Goa polling stations using the Google Places Text Search API, validates each result against official assembly constituency boundary polygons, and writes coordinates and confidence levels back to the source CSV.

## What This Repo Does

The input data (`polling_station.csv`) contains 1,724 polling station records across 40 Goa assembly constituencies, but latitude/longitude fields are mostly empty. This project fills them in automatically:

1. Each unique `(constituency, station_name)` pair is queried against Google Places Text Search.
2. Up to 5 candidate results are returned and checked against the constituency's GeoJSON polygon using a point-in-polygon test.
3. A confidence level is assigned based on how many candidates fall inside the correct polygon.
4. Results are written back to `polling_station_geocoded.csv` alongside a full audit log (`geocoding_audit.json`) for manual review of ambiguous cases.

## Confidence Levels

| Level | Meaning |
|--------|---------|
| `high` | Exactly 1 candidate inside the correct constituency polygon |
| `medium` | Multiple candidates inside the polygon; top-ranked result used — review recommended |
| `low` | No candidate inside the correct polygon, but at least one is inside another Goa constituency; closest to centroid is used |
| `manual` | No candidate falls inside any Goa polygon — requires manual geocoding |

## Repository Structure

```
polling_stations/
├── scripts/
│   ├── geocode_polling_stations.py       # Main geocoding script
│   ├── assembly_polygon_coverage.py      # Validates CSV constituency names against GeoJSON
│   └── unique_assembly_constituencies.py # Extracts unique constituency names from the CSV
├── polling_station.csv                   # Source data (1,724 rows)
├── polling_station_geocoded.csv          # Output: CSV with lat/lon/confidence filled in
├── geocoding_audit.json                  # Full API response log per unique station pair
├── GOA_ASSEMBLY.geojson                  # 40 Goa assembly constituency boundary polygons
├── assembly_polygon_status.csv           # Coverage report: which constituencies have polygons
├── unique_assembly_constituencies.txt    # Sorted list of unique constituency names from CSV
├── requirements.txt
├── .env.example
└── GEOCODING_PLAN.md                     # Design notes and algorithm details
```

## Setup

**1. Clone and create a virtual environment**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

**2. Install dependencies**

```bash
pip install -r requirements.txt
```

**3. Configure your API key**

Copy `.env.example` to `.env` and add your Google Maps API key:

```bash
cp .env.example .env
# then edit .env and set GOOGLE_MAPS_API_KEY=<your key>
```

A Google Cloud project with the **Places API** enabled is required. See [Google Maps Platform](https://developers.google.com/maps/documentation/places/web-service/overview).

## Usage

### Dry run — single constituency (no cost, validates setup)

```bash
python3 scripts/geocode_polling_stations.py --constituency Mandrem
```

### Full batch run (~1,260 unique API calls, ~$40)

```bash
python3 scripts/geocode_polling_stations.py
```

### Resume an interrupted run

```bash
python3 scripts/geocode_polling_stations.py --resume
```

The `--resume` flag skips pairs already present in `geocoding_audit.json` and retries any that previously failed with an API error.

## Helper Scripts

**`scripts/unique_assembly_constituencies.py`** — Extracts and deduplicates all constituency names from `polling_station.csv` into `unique_assembly_constituencies.txt`. Run this if the source CSV changes.

```bash
python3 scripts/unique_assembly_constituencies.py
```

**`scripts/assembly_polygon_coverage.py`** — Cross-checks the constituency names from the text file against the GeoJSON `AC_NAME` fields and writes `assembly_polygon_status.csv`, indicating which constituencies have a matching polygon.

```bash
python3 scripts/assembly_polygon_coverage.py
```

## Data Notes

Three constituency name mismatches exist between the CSV and GeoJSON sources; these are normalised automatically by the geocoding script:

| Source | Raw Name | Canonical Name |
|--------|----------|----------------|
| CSV | `Cancona` | `Canacona` (typo in CSV) |
| GeoJSON | `Pernem (SC)` | `Pernem` (SC suffix stripped) |
| GeoJSON | `Siroda` | `Shiroda` (typo in GeoJSON) |
