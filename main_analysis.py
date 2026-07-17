import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
import pandas as pd

from config import PROVINCES, PROVINCE_CODE_TO_NAME
import canada_plot as cp

from data_import import (
    import_corporate_income,
    import_inflation,
    import_oas,
    import_personal_income,
    import_population,
    import_transfers_equalization_historical,
    import_transfers_monthly,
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


@dataclass
class AnalysisResult:
    year: int
    equalization_source_used: str
    policy_rate: float
    policy_rate_unit: str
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
    baseline_metric = _ensure_all_provinces(baseline_metric, "baseline_metric_nominal")

    merged = equalization_by_province.merge(baseline_metric, on="province", how="left")
    merged["baseline_metric_nominal"] = merged["baseline_metric_nominal"].fillna(0.0)

    total_equalization = merged["equalization_nominal"].sum()
    total_baseline_metric = merged["baseline_metric_nominal"].sum()

    policy_rate = 0.0 if total_baseline_metric == 0 else total_equalization / total_baseline_metric

    # Scenario: eliminate equalization; apply model policy using the same total envelope.
    # For dollar bases this is a percentage; for count bases this is dollars per unit.
    merged["metric_delta_nominal"] = merged["baseline_metric_nominal"] * policy_rate
    if getattr(model, "base_unit", "dollars") == "dollars":
        merged["metric_after_nominal"] = merged["baseline_metric_nominal"] - merged["metric_delta_nominal"]
    else:
        merged["metric_after_nominal"] = pd.NA

    # Federal net by province: savings from no equalization minus lost metric inflow.
    merged["federal_net_change_nominal"] = (
        merged["equalization_nominal"] - merged["metric_delta_nominal"]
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
    nominal_cols = [
        "equalization_nominal",
        "equalization_per_capita_nominal",
        "baseline_metric_nominal",
        "metric_delta_nominal",
        "metric_after_nominal",
        "federal_net_change_nominal",
        "federal_net_change_per_capita_nominal",
    ]
    for col in nominal_cols:
        merged[col.replace("_nominal", "_2026")] = merged[col] * inflation_factor

    # Compare only policy channels: before has equalization outflow, after has policy cost.
    federal_before_total = -total_equalization
    federal_after_total = -merged["metric_delta_nominal"].sum()
    net_change_total = federal_after_total - federal_before_total

    if getattr(model, "base_unit", "dollars") == "dollars":
        policy_rate_unit = "percent"
    else:
        policy_rate_unit = "dollars_per_unit"

    summary = pd.DataFrame(
        {
            "metric": [
                "year",
                "equalization_source_used",
                "total_equalization_nominal",
                "total_baseline_metric_nominal",
                "policy_rate",
                "policy_rate_unit",
                "total_metric_delta_nominal",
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
                policy_rate,
                policy_rate_unit,
                merged["metric_delta_nominal"].sum(),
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
        policy_rate=float(policy_rate),
        policy_rate_unit=policy_rate_unit,
        cpi_inflation_factor_to_2026=float(inflation_factor),
        provincial=merged.sort_values("province").reset_index(drop=True),
        summary=summary,
    )



def _build_model(name: str) -> EconomicImpactModel:
    if name == "corporate_income_tax":
        return CorporateIncomeTaxModel()
    if name == "personal_top_bracket_tax":
        return PersonalTopBracketNetTaxModel()
    if name == "tax_filers_flat_transfer":
        return FlatTransferByTaxFilersModel()
    if name == "population_flat_transfer":
        return FlatTransferByPopulationModel()
    if name == "oas_even_increase":
        return OasEvenIncreaseModel()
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
        help=(
            "Impact model name. "
            "Options: corporate_income_tax, personal_top_bracket_tax, "
            "tax_filers_flat_transfer, population_flat_transfer, oas_even_increase"
        ),
    )
    parser.add_argument(
        "--output-dir",
        default="outputs",
        help="Output directory for CSV files.",
    )

    parser.add_argument('--plot_raw_equalization',
                        action=argparse.BooleanOptionalAction,
                        help='If set, will plot the raw per capita equalization amount by province')

    args = parser.parse_args()

    model = _build_model(args.model)
    result = run_analysis(year=args.year, model=model, equalization_source=args.equalization_source)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    provincial_path = output_dir / f"analysis_by_province_{args.model}_{args.year}.csv"
    summary_path = output_dir / f"analysis_summary_{args.model}_{args.year}.csv"

    result.provincial.to_csv(provincial_path, index=False)
    result.summary.to_csv(summary_path, index=False)

    map_path = output_dir / f"map_federal_net_change_per_capita_2026_{args.model}_{args.year}.html"
    plotted_map = cp.plot_metric_on_canada_map(
        provincial_df=result.provincial,
        metric_col="federal_net_change_per_capita_2026",
        output_path=map_path,
        data_dir=Path(__file__).resolve().parent / "data",
        title=f"Benefit of Equalization per Capita, {args.year} (2026 $)<br>{model.definition}",
    )

    if parser.parse_args().plot_raw_equalization:
        raw_map_path = output_dir / f"map_raw_equalization_per_capita_{args.year}.html"
        raw_plotted_map = cp.plot_metric_on_canada_map(
            provincial_df=result.provincial,
            metric_col="equalization_per_capita_2026",
            output_path=raw_map_path,
            data_dir=Path(__file__).resolve().parent / "data",
            title=f"Raw Equalization per Capita, {args.year} (2026 $)",
        )
        if raw_plotted_map is not None:
            print(f"Wrote: {raw_plotted_map}")

    print(f"Analysis year: {result.year}")
    print(f"Equalization source: {result.equalization_source_used}")
    if result.policy_rate_unit == "percent":
        print(f"Policy rate: {result.policy_rate:.4%} ({result.policy_rate_unit})")
    else:
        print(f"Policy rate: {result.policy_rate:,.2f} ({result.policy_rate_unit})")
    print(f"CPI factor to 2026: {result.cpi_inflation_factor_to_2026:.6f}")
    print(f"Wrote: {provincial_path}")
    print(f"Wrote: {summary_path}")
    if plotted_map is not None:
        print(f"Wrote: {plotted_map}")


if __name__ == "__main__":
    main()

