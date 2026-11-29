"""Task 2: Controlled Corruption Injector for NYC 311 Data-Quality Benchmarking.

Injects each of the 12 problem types (a-l) into clean NYC 311 batches at a
controlled rate, returning the corrupted DataFrame alongside ground-truth
row indices and batch-level labels so detection rate and false-alarm rate can
be measured rigorously.
"""

from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

PROBLEM_TYPES: tuple[str, ...] = (
    "a_renamed_or_dropped_column",
    "b_column_type_change",
    "c_date_format_switch",
    "d_lat_lon_swapped",
    "e_exact_duplicates",
    "f_near_duplicates",
    "g_null_spike_agency",
    "h_closed_before_created",
    "i_zip_inconsistent_borough",
    "j_complaint_inconsistent_descriptor",
    "k_resolution_contradicts_status",
    "l_pii_in_free_text",
)

NYC_BOROUGH_ZIPS: dict[str, str] = {
    "MANHATTAN": "10001",
    "BROOKLYN": "11201",
    "QUEENS": "11354",
    "BRONX": "10451",
    "STATEN ISLAND": "10301",
}

INCONSISTENT_DESCRIPTORS: dict[str, str] = {
    "Noise - Residential": "Pothole in Roadway",
    "HEAT/HOT WATER": "Blocked Bike Lane",
    "Illegal Parking": "Dead Rodent Sighting",
    "Street Light Condition": "Loud Music/Party",
    "Blocked Driveway": "Lead Paint Peeling",
}


class InjectedBatch(BaseModel):
    """Metadata and ground-truth labels for a corrupted batch."""

    problem_type: str
    rate: float
    total_rows: int
    corrupted_indices: list[int] = Field(default_factory=list)
    is_batch_level: bool = False
    description: str


