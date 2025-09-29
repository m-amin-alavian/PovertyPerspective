import shutil

import polars as pl

import hbsir
from bssir.api import _Years

from .settings import directories


def _setup_food_data(years: _Years) -> None:
    (
        hbsir.load_table("food", years=years)
        .pipe(hbsir.add_classification, name="nnftri_foods")
        .astype({"Item": "category"})
        .to_parquet(directories.food_data, partition_cols=["Year"])
    )


def _setup_household_information(years: _Years) -> None:
    (
        hbsir.load_table("Season", years=years)
        .merge(hbsir.load_table("Weight", years=years), on=["Year", "ID"])
        .pipe(hbsir.add_attribute, "Urban_Rural")
        .pipe(hbsir.add_attribute, "Province")
        .pipe(hbsir.add_attribute, "County")
        .assign(
            Season=lambda df:
            df["Season"]
            .astype("category")
            .cat.rename_categories({
                "Spring": "1",
                "Summer": "2",
                "Autumn": "3",
                "Winter": "4",
            })
        )
        .astype(
            {
                "Season": "Int8",
                "Urban_Rural": "category",
                "Province": "category",
                "County": "category",
            }
        )
        .to_parquet(directories.household_info, partition_cols=["Year"])
    )


def _setup_recommended_volumes() -> None:
    (
        hbsir.load_table("food")
        .pipe(
            hbsir.add_classification,
            name="nnftri_foods",
            aspects=["item_key", "daily_recommended_volume", "daily_recommended_volume_economic"],
            column_names=["Item", "Daily_Recommended_Volume", "Daily_Recommended_Volume_Economic"],
        )
        .sort_values("Commodity_Code")
        .loc[:, ["Item", "Daily_Recommended_Volume", "Daily_Recommended_Volume_Economic"]]
        .astype({"Item": "category"})
        .dropna()
        .drop_duplicates()
        .reset_index(drop=True)
        .to_parquet(directories.recommended_volumes)
    )


def _setup_calorie_requirements():
    return (
        pl.read_csv("metadata/calorie_requirements.csv")
        .with_columns(
            pl.col("Calorie_Requirement")
            .truediv(
                pl.col("Calorie_Requirement")
                .filter(pl.col("Age").eq("Average").and_(pl.col("Sex").eq("Average")))
                .first()
            )
            .alias("Calorie_Equivalence_Scale")
        )
        .filter(pl.col("Age").eq("Average").or_(pl.col("Sex").eq("Average")).not_())
        .with_columns(pl.col("Age").str.split("-"))
        .with_columns(
            pl.int_ranges(
                pl.col("Age").list.get(0).cast(pl.Int16),
                pl.col("Age").list.get(1).cast(pl.Int16).add(1),
            )
            .alias("Age")
        )
        .cast({"Sex": pl.Categorical})
        .explode("Age")
        .sort("Age", "Sex")
        .write_parquet(directories.calorie_requirements)
    )


def _setup_equivalence_scales(years: _Years) -> None:
    (
        hbsir.load_table("members_properties", years=years)
        .merge(
            pl.read_parquet(directories.calorie_requirements).to_pandas(),
            on=["Age", "Sex"],
        )
        .groupby(["Year", "ID"], as_index=False)[["Calorie_Equivalence_Scale"]].sum()
        .merge(
            hbsir.load_table("Equivalence_Scale", years=years),
            on=["Year", "ID"],
        )
        .to_parquet(directories.equivalence_scales, partition_cols=["Year"])
    )


def _setup_expenditure(years: _Years) -> None:
    (
        hbsir.load_table("Expenditures", years=years)
        .pipe(hbsir.add_classification, name="Food_NonFood")
        .groupby(["Year", "ID", "Food_NonFood"])["Gross_Expenditure"].sum()
        .unstack(-1)
        .assign(
            Total=lambda df:
            df[["Food", "NonFood"]].fillna(0).sum(axis="columns")
        )
        .reset_index()
        .rename_axis(columns=None)
        .to_parquet(directories.expenditure, partition_cols=["Year"])
    )


def _setup_welfare_measures(years: _Years) -> None:
    (
        hbsir.load_table("Total_Expenditure", years)
        .merge(
            hbsir.load_table("Total_Income", years),
            on=["Year", "ID"],
            how="outer",
        )
        .to_parquet(directories.welfare_measures, partition_cols=["Year"])
    )


def setup_inputs(years: _Years = "83-03", update_hbsir: bool = False) -> None:
    hbsir.setup(years, method="download_cleaned", replace=update_hbsir)
    shutil.rmtree(directories.inputs, ignore_errors=True)
    _setup_food_data(years)
    _setup_household_information(years)
    _setup_recommended_volumes()
    _setup_calorie_requirements()
    _setup_equivalence_scales(years)
    _setup_expenditure(years)
    _setup_welfare_measures(years)
