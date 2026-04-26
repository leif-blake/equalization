import pandas as pd
from pathlib import Path


def _remove_numbers_and_strip(series):
    """Remove digits and surrounding whitespace from geography labels."""
    return series.astype(str).str.replace(r'\d+', '', regex=True).str.strip()


def import_inflation(filename):
    """
    Import CPI data from Bank of Canada format.

    Args:
        filename: Path to the CPI CSV file

    Returns:
        DataFrame with columns: date, V41690973 (Total CPI), and other CPI measures
    """
    # Bank of Canada format has metadata at top, actual data starts at line 26
    df = pd.read_csv(filename, skiprows=25)

    # Convert date column, handling any non-date values
    df['date'] = pd.to_datetime(df['date'], errors='coerce')

    # Remove rows where date conversion failed (like "REVISIONS" rows)
    df = df.dropna(subset=['date'])

    return df


def import_oas(filename):
    """
    Import Old Age Security (OAS) or Guaranteed Income Supplement (GIS) data.

    Args:
        filename: Path to the OAS/GIS CSV file

    Returns:
        DataFrame with columns: date, Province, GenFR, GenEN, Groupe d'age/Age group,
        Nombre de prestations/Number of benefits, Montant/Amount
    """
    df = pd.read_csv(filename)
    # Rename bilingual month column to 'date' and convert to datetime
    if 'Mois / Month' in df.columns:
        df = df.rename(columns={'Mois / Month': 'date'})
    df['date'] = pd.to_datetime(df['date'])
    # Remove numbers from province names
    if 'Province' in df.columns:
        df['Province'] = _remove_numbers_and_strip(df['Province'])
    return df


def import_population(filename):
    """
    Import population data from Statistics Canada format.

    Args:
        filename: Path to the population CSV file

    Returns:
        Long-format DataFrame with columns: date, province, population
    """
    # Statistics Canada format has metadata at top, headers at line 9
    df = pd.read_csv(filename, skiprows=8)

    # Remove the second header row (appears to contain "Persons")
    df = df[~df.iloc[:, 0].str.contains('Persons', na=False)]

    # Rename the geography column
    df = df.rename(columns={df.columns[0]: 'province'})

    # Remove numbers from province names
    df['province'] = _remove_numbers_and_strip(df['province'])

    # Melt from wide (province × quarter) to long format
    df = df.melt(id_vars='province', var_name='quarter', value_name='population')

    # Parse "Q1 2010" -> datetime; Q1=Jan, Q2=Apr, Q3=Jul, Q4=Oct
    quarter_to_month = {'Q1': 1, 'Q2': 4, 'Q3': 7, 'Q4': 10}

    def parse_quarter(q):
        parts = q.strip().split()
        month = quarter_to_month[parts[0]]
        year = int(parts[1])
        return pd.Timestamp(year=year, month=month, day=1)

    df['date'] = df['quarter'].apply(parse_quarter)
    df = df.drop(columns='quarter')

    # Remove commas from population values and convert to numeric
    df['population'] = pd.to_numeric(
        df['population'].astype(str).str.replace(',', '', regex=False), errors='coerce'
    )

    df = df[['date', 'province', 'population']].sort_values(['province', 'date']).reset_index(drop=True)
    return df


def import_transfers_monthly(filename):
    """
    Import monthly federal transfers data.

    Args:
        filename: Path to the monthly transfers CSV file

    Returns:
        DataFrame with columns: province, date, canada_health_transfer, canada_social_transfer,
        equalization, territorial_formula_financing
    """
    df = pd.read_csv(filename)
    df['date'] = pd.to_datetime(df['date'])
    # Remove numbers from province names
    if 'province' in df.columns:
        df['province'] = _remove_numbers_and_strip(df['province'])
    return df


def import_transfers_equalization_historical(filename):
    """
    Import historical equalization data (1958-2022) in wide format.

    Args:
        filename: Path to the equalization CSV file

    Returns:
        Long-format DataFrame with columns: date, province, equalization
    """
    # This file is tab-separated with special encoding
    # Read with no header, then manually set appropriate headers
    df = pd.read_csv(filename, sep='\t', encoding='utf-16-le', header=None)

    # The second row contains the actual year values (1958, 1959, etc.)
    year_row = df.iloc[1]

    # Use second row as column names
    df.columns = year_row
    df = df.iloc[2:]  # Skip the first two header rows

    # Rename the first column to province
    first_col = df.columns[0]
    df = df.rename(columns={first_col: 'province'})

    # Remove numbers from province names
    df['province'] = _remove_numbers_and_strip(df['province'])

    # Melt from wide (province × year) to long format
    df = df.melt(id_vars='province', var_name='year', value_name='equalization')

    # Convert year column to datetime (Jan 1 of that year)
    df['date'] = pd.to_datetime(df['year'].astype(str), format='%Y')
    df = df.drop(columns='year')

    # Normalize thousands separators so values like "1,234" parse correctly
    df['equalization'] = pd.to_numeric(
        df['equalization'].astype(str).str.replace(',', '', regex=False),
        errors='coerce'
    )

    df = df[['date', 'province', 'equalization']].sort_values(['province', 'date']).reset_index(drop=True)
    return df