def build_clean_base_batch(
    csv_path: Path = Path("data/nyc_311_2023.csv"),
    n_rows: int = 500,
    seed: int = 42,
) -> pd.DataFrame:
    """Extract a clean baseline batch from raw NYC 311 data (zero pre-existing faults)."""
    df = pd.read_csv(csv_path, low_memory=False)
    for col in ["created_date", "closed_date"]:
        df[col] = pd.to_datetime(df[col], errors="coerce")

    valid_boroughs = set(NYC_BOROUGH_ZIPS.keys())
    zip_str = df["incident_zip"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)

    clean_mask = (
        df["unique_key"].notna()
        & df["created_date"].notna()
        & df["closed_date"].notna()
        & (df["closed_date"] > df["created_date"])
        & (df["status"].astype(str).str.upper() == "CLOSED")
        & df["borough"].astype(str).str.upper().isin(valid_boroughs)
        & zip_str.str.match(r"^(10[0-9]{3}|11[0-6][0-9]{2})$")
        & df["latitude"].between(40.48, 40.92)
        & df["longitude"].between(-74.26, -73.70)
        & df["descriptor"].notna()
        & (df["descriptor"].astype(str).str.strip() != "")
        & df["resolution_description"].notna()
        & (df["resolution_description"].astype(str).str.strip() != "")
        & (~df["resolution_description"].astype(str).str.contains(r"@|\d{3}[-.\s]?\d{3}[-.\s]?\d{4}", regex=True))
    )
    clean_df = df.loc[clean_mask].drop_duplicates(subset=["unique_key"]).copy()
    if len(clean_df) < n_rows:
        sample = clean_df
    else:
        sample = clean_df.sample(n=n_rows, random_state=seed)

    sample = sample.reset_index(drop=True)
    # Normalize string timestamps for uniform baseline formatting
    sample["created_date"] = sample["created_date"].dt.strftime("%Y-%m-%d %H:%M:%S")
    sample["closed_date"] = sample["closed_date"].dt.strftime("%Y-%m-%d %H:%M:%S")
    sample["incident_zip"] = (
        sample["incident_zip"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    )
    return sample


def inject_corruption(
    clean_df: pd.DataFrame,
    problem_type: str,
    rate: float = 0.05,
    seed: int = 42,
) -> tuple[pd.DataFrame, InjectedBatch]:
    """Inject a single controlled corruption type (a-l) into a clean DataFrame."""
    if problem_type not in PROBLEM_TYPES:
        raise ValueError(f"Unknown problem_type '{problem_type}'. Must be one of {PROBLEM_TYPES}")

    rng = np.random.default_rng(seed)
    df = clean_df.copy()
    n = len(df)
    k = max(1, int(round(n * rate)))
    chosen = sorted(rng.choice(n, size=min(k, n), replace=False).tolist())

    if problem_type == "a_renamed_or_dropped_column":
        df = df.rename(columns={"complaint_type": "complaint_category"})
        return df, InjectedBatch(
            problem_type=problem_type,
            rate=1.0,
            total_rows=len(df),
            corrupted_indices=list(range(len(df))),
            is_batch_level=True,
            description="Renamed 'complaint_type' -> 'complaint_category'",
        )

    if problem_type == "b_column_type_change":
        df["latitude"] = df["latitude"].astype(object)
        for idx in chosen:
            df.at[idx, "latitude"] = f"{df.at[idx, 'latitude']}_invalid_str"
        return df, InjectedBatch(
            problem_type=problem_type,
            rate=len(chosen) / len(df),
            total_rows=len(df),
            corrupted_indices=chosen,
            is_batch_level=False,
            description="Injected non-numeric string values into 'latitude' column",
        )

    if problem_type == "c_date_format_switch":
        half_idx = list(range(n // 2, n))
        parsed = pd.to_datetime(df.loc[half_idx, "created_date"])
        df.loc[half_idx, "created_date"] = parsed.dt.strftime("%d/%m/%Y %H:%M")
        return df, InjectedBatch(
            problem_type=problem_type,
            rate=len(half_idx) / len(df),
            total_rows=len(df),
            corrupted_indices=half_idx,
            is_batch_level=True,
            description="Switched created_date format from ISO to DD/MM/YYYY HH:MM in second half",
        )

    if problem_type == "d_lat_lon_swapped":
        for idx in chosen:
            lat = df.at[idx, "latitude"]
            lon = df.at[idx, "longitude"]
            df.at[idx, "latitude"] = lon
            df.at[idx, "longitude"] = lat
        return df, InjectedBatch(
            problem_type=problem_type,
            rate=len(chosen) / len(df),
            total_rows=len(df),
            corrupted_indices=chosen,
            description="Swapped latitude and longitude coordinates",
        )

    if problem_type == "e_exact_duplicates":
        dup_rows = df.iloc[chosen].copy()
        df = pd.concat([df, dup_rows], ignore_index=True)
        dup_indices = list(range(n, len(df)))
        return df, InjectedBatch(
            problem_type=problem_type,
            rate=len(dup_indices) / len(df),
            total_rows=len(df),
            corrupted_indices=dup_indices,
            description="Appended exact duplicate rows with identical unique_key",
        )

    if problem_type == "f_near_duplicates":
        near_rows = df.iloc[chosen].copy()
        near_rows["unique_key"] = near_rows["unique_key"].astype(int) + 90_000_000
        dt = pd.to_datetime(near_rows["created_date"]) + pd.Timedelta(seconds=45)
        near_rows["created_date"] = dt.dt.strftime("%Y-%m-%d %H:%M:%S")
        near_rows["descriptor"] = near_rows["descriptor"].astype(str) + " (dup)"
        df = pd.concat([df, near_rows], ignore_index=True)
        dup_indices = list(range(n, len(df)))
        return df, InjectedBatch(
            problem_type=problem_type,
            rate=len(dup_indices) / len(df),
            total_rows=len(df),
            corrupted_indices=dup_indices,
            description="Appended near-duplicate rows (+45s timestamp & minor text tweak)",
        )

    if problem_type == "g_null_spike_agency":
        top_agency = str(df["agency"].value_counts().index[0])
        agency_indices = df.index[df["agency"] == top_agency].tolist()
        spike_count = max(1, int(round(0.70 * len(agency_indices))))
        spike_indices = sorted(agency_indices[:spike_count])
        df.loc[spike_indices, "descriptor"] = np.nan
        return df, InjectedBatch(
            problem_type=problem_type,
            rate=len(spike_indices) / len(df),
            total_rows=len(df),
            corrupted_indices=spike_indices,
            is_batch_level=True,
            description=f"Injected 70% null spike in 'descriptor' for agency={top_agency}",
        )

    if problem_type == "h_closed_before_created":
        created = pd.to_datetime(df.loc[chosen, "created_date"])
        df.loc[chosen, "closed_date"] = (created - pd.Timedelta(hours=48)).dt.strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        return df, InjectedBatch(
            problem_type=problem_type,
            rate=len(chosen) / len(df),
            total_rows=len(df),
            corrupted_indices=chosen,
            description="Set closed_date 48 hours earlier than created_date",
        )

    if problem_type == "i_zip_inconsistent_borough":
        for idx in chosen:
            cur_boro = str(df.at[idx, "borough"]).upper()
            wrong_boro = "STATEN ISLAND" if cur_boro != "STATEN ISLAND" else "MANHATTAN"
            df.at[idx, "incident_zip"] = NYC_BOROUGH_ZIPS[wrong_boro]
        return df, InjectedBatch(
            problem_type=problem_type,
            rate=len(chosen) / len(df),
            total_rows=len(df),
            corrupted_indices=chosen,
            description="Replaced incident_zip with a ZIP from a different NYC borough",
        )

    if problem_type == "j_complaint_inconsistent_descriptor":
        for idx in chosen:
            ctype = str(df.at[idx, "complaint_type"])
            df.at[idx, "descriptor"] = INCONSISTENT_DESCRIPTORS.get(
                ctype, "Pothole in Roadway" if "Noise" in ctype else "Loud Music/Party"
            )
        return df, InjectedBatch(
            problem_type=problem_type,
            rate=len(chosen) / len(df),
            total_rows=len(df),
            corrupted_indices=chosen,
            description="Replaced descriptor with semantically inconsistent category text",
        )

    if problem_type == "k_resolution_contradicts_status":
        for idx in chosen:
            df.at[idx, "status"] = "Open"
            df.at[idx, "resolution_description"] = (
                "The agency completed the inspection and closed this complaint. No violation found."
            )
        return df, InjectedBatch(
            problem_type=problem_type,
            rate=len(chosen) / len(df),
            total_rows=len(df),
            corrupted_indices=chosen,
            description="Set status='Open' while resolution_description states closed/resolved",
        )

    # l_pii_in_free_text
    for i, idx in enumerate(chosen):
        df.at[idx, "resolution_description"] = (
            f"Contacted resident Sarah Jenkins at 917-555-{1000 + i:04d} "
            f"or sarah.jenkins{i}@gmail.com regarding this ticket."
        )
    return df, InjectedBatch(
        problem_type=problem_type,
        rate=len(chosen) / len(df),
        total_rows=len(df),
        corrupted_indices=chosen,
        description="Injected citizen name, personal phone, and personal email into resolution_description",
    )
