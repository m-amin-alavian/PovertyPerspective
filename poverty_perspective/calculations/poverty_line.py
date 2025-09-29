from abc import abstractmethod
import logging

import param
import panel as pn
import pandas as pd
import polars as pl

import hbsir

from ..settings import defaults, directories, columns


class BasePovertyLine(param.Parameterized):
    years = param.Range(
        default=(defaults.available_years[-5], defaults.available_years[-1]),
        bounds=(defaults.available_years[0], defaults.available_years[-1]),
    )
    results: pl.DataFrame = param.ClassSelector(class_=pl.DataFrame)


class FixedValuePovertyLine(BasePovertyLine):
    _sources = {
        "None": [],
        "PPP_Conversion_Factor": ["IMF", "WB"],
    }
    reference_year = param.Number(
        1401,
        bounds=(defaults.available_years[0], defaults.available_years[-1]),
        step=1,
    )
    reference_value = param.Number(2.15)
    price_adjustment_system = param.Selector(
        default="PPP_Conversion_Factor",
        objects=_sources.keys(),
    )
    source = param.Selector(
        default="IMF",
        objects=_sources["PPP_Conversion_Factor"],
    )

    @param.depends("price_adjustment_system", watch=True)
    def update_source(self) -> None:
        _sources = self._sources[self.price_adjustment_system]
        self.param["source"] = _sources
        if self.source not in self._sources:
            self.source = _sources[0]

    @param.depends(
        "years",
        "reference_year",
        "reference_value",
        "price_adjustment_system",
        "source",
        watch=True,
        on_init=True,
    )
    def update_results(self) -> pl.DataFrame:
        logging.info("Update poverty line results")
        pppcf = hbsir.load_external_data("imf.ppp_conversion_factor")

        cpi = (
            hbsir.load_external_data("imf.inflation_us")
            .assign(CPI=lambda df: df["Inflation"].div(100).add(1).cumprod())
            .assign(CPI=lambda df: df["CPI"].div(df.set_index("Year")["CPI"][self.reference_year]))
        )

        annual_poverty_line = pl.from_pandas(
            pppcf
            .merge(cpi, on=["Year"])
            .assign(Real_PPP=lambda df: df["PPP_Conversion_Factor"] * df["CPI"])
            .assign(
                **{
                    columns.povetry_line:
                    lambda df: df["Real_PPP"] * self.reference_value * 30
                }
            )
            .loc[:, ["Year", columns.povetry_line]]
        )

        poverty_line = (
            pl.scan_parquet(directories.household_info)
            .filter(pl.col("Year").is_in(range(*self.years)))
            .select("Year", "ID")
            .join(annual_poverty_line.lazy(), on="Year")
            .collect()
        )

        self.results = poverty_line

    def __panel__(self) -> pn.viewable.Viewer:
        return pn.Column(
            self.param.price_adjustment_system,
            self.param.source,
            self.param.reference_value,
            self.param.reference_year,
        )
