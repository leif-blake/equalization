# Who pays for Equalization?

In Canada, Equalization is a federal transfer program that provides financial support to provinces with lower fiscal capacity. This analysis makes comparisons between different theoretical tax cuts or spending increases a government could implement if the Equalization program were scrapped, and then calculates the net change in dollars flowing in and out of each Province.

## Main analysis script

Use `main_analysis.py` to run a modular scenario pipeline.

Available models:
- `corporate_income_tax`
- `personal_top_bracket_tax`
- `tax_filers_flat_transfer`
- `population_flat_transfer`
- `oas_even_increase`

Pipeline outputs include:
- Equalization by province for a chosen year (monthly or historical source)
- Total equalization and total model baseline metric
- Percent reduction implied by removing equalization
- Post-change federal inflow/outflow estimates
- Per-capita provincial impacts
- CPI-adjusted values in 2026 dollars

### Run

```powershell
python main_analysis.py --year 2022 --equalization-source auto --model corporate_income_tax
python main_analysis.py --year 2022 --equalization-source auto --model personal_top_bracket_tax
python main_analysis.py --year 2022 --equalization-source auto --model tax_filers_flat_transfer
python main_analysis.py --year 2022 --equalization-source auto --model population_flat_transfer
python main_analysis.py --year 2022 --equalization-source auto --model oas_even_increase
```

Outputs are written to `outputs/`:
- `analysis_by_province_<model>_<year>.csv`
- `analysis_summary_<model>_<year>.csv`
- `map_federal_net_change_2026_<model>_<year>.html`

## Smoke test

```powershell
python test_main_analysis.py
```
