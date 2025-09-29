from pathlib import Path

import param



class Directories:
    base = Path("Data") / "POVPRS"
    inputs = base / "Inputs"

    food_data = inputs / "food.parquet"
    household_info = inputs / "household_information.parquet"
    recommended_volumes = inputs / "recommended_volume.parquet"
    calorie_requirements = inputs / "calorie_requirements.parquet"
    equivalence_scales = inputs / "equivalence_scales.parquet"
    expenditure = inputs / "expenditure.parquet"
    welfare_measures = inputs / "welfare_measures.parquet"

    @classmethod
    def init(cls):
        cls.base.mkdir(parents=True, exist_ok=True)
        cls.inputs.mkdir(parents=True, exist_ok=True)



class Columns(param.Parameterized):
    welfare_ratio: str = param.String("Welfare_Ratio")
    poverty_status: str = param.String("Poverty_Status")

    povetry_line: str = param.String("Poverty_Line")
    welfare_measure: str = param.String("Welfare_Measure")
    equivalence_scale: str = param.String("Equivalence_Scale")
    equivalized_welfare: str = param.String("Equivalized_Welfare")


class Defaults():
    available_years = tuple(range(1383, 1404))
    welfare_measures = [
        "Net_Expenditure",
        "Gross_Expenditure",
        "Income",
    ]
    equivalence_scales = [
        "Per_Capita",
        "OECD_Modified",
        "OECD",
        "Square_Root",
        "Household",
    ]


directories = Directories()
columns = Columns()
defaults = Defaults()
