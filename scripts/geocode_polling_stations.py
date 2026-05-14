"""
Geocode Goa polling stations using Google Places Text Search.

Usage:
    # Dry run on a single constituency (no API calls, uses cached results if available)
    python3 scripts/geocode_polling_stations.py --constituency Mandrem

    # Full batch run
    python3 scripts/geocode_polling_stations.py

    # Resume a partial run (skips already-cached pairs)
    python3 scripts/geocode_polling_stations.py --resume

Requires:
    GOOGLE_MAPS_API_KEY in .env file at the project root.

Outputs:
    polling_station_geocoded.csv  — CSV with lat/lon/confidence filled in
    geocoding_audit.json          — full API response log for review
"""

import argparse
import json
import os
import time
from pathlib import Path

import googlemaps
import pandas as pd
from dotenv import load_dotenv
from shapely.geometry import Point, shape
from tqdm import tqdm

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
CSV_IN = ROOT / "polling_station.csv"
CSV_OUT = ROOT / "polling_station_geocoded.csv"
GEOJSON_PATH = ROOT / "GOA_ASSEMBLY.geojson"
AUDIT_PATH = ROOT / "geocoding_audit.json"

# ---------------------------------------------------------------------------
# Constituency name normalisations
# ---------------------------------------------------------------------------
# Maps CSV assembly constituency name → canonical name used in this script.
CSV_NAME_FIX = {
    "Cancona": "Canacona",
}

# Maps GeoJSON AC_NAME → canonical name.
GEOJSON_NAME_FIX = {
    "Pernem (SC)": "Pernem",
    "Siroda": "Shiroda",
}

# ---------------------------------------------------------------------------
# API config
# ---------------------------------------------------------------------------
PLACES_SEARCH_DELAY = 0.15   # seconds between calls (stay under 10 QPS)
MAX_CANDIDATES = 5           # number of Places results to retrieve per query


# ---------------------------------------------------------------------------
# Load GeoJSON boundaries
# ---------------------------------------------------------------------------
def load_boundaries(geojson_path: Path) -> dict:
    """Return dict: canonical_constituency_name → shapely Polygon/MultiPolygon."""
    with open(geojson_path) as f:
        gj = json.load(f)
    boundaries = {}
    for feature in gj["features"]:
        raw_name = feature["properties"]["AC_NAME"].strip()
        name = GEOJSON_NAME_FIX.get(raw_name, raw_name)
        boundaries[name] = shape(feature["geometry"])
    return boundaries


# ---------------------------------------------------------------------------
# Load and clean CSV
# ---------------------------------------------------------------------------
def load_csv(csv_path: Path) -> pd.DataFrame:
    """Load the polling station CSV, normalise constituency names."""
    df = pd.read_csv(csv_path, header=0, skiprows=[1])
    df.columns = [c.strip() for c in df.columns]

    # Keep only the columns we need; rename for convenience
    df = df.rename(columns={
        "Assembly Constitutency Name": "constituency",
        "Polling Station Name": "station_name",
        "Latitude Coordinate": "latitude",
        "Longitude Coordinate": "longitude",
        "Coordinate Accuracy\n(high / medium / low)": "confidence",
    })

    # Normalise constituency names
    df["constituency"] = df["constituency"].str.strip()
    df["constituency"] = df["constituency"].replace(CSV_NAME_FIX)
    df["station_name"] = df["station_name"].str.strip()

    return df


# ---------------------------------------------------------------------------
# Point-in-polygon helpers
# ---------------------------------------------------------------------------
def find_containing_constituencies(lat: float, lon: float, boundaries: dict) -> list:
    """Return list of constituency names whose polygon contains (lat, lon)."""
    pt = Point(lon, lat)   # shapely uses (x=lon, y=lat)
    return [name for name, poly in boundaries.items() if poly.contains(pt)]


def distance_to_centroid(lat: float, lon: float, poly) -> float:
    """Euclidean distance from point to polygon centroid (in degrees, good enough for filtering)."""
    c = poly.centroid
    return ((lon - c.x) ** 2 + (lat - c.y) ** 2) ** 0.5


