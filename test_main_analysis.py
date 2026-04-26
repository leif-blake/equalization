from main_analysis import PROVINCES, _build_model, run_analysis


def smoke_test_year(year: int, model_name: str) -> None:
    result = run_analysis(year=year, model=_build_model(model_name), equalization_source="auto")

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
    assert len(result.provincial) == len(PROVINCES)
    assert "policy_rate" in set(result.summary["metric"])
    assert "policy_rate_unit" in set(result.summary["metric"])


if __name__ == "__main__":
    models = [
        "corporate_income_tax",
        "personal_top_bracket_tax",
        "tax_filers_flat_transfer",
        "population_flat_transfer",
        "oas_even_increase",
    ]
    for model_name in models:
        smoke_test_year(2022, model_name)

    # Keep a second-year check for the default model.
    smoke_test_year(2024, "corporate_income_tax")
    print("main_analysis smoke tests passed")

