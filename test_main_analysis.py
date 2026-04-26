from main_analysis import CorporateIncomeTaxModel, run_analysis


def smoke_test_year(year: int) -> None:
    result = run_analysis(year=year, model=CorporateIncomeTaxModel(), equalization_source="auto")

    required_cols = {
        "province",
        "equalization_nominal",
        "baseline_metric",
        "metric_reduction_nominal",
        "federal_net_change_nominal",
        "population_year_avg",
        "federal_net_change_per_capita_nominal",
        "equalization_2026",
        "federal_net_change_2026",
    }
    missing = required_cols - set(result.provincial.columns)
    assert not missing, f"Missing expected columns: {missing}"
    assert len(result.provincial) == 10


if __name__ == "__main__":
    smoke_test_year(2022)
    smoke_test_year(2024)
    print("main_analysis smoke tests passed")

