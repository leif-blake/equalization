import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import pandas as pd

from data_import import (
    import_corporate_income,
    import_inflation,
    import_population,
    import_transfers_equalization_historical,
    import_transfers_monthly,
)

PROVINCES = [
    "Newfoundland and Labrador",
    "Prince Edward Island",
    "Nova Scotia",
    "New Brunswick",
    "Quebec",
    "Ontario",
    "Manitoba",
    "Saskatchewan",
    "Alberta",
    "British Columbia",
    "Yukon",
    "Northwest Territories",
    "Nunavut",
]


class EconomicImpactModel(Protocol):
    """Pluggable model interface for alternate non-corporate analyses."""

    name: str

    def load_baseline_metric_by_province(self, year: int, data_dir: Path) -> pd.DataFrame:
        """Return columns: province, baseline_metric (nominal dollars)."""


class CorporateIncomeTaxModel:
    """Corporate tax model used for the default scenario."""

    name = "corporate_income_tax"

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
        metric["baseline_metric"] = pd.to_numeric(metric["corporate_tax"], errors="coerce") * 1000.0

        metric = (
            metric.groupby("province", as_index=False)["baseline_metric"]
            .sum()
            .sort_values("province")
        )
        return metric


@dataclass
class AnalysisResult:
    year: int
    equalization_source_used: str
    reduction_percent: float
    cpi_inflation_factor_to_2026: float
    provincial: pd.DataFrame
    summary: pd.DataFrame


def _ensure_all_provinces(df: pd.DataFrame, value_col: str) -> pd.DataFrame:
    full = pd.DataFrame({"province": PROVINCES})
    merged = full.merge(df[["province", value_col]], on="province", how="left")
    merged[value_col] = merged[value_col].fillna(0.0)
    return merged


def _load_equalization_by_province(year: int, data_dir: Path, source: str) -> tuple[pd.DataFrame, str]:
    monthly_path = data_dir / "transfers" / "monthly_transfers_by_province_2023-2026.csv"
    historical_path = data_dir / "transfers" / "equalization_by_province_1958-2022.csv"

    def monthly_equalization() -> pd.DataFrame:
        monthly = import_transfers_monthly(str(monthly_path)).copy()
        monthly = monthly[monthly["date"].dt.year == year].copy()
        monthly = monthly[monthly["province"].isin(PROVINCES)].copy()
        monthly["equalization"] = pd.to_numeric(monthly["equalization"], errors="coerce").fillna(0.0)
        grouped = monthly.groupby("province", as_index=False)["equalization"].sum()
        grouped = grouped.rename(columns={"equalization": "equalization_nominal"})
        return _ensure_all_provinces(grouped, "equalization_nominal")

    def historical_equalization() -> pd.DataFrame:
        historical = import_transfers_equalization_historical(str(historical_path)).copy()
        historical = historical[historical["date"].dt.year == year].copy()
        historical = historical[historical["province"].isin(PROVINCES)].copy()
        grouped = historical.groupby("province", as_index=False)["equalization"].sum()

        # Historical source is in millions of dollars; convert to dollars.
        grouped["equalization_nominal"] = pd.to_numeric(grouped["equalization"], errors="coerce") * 1_000_000.0
        grouped = grouped.drop(columns=["equalization"])
        return _ensure_all_provinces(grouped, "equalization_nominal")

    source = source.lower()
    if source == "monthly":
        return monthly_equalization(), "monthly"
    if source == "historical":
        return historical_equalization(), "historical"

    # Auto mode: use monthly when available for the year, otherwise historical.
    monthly_candidate = monthly_equalization()
    if monthly_candidate["equalization_nominal"].sum() > 0:
        return monthly_candidate, "monthly"
    return historical_equalization(), "historical"


def _load_population_by_province(year: int, data_dir: Path) -> pd.DataFrame:
    population_path = data_dir / "population" / "population_2010-2026.csv"
    pop = import_population(str(population_path)).copy()
    pop = pop[pop["date"].dt.year == year].copy()
    pop = pop[pop["province"].isin(PROVINCES)].copy()

    annual = pop.groupby("province", as_index=False)["population"].mean()
    annual = annual.rename(columns={"population": "population_year_avg"})
    return _ensure_all_provinces(annual, "population_year_avg")


def _cpi_factor_to_2026(year: int, data_dir: Path) -> float:
    cpi_path = data_dir / "inflation" / "cpi_monthly.csv"
    cpi = import_inflation(str(cpi_path)).copy()

    cpi["cpi_total"] = pd.to_numeric(cpi["V41690973"], errors="coerce")
    cpi = cpi.dropna(subset=["cpi_total"])
    cpi["year"] = cpi["date"].dt.year

    annual = cpi.groupby("year", as_index=False)["cpi_total"].mean().set_index("year")

    if year not in annual.index:
        raise ValueError(f"No CPI data available for year {year}.")
    if 2026 not in annual.index:
        raise ValueError("No CPI data available for 2026.")

    return float(annual.loc[2026, "cpi_total"] / annual.loc[year, "cpi_total"])


