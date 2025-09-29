from abc import abstractmethod
import param
import panel as pn

import polars as pl

from ..settings import defaults, directories, columns


class BaseWelfareMeasure(param.Parameterized):
    years = param.Range(
        default=(defaults.available_years[-5], defaults.available_years[-1]),
        bounds=(defaults.available_years[0], defaults.available_years[-1]),
    )
    results: pl.DataFrame = param.ClassSelector(class_=pl.DataFrame)
    

class WelfareMeasure(BaseWelfareMeasure):
    measure_name = param.Selector(
        default=defaults.welfare_measures[0],
        objects=defaults.welfare_measures,
    )
    equivalence_scale = param.Selector(
        default=defaults.equivalence_scales[0],
        objects=defaults.equivalence_scales,
    )

    @pn.cache
    @param.depends("years", "measure_name")
    def household_measure_values(self) -> pl.DataFrame:
        return (
            pl.scan_parquet(directories.welfare_measures)
            .filter(pl.col("Year").is_in(range(*self.years)))
            .rename({self.measure_name: columns.welfare_measure})
            .select("Year", "ID", columns.welfare_measure)
            .collect()
        )

    @pn.cache
    @param.depends("years", "equivalence_scale")
    def equivalence_scale_values(self) -> pl.DataFrame:
        return (
            pl.scan_parquet(directories.equivalence_scales)
            .filter(pl.col("Year").is_in(range(*self.years)))
            .rename({self.equivalence_scale: columns.equivalence_scale})
            .select("Year", "ID", columns.equivalence_scale)
            .collect()
        )

    def calculation(self):
        return (
            self.household_measure_values()
            .join(self.equivalence_scale_values(), on=["Year", "ID"])
            .with_columns(
                pl.col(columns.welfare_measure)
                .truediv(12)
                .truediv(pl.col(columns.equivalence_scale))
                .alias(columns.equivalized_welfare)
            )
        )

    @param.depends("household_measure_values", "equivalence_scale_values", watch=True, on_init=True)
    def update_results(self) -> pl.DataFrame:
        self.results = (
            self.calculation()
            .select("Year", "ID", columns.equivalized_welfare)
        )
    
    def __panel__(self) -> pn.viewable.Viewer:
        return pn.Column(
            self.param.measure_name,
            self.param.equivalence_scale,
        )
