# Polling Station Geocoder Plan

## Overview

Build a Python script that geocodes 1724 polling stations using Google Places Text Search, using Goa assembly constituency polygons (GeoJSON) to validate and disambiguate results, and writes coordinates + confidence levels back to the CSV.

## Data Overview

- [`polling_station.csv`](polling_station.csv): 1724 rows, columns: `PC_AC_Part`, `Parliamentary Constituency Name`, `Assembly Constitutency Name`, `Polling Station Name`, `Latitude Coordinate`, `Longitude Coordinate`, `Coordinate Accuracy`
- [`GOA_ASSEMBLY.geojson`](GOA_ASSEMBLY.geojson): 40 polygon features, key property: `AC_NAME`
- 3 name mismatches to resolve — canonical spellings used throughout are **Canacona**, **Pernem**, **Shiroda**:
  - CSV `Cancona` → canonical `Canacona` (CSV typo; GeoJSON also says `Canacona`)
  - GeoJSON `Pernem (SC)` → canonical `Pernem` (strip the SC suffix; CSV already says `Pernem`)
  - GeoJSON `Siroda` → canonical `Shiroda` (GeoJSON typo; CSV already says `Shiroda`)

## Script: `scripts/geocode_polling_stations.py`

### Dependencies

- `googlemaps` — Google Places Text Search API
- `shapely` — point-in-polygon checks
- `pandas` — CSV I/O
- `tqdm` — progress bar
- `python-dotenv` — API key from `.env`

### Algorithm

```
Step 1: Load GeoJSON → dict: constituency_name → shapely.Polygon
Step 2: Load CSV into DataFrame
Step 3: Deduplicate: group by (constituency, station_name) → 1724 rows → 1260 unique API calls
Step 4: For each unique pair:
    - Build query: "{station_name}, {constituency}, Goa, India"
    - Call Google Places Text Search → get top 5 candidate results
    - For each candidate, check if coords fall inside constituency polygon (shapely)
    - Count how many candidates are inside the polygon
Step 5: Assign confidence:
    - "high"   → exactly 1 candidate inside polygon
    - "medium" → multiple candidates inside polygon (use top-ranked, flag for review)
    - "low"    → 0 inside polygon, but ≥1 inside any other Goa polygon (use closest to centroid)
    - "manual" → no candidate inside any Goa polygon at all
Step 6: Propagate result to all CSV rows sharing that (constituency, station_name) pair
Step 7: Write updated CSV + JSON audit log
```

### Confidence Logic Detail

- **high** — reliable auto-fill (~est. 60-70% of stations given enriched queries)
- **medium** — human needs to pick the right result from the audit log
- **low** — likely boundary-edge schools or slight name errors; small manual set
- **manual** — truly ambiguous (e.g., just "G.P.S." with no locality hint)

### Outputs

- `polling_station_geocoded.csv` — updated CSV with lat/lon/confidence filled in
- `geocoding_audit.json` — full log of all API responses per unique station pair, for manual review of medium/low/manual cases

### Rate Limiting & Cost

- Add 0.1s delay between API calls to respect Google's QPS limit
- Google Places Text Search: ~$0.032/call × 1260 calls ≈ **$40** total
- Alternative: use Geocoding API ($0.005/call ≈ $6.30) — returns only 1 result, less useful for disambiguation; Text Search recommended for this use case
- Run on one constituency first as a dry run to validate before full batch

### Key Design Decisions

- Enriched query (`station_name + constituency + "Goa, India"`) is the primary disambiguation tool — `"Government Primary School, Mandrem, Goa, India"` is far more targeted than `"Government Primary School"`
- Boundary polygon check is the secondary filter — not Google's "exactness" score
- Deduplication: rows sharing the same (constituency, station_name) are the same physical building (different voting booths); they share one API call and one coordinate
- Audit log preserves all raw API responses so medium/low/manual cases can be reviewed without re-calling the API

## Implementation Tasks

1. Install dependencies (`googlemaps`, `shapely`, `pandas`, `tqdm`, `python-dotenv`) and create `requirements.txt`
2. Write `scripts/geocode_polling_stations.py`
3. Dry run on a single constituency (e.g. Mandrem, ~30 unique stations) to validate accuracy and cost
4. Full batch run (1260 unique pairs) → `polling_station_geocoded.csv` + `geocoding_audit.json`
