"""Task 1: Profile raw NYC 311 calendar-year 2023 data for real quality problems."""

from pathlib import Path
from typing import Any

import pandas as pd

CSV_PATH: Path = Path("data/nyc_311_2023.csv")


def profile_raw_dataset(csv_path: Path = CSV_PATH) -> list[tuple[str, str, int, float, list[dict[str, Any]]]]:
    """Scan raw NYC 311 CSV across timestamps, locations, categories, and free text."""
    df = pd.read_csv(csv_path, low_memory=False)
    total: int = len(df)
    print(f"Loaded {total:,} rows and {len(df.columns)} columns from {csv_path}\n")

    for col in ["created_date", "closed_date", "due_date", "resolution_action_updated_date"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")

    findings: list[tuple[str, str, int, float, list[dict[str, Any]]]] = []

    def record(category: str, issue: str, mask: pd.Series, sample_cols: list[str]) -> None:
        count = int(mask.sum())
        pct = (count / total) * 100.0 if total else 0.0
        cols = [c for c in sample_cols if c in df.columns]
        examples = df.loc[mask, cols].head(3).to_dict(orient="records")
        findings.append((category, issue, count, pct, examples))

    # 1. TIMESTAMPS
    record(
        "Timestamps",
        "Negative resolution duration (closed_date < created_date)",
        df["closed_date"].notna() & (df["closed_date"] < df["created_date"]),
        ["unique_key", "agency", "complaint_type", "created_date", "closed_date"],
    )
    record(
        "Timestamps",
        "Zero-second instant closure (closed_date == created_date)",
        df["closed_date"].notna() & (df["closed_date"] == df["created_date"]),
        ["unique_key", "agency", "complaint_type", "status", "created_date"],
    )
    record(
        "Timestamps",
        "Status is 'Closed' but closed_date is NULL",
        (df["status"].astype(str).str.upper() == "CLOSED") & df["closed_date"].isna(),
        ["unique_key", "agency", "complaint_type", "status", "created_date"],
    )
    record(
        "Timestamps",
        "Status is 'Open' / 'In Progress' but closed_date is populated",
        df["status"].astype(str).str.upper().isin(["OPEN", "IN PROGRESS", "ASSIGNED"])
        & df["closed_date"].notna(),
        ["unique_key", "agency", "complaint_type", "status", "closed_date"],
    )

    # 2. LOCATIONS
    valid_boroughs = {"MANHATTAN", "BROOKLYN", "QUEENS", "BRONX", "STATEN ISLAND"}
    record(
        "Locations",
        "Missing or 'Unspecified' borough",
        df["borough"].isna() | (~df["borough"].astype(str).str.upper().isin(valid_boroughs)),
        ["unique_key", "borough", "incident_zip", "incident_address", "agency"],
    )
    zip_str = df["incident_zip"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    record(
        "Locations",
        "Missing or malformed incident_zip (not 5-digit NYC 100xx-116xx)",
        df["incident_zip"].isna() | (~zip_str.str.match(r"^(10[0-9]{3}|11[0-6][0-9]{2})$")),
        ["unique_key", "borough", "incident_zip", "incident_address"],
    )
    record(
        "Locations",
        "Missing latitude or longitude",
        df["latitude"].isna() | df["longitude"].isna(),
        ["unique_key", "borough", "incident_address", "latitude", "longitude"],
    )
    record(
        "Locations",
        "Coordinates outside NYC bounding box (lat 40.48..40.92, lon -74.26..-73.70)",
        df["latitude"].notna()
        & df["longitude"].notna()
        & (~df["latitude"].between(40.48, 40.92) | ~df["longitude"].between(-74.26, -73.70)),
        ["unique_key", "borough", "latitude", "longitude"],
    )

    # 3. CATEGORIES & IDENTIFIERS
    record(
        "Categories",
        "Duplicate unique_key rows",
        df.duplicated(subset=["unique_key"], keep=False),
        ["unique_key", "created_date", "agency", "complaint_type"],
    )
    record(
        "Categories",
        "Near-duplicate complaints (same complaint_type, incident_address, created_date)",
        df["incident_address"].notna()
        & df.duplicated(subset=["complaint_type", "incident_address", "created_date"], keep=False),
        ["unique_key", "created_date", "complaint_type", "incident_address"],
    )
    record(
        "Categories",
        "Missing descriptor field",
        df["descriptor"].isna() | (df["descriptor"].astype(str).str.strip() == ""),
        ["unique_key", "agency", "complaint_type", "descriptor"],
    )

    # 4. FREE TEXT (Descriptor & Resolution Description)
    record(
        "Free Text",
        "Closed ticket with missing resolution_description",
        (df["status"].astype(str).str.upper() == "CLOSED")
        & (
            df["resolution_description"].isna()
            | (df["resolution_description"].astype(str).str.strip() == "")
        ),
        ["unique_key", "agency", "complaint_type", "status", "resolution_description"],
    )
    res_lower = df["resolution_description"].fillna("").astype(str).str.lower()
    record(
        "Free Text",
        "Semantic contradiction: status='Open' yet resolution_description claims closed/resolved",
        (df["status"].astype(str).str.upper() == "OPEN")
        & res_lower.str.contains(
            r"closed|resolved|corrected|completed|no violation found", regex=True
        ),
        ["unique_key", "status", "complaint_type", "resolution_description"],
    )
    record(
        "Free Text",
        "Potential PII leakage (phone number or email pattern in free text)",
        (df["descriptor"].fillna("").astype(str) + " " + df["resolution_description"].fillna("").astype(str))
        .str.contains(
            r"\b(?:\d{3}[-.\s]?\d{3}[-.\s]?\d{4}|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b",
            regex=True,
        ),
        ["unique_key", "complaint_type", "descriptor", "resolution_description"],
    )

    print("=" * 102)
    print(f"{'Category':<12} | {'Quality Problem':<66} | {'Count':>8} | {'%':>6}")
    print("=" * 102)
    for cat, issue, count, pct, _ in findings:
        print(f"{cat:<12} | {issue:<66} | {count:>8,} | {pct:>5.2f}%")

    print("\nSAMPLE EXAMPLES PER ISSUE:")
    for cat, issue, count, _, examples in findings:
        if count > 0:
            print(f"\n[{cat}] {issue} (n={count:,}):")
            for ex in examples:
                print("  ", ex)

    return findings


if __name__ == "__main__":
    profile_raw_dataset()
