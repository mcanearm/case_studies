# Prepare the birth count and other related data for analysis.

import pandas as pd
import numpy as np
import polars as pl
import os
from pathlib import Path

# Path to the data files
pa = Path(__file__).resolve().parent / "data"

# Create a long form version of the birth data.
dl = []
for y in range(2011, 2021):
    bname = "%4d.txt.gz" % y
    da = pd.read_csv(pa / bname, delimiter="\t", dtype={"County Code": object})
    da = da[["County", "County Code", "Births"]]
    da["year"] = y
    dl.append(da)
births = pd.concat(dl)
births = births.rename({"County Code": "FIPS"}, axis=1)
births["Births"] = pd.to_numeric(births.Births, errors="coerce")
births = births.dropna()
births = births[~births["County"].str.contains("Unidentified")]

# Read the SEER county demographics (1990-2024, ~22M fixed-width rows).
# pd.read_fwf on this file takes minutes.  Polars has no fixed-width
# reader, so we read each line as a single string column and slice out
# the fields (~2 seconds).
# Layout: http://seer.cancer.gov/popdata/popdic.html
# (field name: (offset, width))
seer_spec = {"year": (0, 4), "StateFIPS": (6, 2), "CountyFIPS": (8, 3),
             "Race": (13, 1), "Origin": (14, 1), "Sex": (15, 1),
             "Age": (16, 2), "Population": (18, 8)}
demog_long = (
    pl.read_csv(pa / "us.1990_2024.20ages.adjusted.txt.gz", has_header=False,
                new_columns=["line"], separator="\x1f", quote_char=None,
                schema_overrides={"line": pl.String})
    .lazy()
    .select([pl.col("line").str.slice(o, n).alias(k) for k, (o, n) in seer_spec.items()])
    .with_columns(pl.col("year", "Race", "Origin", "Sex", "Age", "Population").cast(pl.Int64))
    # Keep only the years covered by the birth data
    .filter(pl.col("year").is_between(2011, 2020))
    .with_columns(
        # FIPS code that matches the FIPS code in the birth data
        FIPS=pl.concat_str("StateFIPS", "CountyFIPS"),
        # Recode to more interpretable text labels
        Race=pl.col("Race").replace_strict({1: "W", 2: "B", 3: "N", 4: "A"}),  # White/Black/Native/Asian
        Origin=pl.col("Origin").replace_strict({0: "N", 1: "H"}),  # Non-Hispanic/Hispanic
        Sex=pl.col("Sex").replace_strict({1: "M", 2: "F"}),  # Male/Female
    )
    .select("year", "FIPS", "Race", "Origin", "Sex", "Age", "Population")
    .collect()
    .to_pandas()
)

# Total population per county and year
pop_year = demog_long.groupby(["FIPS", "year"])["Population"].sum().reset_index()

# The demographic profile used below is from 2016 (as in the original analysis)
demog = demog_long.loc[demog_long["year"] == 2016].drop(columns="year")

# The overall population per county
pop = demog.groupby("FIPS")["Population"].sum().reset_index()

# Pivot to put the age bands in the columns
demog = demog.pivot(
    index="FIPS", columns=["Race", "Origin", "Sex", "Age"], values="Population"
)

# Age group labels
age_groups = [
    "0",
    "1-4",
    "5-9",
    "10-14",
    "15-19",
    "20-24",
    "25-29",
    "30-34",
    "35-39",
    "40-44",
    "45-49",
    "50-54",
    "55-59",
    "60-64",
    "65-69",
    "70-74",
    "75-79",
    "80-84",
    "85-89",
    "90+",
]

na = demog.columns.tolist()
demog.columns = ["%s_%s_%s_%d" % tuple(x) for x in na]

# Replace missing demographic values with 0.
demog = demog.fillna(0)

# Get the Rural/Urban Continuity Codes (RUCC)
rucc = pd.read_excel(pa / "ruralurbancodes2013.xls", sheet_name=None)
rucc = rucc["Rural-urban Continuum Code 2013"]
rucc = rucc[["FIPS", "RUCC_2013"]]
rucc["FIPS"] = ["%05d" % x for x in rucc.FIPS]

# Get the ADI values, need to aggregate from zip code to county code
fname = "US_2022_ADI_Census_Block_Group_v4_0_1.csv.gz"
dt = {"FIPS": str, "ADI_NATRANK": str}
adi = pd.read_csv(pa / fname, usecols=["FIPS", "ADI_NATRANK"], dtype=dt)
adi["ADI_NATRANK"] = pd.to_numeric(adi["ADI_NATRANK"], errors="coerce")
adi["FIPS5"] = [x[0:5] for x in adi["FIPS"]]
adi = adi.groupby("FIPS5")["ADI_NATRANK"].agg("median")
