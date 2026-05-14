import csv
from pathlib import Path

CSV_PATH = Path("polling_station.csv")  # adjust path if needed
OUTPUT_PATH = Path("unique_assembly_constituencies.txt")

COLUMN_NAME = "Assembly Constitutency Name"


def main():
    unique_values = set()

    with CSV_PATH.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            value = row.get(COLUMN_NAME)
            if value is not None and value.strip():
                unique_values.add(value.strip())

    with OUTPUT_PATH.open("w", encoding="utf-8") as out_f:
        for v in sorted(unique_values):
            out_f.write(v + "\n")

    print(f"Wrote {len(unique_values)} unique values to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()