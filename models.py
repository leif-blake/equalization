from typing import Protocol
from pathlib import Path
import pandas as pd

from config import PROVINCES, PROVINCE_CODE_TO_NAME

from data_import import (
    import_corporate_income,
    import_oas,
    import_personal_income,
    import_population,
)

class EconomicImpactModel(Protocol):
    """Pluggable model interface for alternate non-corporate analyses."""

    name: str
    base_unit: str
    definition: str

    def load_baseline_metric_by_province(self, year: int, data_dir: Path) -> pd.DataFrame:
        """Return columns: province, baseline_metric (nominal dollars)."""


class CorporateIncomeTaxModel:
    """Corporate tax model used for the default scenario."""

    name = "corporate_income_tax"
    base_unit = "dollars"
    definition = "If Paid by Corporate Income Tax"

    def load_baseline_metric_by_province(self, year: int, data_dir: Path) -> pd.DataFrame:
        file_2013_2018 = data_dir / "corporate_income" / "corporate_tax_2013-2018.csv"
        file_2018_2023 = data_dir / "corporate_income" / "corporate_tax_2018-2023.csv"

        older = import_corporate_income(str(file_2013_2018)).copy()
        newer = import_corporate_income(str(file_2018_2023)).copy()

        older["source_priority"] = 1
        newer["source_priority"] = 2

        # Prefer newer source for overlap years (e.g., 2018).
        combined = pd.concat([older, newer], ignore_index=True)
        combined = combined.sort_values("source_priority", ascending=False)
        combined = combined.drop_duplicates(subset=["province", "date"], keep="first")

        metric = combined[combined["date"].dt.year == year].copy()
        metric = metric[metric["province"].isin(PROVINCES)].copy()

        # Source is in thousands of dollars; convert to dollars.
        metric["baseline_metric_nominal"] = pd.to_numeric(metric["corporate_tax"], errors="coerce") * 1000.0

        metric = (
            metric.groupby("province", as_index=False)["baseline_metric_nominal"]
            .sum()
            .sort_values("province")
        )
        return metric


def _personal_income_table_path(year: int, table_number: int, data_dir: Path) -> Path:
    return data_dir / "personal_income" / f"individual_tax_{year}_table_{table_number}.csv"


def _highest_bracket_column(df: pd.DataFrame) -> str:
    candidates = [
        col
        for col in df.columns
        if col not in {"date", "province", "All Brackets"} and "or more" in str(col)
    ]
    if not candidates:
        raise ValueError("Could not find highest tax bracket column (expected '*or more').")
    return candidates[0]


class PersonalTopBracketNetTaxModel:
    """Reduce net taxes from the top personal income tax bracket (Table 3)."""

    name = "personal_top_bracket_tax"
    base_unit = "dollars"
    definition = "If Paid by Top Personal Income Bracket"

    def load_baseline_metric_by_province(self, year: int, data_dir: Path) -> pd.DataFrame:
        table_path = _personal_income_table_path(year=year, table_number=3, data_dir=data_dir)
        df = import_personal_income(str(table_path)).copy()
        df = df[df["province"].isin(PROVINCES)].copy()

        top_col = _highest_bracket_column(df)
        df["baseline_metric_nominal"] = pd.to_numeric(df[top_col], errors="coerce") * 1_000_000.0

        metric = (
            df.groupby("province", as_index=False)["baseline_metric_nominal"]
            .sum()
            .sort_values("province")
        )
        return metric


class FlatTransferByTaxFilersModel:
    """Allocate equalization-sized flat transfers by number of individual tax filers (Table 1)."""

    name = "tax_filers_flat_transfer"
    base_unit = "count"
    definition = "If Paid Equally by all Taxpayers"

    def load_baseline_metric_by_province(self, year: int, data_dir: Path) -> pd.DataFrame:
        table_path = _personal_income_table_path(year=year, table_number=1, data_dir=data_dir)
        df = import_personal_income(str(table_path)).copy()
        df = df[df["province"].isin(PROVINCES)].copy()

        if "All Brackets" not in df.columns:
            raise ValueError("Expected 'All Brackets' in personal income table 1.")

        df["baseline_metric_nominal"] = pd.to_numeric(df["All Brackets"], errors="coerce")
        metric = (
            df.groupby("province", as_index=False)["baseline_metric_nominal"]
            .sum()
            .sort_values("province")
        )
        return metric


class FlatTransferByPopulationModel:
    """Allocate equalization-sized flat transfers by population."""

    name = "population_flat_transfer"
    base_unit = "count"
    definition = "If in Place of Per-Capita Subsidy"

    def load_baseline_metric_by_province(self, year: int, data_dir: Path) -> pd.DataFrame:
        population_path = data_dir / "population" / "population_2010-2026.csv"
        pop = import_population(str(population_path)).copy()
        pop = pop[pop["date"].dt.year == year].copy()
        pop = pop[pop["province"].isin(PROVINCES)].copy()

        metric = pop.groupby("province", as_index=False)["population"].mean()
        metric = metric.rename(columns={"population": "baseline_metric_nominal"})
        metric = metric.sort_values("province")
        return metric


class OasEvenIncreaseModel:
    """Increase OAS payments by a uniform percentage across both age categories."""

    name = "oas_even_increase"
    base_unit = "dollars"
    definition = "If in Place of OAS Increase"

    def load_baseline_metric_by_province(self, year: int, data_dir: Path) -> pd.DataFrame:
        oas_path = data_dir / "oas" / "oas_by_age_gender_province_2022-2025.csv"
        oas = import_oas(str(oas_path)).copy()
        oas = oas[oas["date"].dt.year == year].copy()
        oas["province"] = oas["Province"].map(PROVINCE_CODE_TO_NAME)
        oas = oas[oas["province"].isin(PROVINCES)].copy()

        oas["baseline_metric_nominal"] = pd.to_numeric(oas["Montant / Amount"], errors="coerce")
        metric = (
            oas.groupby("province", as_index=False)["baseline_metric_nominal"]
            .sum()
            .sort_values("province")
        )
        return metric