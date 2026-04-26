#!/usr/bin/env python
"""Test script for data import functions."""

from data_import import *
import os

print("=" * 60)
print("COMPREHENSIVE DATA IMPORT FUNCTION TEST")
print("=" * 60)

# Test all import functions
tests = [
    ("Inflation (CPI Monthly)", "import_inflation", "data/inflation/cpi_monthly.csv"),
    ("OAS Data", "import_oas", "data/oas/oas_by_age_gender_province_2022-2025.csv"),
    ("Population", "import_population", "data/population/population_2010-2026.csv"),
    ("Monthly Transfers", "import_transfers_monthly", "data/transfers/monthly_transfers_by_province_2023-2026.csv"),
    ("Historical Equalization", "import_transfers_equalization_historical", "data/transfers/equalization_by_province_1958-2022.csv"),
    ("Personal Income (2022)", "import_personal_income", "data/personal_income/individual_tax_2022_table_1.csv"),
    ("GIS Data", "import_oas", "data/oas/gis_by_age_gender_province_2022-2025.csv"),
]

results = []
for test_name, func_name, filepath in tests:
    try:
        func = eval(func_name)
        df = func(filepath)
        results.append((test_name, "✓ PASS", df.shape, list(df.columns[:3])))
        print(f"✓ {test_name:<35} | Shape: {df.shape} | Columns: {list(df.columns[:2])}")
    except Exception as e:
        results.append((test_name, "✗ FAIL", str(e)[:50], ""))
        print(f"✗ {test_name:<35} | Error: {str(e)[:50]}...")

print("\n" + "=" * 60)
print("AUTO-DETECT FUNCTION TEST")
print("=" * 60)

# Test auto-detect function
auto_tests = [
    ("CPI", "data/inflation/cpi_monthly.csv"),
    ("OAS", "data/oas/oas_by_age_gender_province_2022-2025.csv"),
    ("Monthly Transfers", "data/transfers/monthly_transfers_by_province_2023-2026.csv"),
    ("Personal Income", "data/personal_income/individual_tax_2024_table_3.csv"),
]

for test_name, filepath in auto_tests:
    try:
        df = import_data(filepath)
        print(f"✓ {test_name:<35} | Shape: {df.shape} | Type: {type(df).__name__}")
    except Exception as e:
        print(f"✗ {test_name:<35} | Error: {str(e)[:50]}...")

print("\n" + "=" * 60)
print("TEST SUMMARY")
print("=" * 60)
passed = sum(1 for r in results if "PASS" in r[1])
failed = sum(1 for r in results if "FAIL" in r[1])
print(f"Passed: {passed}/{len(results)}")
print(f"Failed: {failed}/{len(results)}")

