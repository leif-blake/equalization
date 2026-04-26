import requests
from bs4 import BeautifulSoup
import pandas as pd
import re

URL = "https://www.canada.ca/en/department-finance/programs/federal-transfers/major-federal-transfers-monthly-payments-made-to-provinces-territories.html"

def clean_header(text):
    text = text.strip().lower()
    text = re.sub(r"\s+", " ", text)

    mapping = {
        "province or territory": "province",
        "payment date": "date",
        "canada health transfer deductions": "canada_health_transfer_deductions",
        "canada health transfer reimbursements": "canada_health_transfer_reimbursements",
        "canada health transfer": "canada_health_transfer",
        "canada social transfer": "canada_social_transfer",
        "equalization": "equalization",
        "territorial formula financing": "territorial_formula_financing",
    }

    for key, val in mapping.items():
        if key in text:
            return val

    return text.title()


def scrape():
    res = requests.get(URL)
    res.raise_for_status()

    soup = BeautifulSoup(res.text, "html.parser")

    data_rows = []

    # Find all tables and their corresponding headers
    for table in soup.find_all("table"):
        # Extract headers
        all_rows = table.find_all("tr")
        if len(all_rows) < 2:
            continue
        header_cells = all_rows[1].find_all(["th"])
        headers = [clean_header(th.get_text()) for th in header_cells]
        # Remove duplicate headers due to formatting problems on page
        headers = list(dict.fromkeys(headers))

        # df headers
        df_cols = [
            "province",
            "date",
            "canada_health_transfer",
            "canada_social_transfer",
            "equalization",
            "territorial_formula_financing",
        ]

        # We don't always have the province header
        expected_cols = df_cols[1:]

        # Use headers to check for correct table type
        headers_match = True
        for expected_col in expected_cols:
            if expected_col not in headers:
                headers_match = False
                break

        if not headers_match:
            continue

        last_province = ""

        # Extract rows. There are 2 header rows to each data table
        for tr in all_rows[2:]:
            # Include headers as well for province name in first column
            tds = [td.get_text(strip=True).replace(",", "") for td in tr.find_all(["th", "td"])]

            if not tds:
                continue

            # Exclude Total rows
            if tds[0] == "Total":
                continue

            # if "27780117" in tds:
            #     breakpoint()

            # If province is empty, use the previous province name
            # The table is organized with multiple rows for a given province, but without repeating the header
            if tds[0] == "":
                tds[0] = last_province
            else:
                last_province = tds[0]

            if len(tds) < len(df_cols):
                print(f"Unexpected number of columns found: {tds}")
                continue
            row_dict = {col: "" for col in df_cols}
            row_dict['province'] = tds[0]
            for i, value in enumerate(tds):
                if i == 0:
                    continue
                if i < len(headers):
                    col = headers[i]
                    if col in row_dict:
                        row_dict[col] = value
            data_rows.append(row_dict)

    df = pd.DataFrame(data_rows)

    # Convert strings to numeric values where possible
    df['date'] = pd.to_datetime(df['date'])
    df['canada_health_transfer'] = df['canada_health_transfer'].str.replace(r'\s', '', regex=True)
    df['canada_health_transfer'] = pd.to_numeric(df['canada_health_transfer'], errors='coerce')
    df['canada_social_transfer'] = df['canada_social_transfer'].str.replace(r'\s', '', regex=True)
    df['canada_social_transfer'] = pd.to_numeric(df['canada_social_transfer'], errors='coerce')
    df['equalization'] = df['equalization'].str.replace(r'\s', '', regex=True)
    df['equalization'] = pd.to_numeric(df['equalization'], errors='coerce')
    df['territorial_formula_financing'] = df['territorial_formula_financing'].str.replace(r'\s', '', regex=True)
    df['territorial_formula_financing'] = pd.to_numeric(df['territorial_formula_financing'], errors='coerce')

    return df


if __name__ == "__main__":
    df = scrape()

    # Save CSV
    filename = "monthly_transfers_by_province_2023-2026.csv"
    df.to_csv(filename, index=False)

    print(df.head())
    print(f"\nSaved {len(df)} rows to {filename}")