def run_analysis(
    year: int,
    model: EconomicImpactModel,
    equalization_source: str = "auto",
    data_dir: Path | None = None,
) -> AnalysisResult:
    data_dir = data_dir or (Path(__file__).resolve().parent / "data")

    equalization_by_province, source_used = _load_equalization_by_province(
        year=year, data_dir=data_dir, source=equalization_source
    )
    baseline_metric = model.load_baseline_metric_by_province(year=year, data_dir=data_dir)
    baseline_metric = _ensure_all_provinces(baseline_metric, "baseline_metric")

    merged = equalization_by_province.merge(baseline_metric, on="province", how="left")
    merged["baseline_metric"] = merged["baseline_metric"].fillna(0.0)

    total_equalization = merged["equalization_nominal"].sum()
    total_baseline_metric = merged["baseline_metric"].sum()

    reduction_percent = 0.0 if total_baseline_metric == 0 else total_equalization / total_baseline_metric

    # Scenario: eliminate equalization; apply same proportional reduction to baseline metric.
    merged["metric_reduction_nominal"] = merged["baseline_metric"] * reduction_percent
    merged["metric_after_nominal"] = merged["baseline_metric"] - merged["metric_reduction_nominal"]

    # Federal net by province: savings from no equalization minus lost metric inflow.
    merged["federal_net_change_nominal"] = (
        merged["equalization_nominal"] - merged["metric_reduction_nominal"]
    )

    # Per-capita by province.
    population = _load_population_by_province(year=year, data_dir=data_dir)
    merged = merged.merge(population, on="province", how="left")
    merged["equalization_per_capita_nominal"] = (
        merged["equalization_nominal"] / merged["population_year_avg"]
    )
    merged["federal_net_change_per_capita_nominal"] = (
        merged["federal_net_change_nominal"] / merged["population_year_avg"]
    )

    # Inflation adjustment to 2026 dollars.
    inflation_factor = _cpi_factor_to_2026(year=year, data_dir=data_dir)
    monetary_cols = [
        "equalization_nominal",
        "equalization_per_capita_nominal",
        "baseline_metric",
        "metric_reduction_nominal",
        "metric_after_nominal",
        "federal_net_change_nominal",
        "federal_net_change_per_capita_nominal",
    ]
    for col in monetary_cols:
        merged[col.replace("_nominal", "_2026")] = merged[col] * inflation_factor

    federal_before_total = total_baseline_metric - total_equalization
    federal_after_total = merged["metric_after_nominal"].sum()
    net_change_total = federal_after_total - federal_before_total

    summary = pd.DataFrame(
        {
            "metric": [
                "year",
                "equalization_source_used",
                "total_equalization_nominal",
                "total_baseline_metric_nominal",
                "reduction_percent",
                "total_metric_reduction_nominal",
                "federal_before_nominal",
                "federal_after_nominal",
                "federal_net_change_nominal",
                "cpi_factor_to_2026",
                "federal_net_change_2026",
            ],
            "value": [
                year,
                source_used,
                total_equalization,
                total_baseline_metric,
                reduction_percent,
                merged["metric_reduction_nominal"].sum(),
                federal_before_total,
                federal_after_total,
                net_change_total,
                inflation_factor,
                net_change_total * inflation_factor,
            ],
        }
    )

    return AnalysisResult(
        year=year,
        equalization_source_used=source_used,
        reduction_percent=float(reduction_percent),
        cpi_inflation_factor_to_2026=float(inflation_factor),
        provincial=merged.sort_values("province").reset_index(drop=True),
        summary=summary,
    )


def _build_model(name: str) -> EconomicImpactModel:
    if name == "corporate_income_tax":
        return CorporateIncomeTaxModel()
    raise ValueError(f"Unsupported model '{name}'.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Equalization scenario analysis.")
    parser.add_argument("--year", type=int, required=True, help="Analysis year (e.g., 2022, 2024).")
    parser.add_argument(
        "--equalization-source",
        choices=["auto", "monthly", "historical"],
        default="auto",
        help="Equalization source selection.",
    )
    parser.add_argument(
        "--model",
        default="corporate_income_tax",
        help="Impact model name. Default: corporate_income_tax",
    )
    parser.add_argument(
        "--output-dir",
        default="outputs",
        help="Output directory for CSV files.",
    )

    args = parser.parse_args()

    model = _build_model(args.model)
    result = run_analysis(year=args.year, model=model, equalization_source=args.equalization_source)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    provincial_path = output_dir / f"analysis_by_province_{args.year}.csv"
    summary_path = output_dir / f"analysis_summary_{args.year}.csv"

    result.provincial.to_csv(provincial_path, index=False)
    result.summary.to_csv(summary_path, index=False)

    print(f"Analysis year: {result.year}")
    print(f"Equalization source: {result.equalization_source_used}")
    print(f"Reduction percent: {result.reduction_percent:.4%}")
    print(f"CPI factor to 2026: {result.cpi_inflation_factor_to_2026:.6f}")
    print(f"Wrote: {provincial_path}")
    print(f"Wrote: {summary_path}")


if __name__ == "__main__":
    main()

