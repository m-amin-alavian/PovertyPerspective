from abc import abstractmethod
import logging

import param
import panel as pn

import polars as pl

from ..settings import defaults, directories, columns
from . import poverty_line, welfare_measure


class PovertyStatusBase(param.Parameterized):
    years = param.Range(
        default=(defaults.available_years[-5], defaults.available_years[-1]),
        bounds=(defaults.available_years[0], defaults.available_years[-1]),
    )
    results: pl.DataFrame = param.ClassSelector(class_=pl.DataFrame)


class UnidimensionalPovertyStatus(PovertyStatusBase):
    poverty_line_type = param.Selector(
        default="Fix Value",
        objects=["Fix Value"]
    )
    _poverty_line = param.ClassSelector(class_=poverty_line.BasePovertyLine, allow_refs=True)
    welfare_measure_type = param.Selector(default="Default", objects=["Default"])
    _welfare_measure = param.ClassSelector(class_=welfare_measure.BaseWelfareMeasure, allow_refs=True)

    def __init__(self, **params):
        super().__init__(**params)
        self.update_poverty_line()
        self.update_welfare_measure()
        self.update_results()

    @param.depends("years", "poverty_line_type", watch=True)
    def update_poverty_line(self) -> None:
        logging.info("Update poverty line")
        self._poverty_line = poverty_line.FixedValuePovertyLine(years=self.years)

    @param.depends("years", "welfare_measure_type", watch=True)
    def update_welfare_measure(self) -> None:
        logging.info("Update welfare measure")
        self._welfare_measure = welfare_measure.WelfareMeasure(years=self.years)

    def calculation(self) -> pl.DataFrame:
        return (
            self._welfare_measure.results
            .join(self._poverty_line.results, on=["Year", "ID"])
            .with_columns(
                pl.col(columns.equivalized_welfare)
                .truediv(pl.col(columns.povetry_line))
                .alias(columns.welfare_ratio)
            )
            .with_columns(
                pl.col(columns.welfare_ratio).lt(1)
                .alias(columns.poverty_status)
            )
        )

    @param.depends("_poverty_line.param", "_welfare_measure.param ", watch=True)
    def update_results(self) -> None:
        if self._poverty_line is None:
            return
        if self._welfare_measure is None:
            return
        logging.info("Calculating Results")
        self.results = (
            self.calculation()
            # .select("Year", "ID", columns.poverty_status)
        )

    def __panel__(self) -> pn.viewable.Viewer:
        return pn.Column(
            self.param.years,
            self.param.welfare_measure_type,
            pn.Card(self._welfare_measure),
            self.param.poverty_line_type,
            pn.Card(
                self._poverty_line,
                title=f"{self.poverty_line_type} Poverty Line Settings",
            ),
        )


class MultidimensionalPovertyStatus(PovertyStatusBase): ...


class PovertyStats(param.Parameterized):
    poverty_status: PovertyStatusBase = param.ClassSelector(class_=PovertyStatusBase, allow_refs=True, nested_refs=True)

    # @pn.cache
    @param.depends("poverty_status.results")
    def poverty_rate(self) -> pl.DataFrame:
        return (
            self.poverty_status.results.lazy()
            .join(pl.scan_parquet(directories.household_info), on=["Year", "ID"])
            .group_by(["Year"])
            .agg(
                pl.col(columns.poverty_status).mul(pl.col("Weight")).sum()
                .truediv(pl.col("Weight").sum())
                .mul(100)
                .alias("Poverty_Rate")
            )
            .sort("Year")
            .collect()
        )