def import_corporate_income(filename):
    """
    Import corporate tax data from Open Government Table 10 format.

    Both the 2013-2018 and 2018-2023 files are supported. Column headers may
    contain a units suffix (e.g. "2018 (Thousands of Dollars)") which is
    stripped automatically.

    Args:
        filename: Path to the corporate income CSV file

    Returns:
        Long-format DataFrame with columns: date, province, corporate_tax
    """
    df = pd.read_csv(filename)

    # Rename jurisdiction column to province
    df = df.rename(columns={df.columns[0]: 'province'})

    # Remove numbers from province names
    df['province'] = _remove_numbers_and_strip(df['province'])

    # Strip any trailing "(…)" unit annotation from year column headers
    df.columns = [col.split('(')[0].strip() for col in df.columns]

    # Melt from wide (province × year) to long format
    df = df.melt(id_vars='province', var_name='year', value_name='corporate_tax')

    # Convert year to datetime (Jan 1 of that year)
    df['date'] = pd.to_datetime(df['year'].astype(str), format='%Y')
    df = df.drop(columns='year')

    # Convert tax values to numeric
    df['corporate_tax'] = pd.to_numeric(df['corporate_tax'], errors='coerce')

    df = df[['date', 'province', 'corporate_tax']].sort_values(['province', 'date']).reset_index(drop=True)
    return df


def import_personal_income(filename):
    """
    Import personal income tax statistics data.

    Args:
        filename: Path to the personal income CSV file (individual_tax_YYYY_table_N.csv)

    Returns:
        DataFrame with columns: date, province, and one column per tax bracket.
        The year is extracted from the filename.
    """
    # Extract tax year from filename (e.g. individual_tax_2022_table_1.csv -> 2022)
    stem = Path(filename).stem  # e.g. "individual_tax_2022_table_1"
    year = next((int(p) for p in stem.split('_') if p.isdigit() and len(p) == 4), None)

    # Header row is the tax bracket row (line 5 in source files).
    df = pd.read_csv(filename, skiprows=4)

    # First column is province label but may be unnamed depending on source export.
    province_col = df.columns[0]
    df = df.rename(columns={province_col: 'province'})

    # Remove the duplicate section label row (e.g. "Province or Territory").
    df = df[~df['province'].astype(str).str.contains('Province', case=False, na=False)]
    df = df[df['province'].notna()]

    # Remove numbers from province names
    df['province'] = _remove_numbers_and_strip(df['province'])

    # Convert value columns to numeric.
    for col in df.columns:
        if col != 'province':
            df[col] = pd.to_numeric(df[col], errors='coerce')

    # Add year/date extracted from filename.
    df.insert(0, 'date', pd.Timestamp(year=year, month=1, day=1) if year else pd.NaT)

    return df


def import_data(filename):
    """
    Auto-detect and import data file based on filename or path.

    Args:
        filename: Path to the data file

    Returns:
        DataFrame with appropriate preprocessing applied
    """
    filename_lower = filename.lower()

    # Determine data type based on filename and location
    if 'cpi' in filename_lower or 'inflation' in filename_lower:
        return import_inflation(filename)
    elif 'oas' in filename_lower or 'gis' in filename_lower:
        return import_oas(filename)
    elif 'population' in filename_lower:
        return import_population(filename)
    elif 'monthly_transfers' in filename_lower:
        return import_transfers_monthly(filename)
    elif 'equalization_by_province' in filename_lower or 'equalization' in filename_lower and 'monthly' not in filename_lower:
        return import_transfers_equalization_historical(filename)
    elif 'corporate' in filename_lower:
        return import_corporate_income(filename)
    elif 'individual_tax' in filename_lower or 'personal_income' in filename_lower:
        return import_personal_income(filename)
    elif 'canada_transfers' in filename_lower:
        return import_transfers_monthly(filename)
    else:
        # Default to standard CSV import
        return pd.read_csv(filename)

