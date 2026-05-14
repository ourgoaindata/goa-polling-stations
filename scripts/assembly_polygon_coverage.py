"""
Compare unique assembly names from unique_assembly_constituencies.txt against
GOA_ASSEMBLY.geojson features (AC_NAME) and write a coverage CSV.

GeoJSON names may include reservation suffixes like " (SC)"; matching uses a
normalized form (case-fold + strip trailing parenthetical tags).
"""

import csv
import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
GEOJSON_PATH = REPO_ROOT / "GOA_ASSEMBLY.geojson"
TXT_PATH = REPO_ROOT / "unique_assembly_constituencies.txt"
OUTPUT_CSV = REPO_ROOT / "assembly_polygon_status.csv"

# Strip trailing tags such as " (SC)", " (ST)" on AC_NAME for comparison.
_RESERVATION_SUFFIX = re.compile(r"\s*\([^)]*\)\s*$")


def normalize_for_match(name: str) -> str:
    s = name.strip().casefold()
    s = _RESERVATION_SUFFIX.sub("", s).strip()
    return s


def load_geojson_ac_names(path: Path) -> tuple[set[str], dict[str, str]]:
    """Return (set of raw AC_NAME, map normalized_key -> canonical AC_NAME)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    raw_names: set[str] = set()
    by_normalized: dict[str, str] = {}
    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        ac = props.get("AC_NAME")
        if not isinstance(ac, str) or not ac.strip():
            continue
        ac = ac.strip()
        raw_names.add(ac)
        key = normalize_for_match(ac)
        if key not in by_normalized:
            by_normalized[key] = ac
    return raw_names, by_normalized


def load_txt_assemblies(path: Path) -> list[str]:
    lines: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        name = line.strip()
        if name:
            lines.append(name)
    return lines


def main() -> None:
    raw_geo_names, by_norm = load_geojson_ac_names(GEOJSON_PATH)
    assemblies = load_txt_assemblies(TXT_PATH)

    rows = []
    for name in assemblies:
        key = normalize_for_match(name)
        matched = by_norm.get(key)
        if matched is not None:
            polygon_present = "yes"
        else:
            polygon_present = "no"
            matched = ""

        rows.append(
            {
                "assembly_name": name,
                "polygon_present": polygon_present,
                "matched_geojson_ac_name": matched,
            }
        )

    with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "assembly_name",
                "polygon_present",
                "matched_geojson_ac_name",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    present = sum(1 for r in rows if r["polygon_present"] == "yes")
    print(f"GeoJSON: {len(raw_geo_names)} unique AC_NAME values")
    print(f"TXT list: {len(assemblies)} assemblies")
    print(f"Matched: {present} / {len(assemblies)}")
    print(f"Wrote {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