# ---------------------------------------------------------------------------
# Geocode a single (constituency, station_name) pair
# ---------------------------------------------------------------------------
def geocode_pair(
    gmaps: googlemaps.Client,
    station_name: str,
    constituency: str,
    boundaries: dict,
) -> dict:
    """
    Call Google Places Text Search, filter by constituency polygon, assign confidence.

    Returns a result dict:
        {
            "query": str,
            "candidates": [...],   # raw Places results
            "latitude": float | None,
            "longitude": float | None,
            "confidence": "high" | "medium" | "low" | "manual",
            "note": str,
        }
    """
    query = f"{station_name}, {constituency}, Goa, India"
    result = {
        "query": query,
        "candidates": [],
        "latitude": None,
        "longitude": None,
        "confidence": "manual",
        "note": "",
    }

    try:
        response = gmaps.places(
            query=query,
            region="in",
            location=(15.4, 74.0),   # centre of Goa — biases results toward Goa
            radius=80000,            # 80 km covers all of Goa
        )
    except Exception as exc:
        result["note"] = f"API error: {exc}"
        return result

    raw_candidates = response.get("results", [])[:MAX_CANDIDATES]

    # Build a lightweight candidate list for the audit log
    candidates = []
    for c in raw_candidates:
        loc = c["geometry"]["location"]
        candidates.append({
            "name": c.get("name", ""),
            "formatted_address": c.get("formatted_address", ""),
            "latitude": loc["lat"],
            "longitude": loc["lng"],
            "place_id": c.get("place_id", ""),
        })
    result["candidates"] = candidates

    if not candidates:
        result["note"] = "No candidates returned by API"
        return result

    target_poly = boundaries.get(constituency)

    # Separate candidates into: inside target constituency / inside another Goa constituency / outside Goa
    inside_target = []
    inside_other_goa = []

    for c in candidates:
        containing = find_containing_constituencies(c["latitude"], c["longitude"], boundaries)
        if constituency in containing:
            inside_target.append(c)
        elif containing:
            inside_other_goa.append(c)

    if len(inside_target) == 1:
        chosen = inside_target[0]
        result["latitude"] = chosen["latitude"]
        result["longitude"] = chosen["longitude"]
        result["confidence"] = "high"
        result["note"] = f"Exactly 1 candidate inside {constituency}"

    elif len(inside_target) > 1:
        # Multiple hits inside the polygon — use the top-ranked one (Google's ranking)
        chosen = inside_target[0]
        result["latitude"] = chosen["latitude"]
        result["longitude"] = chosen["longitude"]
        result["confidence"] = "medium"
        result["note"] = f"{len(inside_target)} candidates inside {constituency}; used top-ranked"

    elif inside_other_goa:
        # None in the right constituency, but at least one is somewhere in Goa.
        # Pick the one closest to the target constituency centroid.
        if target_poly is not None:
            chosen = min(
                inside_other_goa,
                key=lambda c: distance_to_centroid(c["latitude"], c["longitude"], target_poly),
            )
        else:
            chosen = inside_other_goa[0]
        result["latitude"] = chosen["latitude"]
        result["longitude"] = chosen["longitude"]
        result["confidence"] = "low"
        containing_names = find_containing_constituencies(chosen["latitude"], chosen["longitude"], boundaries)
        result["note"] = (
            f"0 candidates inside {constituency}; best is in {containing_names} — needs manual check"
        )

    else:
        result["note"] = "No candidate falls inside any Goa constituency polygon"

    return result


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Geocode Goa polling stations")
    parser.add_argument(
        "--constituency",
        help="Limit run to a single constituency (for dry-run testing)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip pairs already present in the audit log (resume interrupted run)",
    )
    args = parser.parse_args()

    # Load API key
    load_dotenv(ROOT / ".env")
    api_key = os.getenv("GOOGLE_MAPS_API_KEY")
    if not api_key:
        raise SystemExit("ERROR: GOOGLE_MAPS_API_KEY not found in .env file")

    gmaps = googlemaps.Client(key=api_key)

    # Load data
    print("Loading boundaries and CSV...")
    boundaries = load_boundaries(GEOJSON_PATH)
    df = load_csv(CSV_IN)

    # Optional: filter to one constituency for dry run
    if args.constituency:
        df_work = df[df["constituency"] == args.constituency].copy()
        if df_work.empty:
            raise SystemExit(
                f"ERROR: constituency '{args.constituency}' not found. "
                f"Available: {sorted(df['constituency'].unique())}"
            )
        print(f"Dry run: {len(df_work)} rows in {args.constituency}")
    else:
        df_work = df.copy()

    # Load existing audit log if resuming
    audit: dict = {}
    if args.resume and AUDIT_PATH.exists():
        with open(AUDIT_PATH) as f:
            audit = json.load(f)
        print(f"Resuming: {len(audit)} pairs already cached in audit log")

    # Build list of unique (constituency, station_name) pairs to process
    pairs = (
        df_work[["constituency", "station_name"]]
        .drop_duplicates()
        .itertuples(index=False, name=None)
    )
    pairs = list(pairs)

    # Filter out already-cached pairs when resuming, but always retry API errors
    if args.resume:
        def _should_retry(key):
            if key not in audit:
                return True
            # Retry entries that previously failed with an API error
            return "API error" in audit[key].get("note", "")
        pairs = [(c, s) for c, s in pairs if _should_retry(f"{c}|||{s}")]
        retries = sum(1 for c, s in pairs if f"{c}|||{s}" in audit)
        if retries:
            print(f"  (including {retries} pairs to retry due to previous API errors)")

    print(f"Pairs to geocode: {len(pairs)}")

    # Geocode each unique pair
    for constituency, station_name in tqdm(pairs, desc="Geocoding"):
        key = f"{constituency}|||{station_name}"
        result = geocode_pair(gmaps, station_name, constituency, boundaries)
        audit[key] = result
        time.sleep(PLACES_SEARCH_DELAY)

    # Save audit log
    with open(AUDIT_PATH, "w") as f:
        json.dump(audit, f, indent=2, ensure_ascii=False)
    print(f"Audit log saved → {AUDIT_PATH}")

    # ---------------------------------------------------------------------------
    # Write results back to the full DataFrame (not just df_work)
    # ---------------------------------------------------------------------------
    df_out = df.copy()

    # Ensure output columns exist and are of object type to accept mixed values
    for col in ["latitude", "longitude", "confidence"]:
        if col not in df_out.columns:
            df_out[col] = None
        else:
            df_out[col] = df_out[col].astype(object)

    rows_filled = 0
    for idx, row in df_out.iterrows():
        key = f"{row['constituency']}|||{row['station_name']}"
        if key in audit:
            r = audit[key]
            if r["latitude"] is not None:
                df_out.at[idx, "latitude"] = r["latitude"]
                df_out.at[idx, "longitude"] = r["longitude"]
                df_out.at[idx, "confidence"] = r["confidence"]
                rows_filled += 1

    # Restore original column names for output
    df_out = df_out.rename(columns={
        "constituency": "Assembly Constitutency Name",
        "station_name": "Polling Station Name",
        "latitude": "Latitude Coordinate",
        "longitude": "Longitude Coordinate",
        "confidence": "Coordinate Accuracy\n(high / medium / low)",
    })

    df_out.to_csv(CSV_OUT, index=False)
    print(f"Output CSV saved → {CSV_OUT}")

    # ---------------------------------------------------------------------------
    # Summary
    # ---------------------------------------------------------------------------
    confidence_counts = {}
    for v in audit.values():
        c = v["confidence"]
        confidence_counts[c] = confidence_counts.get(c, 0) + 1

    total = len(audit)
    print("\n--- Summary (unique station pairs) ---")
    for level in ["high", "medium", "low", "manual"]:
        count = confidence_counts.get(level, 0)
        pct = 100 * count / total if total else 0
        print(f"  {level:8s}: {count:4d}  ({pct:.1f}%)")
    print(f"  {'TOTAL':8s}: {total:4d}")
    print(f"\nRows filled in output CSV: {rows_filled} / {len(df_out)}")


if __name__ == "__main__":
    main()
