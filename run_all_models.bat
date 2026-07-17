@echo off
python main_analysis.py --year 2022 --model corporate_income_tax --plot_raw_equalization
python main_analysis.py --year 2022 --model personal_top_bracket_tax
python main_analysis.py --year 2022 --model tax_filers_flat_transfer
python main_analysis.py --year 2022 --model population_flat_transfer
python main_analysis.py --year 2022 --model oas_even_increase --group_nt_nu