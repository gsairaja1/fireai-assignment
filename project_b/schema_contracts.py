"""Multi-tenant Schema Contract Registry for 120+ Customer Schemas (Project B Scale Design).

Demonstrates how 120 customers with different column names, date formats, and
domain rules map onto a single canonical validation pipeline without per-customer
code forks.
"""

from typing import Optional

import pandas as pd
from pydantic import BaseModel, Field


class CustomerSchemaContract(BaseModel):
    """Declarative schema contract for a single customer tenant."""

    customer_id: str
    column_aliases: dict[str, str] = Field(default_factory=dict)
    required_columns: list[str] = Field(
        default_factory=lambda: [
            "unique_key",
            "created_date",
            "closed_date",
            "agency",
            "complaint_type",
            "descriptor",
            "status",
            "borough",
            "incident_zip",
            "latitude",
            "longitude",
            "resolution_description",
        ]
    )
    date_format_regex: str = r"^\d{4}-\d{2}-\d{2}"
    lat_bounds: tuple[float, float] = (40.48, 40.92)
    lon_bounds: tuple[float, float] = (-74.26, -73.70)
    daily_llm_token_budget: int = 100_000


class SchemaRegistry:
    """In-memory registry mapping customer_id -> CustomerSchemaContract."""

    def __init__(self) -> None:
        self._contracts: dict[str, CustomerSchemaContract] = {}

    def register(self, contract: CustomerSchemaContract) -> None:
        """Register or update a customer's declarative schema contract."""
        self._contracts[contract.customer_id] = contract

    def get(self, customer_id: str) -> Optional[CustomerSchemaContract]:
        """Fetch contract for `customer_id`, or None if unregistered."""
        return self._contracts.get(customer_id)

    def normalize_batch(self, customer_id: str, df: pd.DataFrame) -> pd.DataFrame:
        """Rename customer-specific columns to canonical pipeline names."""
        contract = self._contracts.get(customer_id)
        if contract is None or not contract.column_aliases:
            return df
        return df.rename(columns=contract.column_aliases)
