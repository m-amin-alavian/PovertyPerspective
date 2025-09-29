from pathlib import Path
from typing import Callable
import itertools
import io

import panel as pn
import param
import polars as pl
import pandas as pd

from poverty_perspective.setup import directories

pn.extension("tabulator")

table_dir = Path("Data/IDL/household")

TABLES = {}
for path in table_dir.iterdir():
    columns = pl.scan_parquet(path).collect_schema().names()
    for col in ["Year", "ID"]:
        columns.remove(col)
    TABLES[path.stem] = columns
columns = list(itertools.chain.from_iterable(TABLES.values()))
columns.sort()
GROUPS = TABLES.copy()
GROUPS["All"] = columns

COLUMNS = {}

for table, cols in TABLES.items():
    for col in cols:
        COLUMNS[col] = table

class Column(param.Parameterized):
    group: str = param.Selector(default="All", objects=list(GROUPS.keys()) + ["Literal"])
    column_name: str = param.Selector(allow_None=True)
    value = param.Parameter()
    expression: pl.Expr = param.ClassSelector(class_=pl.Expr)

    @param.depends("group", on_init=True, watch=True)
    def update_column_options(self):
        if self.group == "Literal":
            self.param.column_name.objects = [""]
            self.column_name = ""
            return
        _options = GROUPS[self.group]
        self.param.column_name.objects = _options
        if self.column_name not in _options:
            self.column_name = _options[0]

    @param.depends("column_name", on_init=True, watch=True)
    def update_expression(self):
        if self.column_name:
            self.expression = pl.col(self.column_name)
        else:
            self.expression = pl.lit(self.value)


class VarableOperation(Column):
    operator: str = param.Selector(
        default="eq",
        objects={
            "=": "eq",
            "+": "add",
            "-": "sub",
            "×": "mul",
            "÷": "truediv",
        }
    )
    operation: Callable[[pl.Expr], pl.Expr] = param.Callable()

    @param.depends("expression", "operator", on_init=True, watch=True)
    def update_operation(self):
        def operation(col: pl.Expr) -> pl.Expr:
            return getattr(col, self.operator)(self.expression)
        self.operation =  operation



class Variable(Column):
    variable_name = param.String()
    aggregation_function = param.Selector(default="Weighted_Mean", objects=["Weighted_Mean"])
    operations: list[VarableOperation] = param.List(item_type=VarableOperation, allow_refs=True, nested_refs=True)
    column_names = param.List()
    variable_title = param.String()

    @param.depends("operations", on_init=True, watch=True)
    def _attach_operation_watchers(self):
        for op in self.operations:
            op.param.watch(self._on_operation_change, ["operator", "group", "column_name"])

    def _on_operation_change(self, *events):
        self.update_expression()
        self.update_column_names()

    @param.depends("column_name", on_init=True, watch=True)
    def update_column_names(self) -> None:
        names = [self.column_name]
        for op in self.operations:
            names.append(op.column_name)
        self.column_names = names

    @param.depends("column_name", "operations", "variable_name", on_init=True, watch=True)
    def update_expression(self):
        expression = pl.col(self.column_name)
        for op in self.operations:
            expression = expression.pipe(op.operation)
        if self.variable_name != "":
            expression = expression.alias(self.variable_name)
        self.expression = expression

    @param.depends("expression", on_init=True, watch=True)
    def update_variable_title(self):
        title = self.expression.meta.output_name()
        self.variable_title = title


class Filter(param.Parameterized):
    variable = param.ClassSelector(class_=Variable)
    operator = param.Selector()
    operand = param.ClassSelector(class_=Column)


class GroupbyColumn(Column):
    ...


class DataCollector(param.Parameterized):
    variables = param.List(item_type=Variable)
    column_names = param.List()
    tables = param.List()
    scan_schema = param.ClassSelector(class_=pl.LazyFrame)
    schema = param.ClassSelector(class_=pl.LazyFrame)
    result = param.DataFrame()

    @param.depends("variables", on_init=True, watch=True)
    def _attach_operation_watchers(self):
        for variable in self.variables:
            variable.param.watch(self._on_column_change, ["column_names"])
            variable.param.watch(self._on_expression_change, ["expression"])

    def _on_column_change(self, *event):
        self.update_column_names()

    def _on_expression_change(self, *event):
        self.update_schema()

    @param.depends("variables", on_init=True, watch=True)
    def update_column_names(self) -> None:
        names = []
        for variable in self.variables:
            names.extend(variable.column_names)
        self.column_names = names

    @param.depends("column_names", on_init=True, watch=True)
    def update_tables(self) -> None:
        self.tables = list(set(COLUMNS[c] for c in self.column_names if c))

    @param.depends("tables", on_init=True, watch=True)
    def update_scan_schema(self) -> None:
        if len(self.tables) == 0:
            return
        if len(self.tables) == 1:
            self.scan_schema = pl.scan_parquet(table_dir / f"{self.tables[0]}.parquet")
            return
        self.scan_schema = pl.concat(
            [
                pl.scan_parquet(table_dir / f"{table}.parquet")
                for table in self.tables
            ],
            how="align_full",
        )

    def run(self, *events) -> None:
        self.result = self.schema.collect().to_pandas()

    def get_excel_file(self) -> io.BytesIO:
        excel_file = io.BytesIO()
        if self.result is None:
            self.run()
        self.result.to_excel(excel_file, index=False)
        return excel_file


class MicroDataCollector(DataCollector):
    @param.depends("variables", on_init=True, watch=True)
    def update_schema(self) -> None:
        if self.scan_schema is None:
            return

        self.schema = (
            self.scan_schema
            .select(
                pl.col("Year", "ID"),
                *(variable.expression for variable in self.variables),
            )
        )



class VariableViewer(pn.viewable.Viewer):
    variable = param.ClassSelector(class_=Variable, default=Variable())

    def _operation_layout(self, operation: VarableOperation) -> pn.viewable.Viewable:
        remove_button = pn.widgets.Button(name="✖", button_type="danger", width=40)

        def _remove(event=None):
            # rebuild list without this operation
            self.variable.operations = [op for op in self.variable.operations if op is not operation]

        remove_button.on_click(_remove)

        return pn.Row(
            pn.widgets.Select.from_param(operation.param.operator, width=50),
            pn.widgets.Select.from_param(operation.param.group, width=200),
            pn.widgets.Select.from_param(operation.param.column_name, width=200),
            remove_button,
        )

    @pn.depends("variable.operations")
    def _operations_panel(self) -> pn.viewable.Viewable:
        def add_operation_function(event=None) -> None:
            self.variable.operations = self.variable.operations + [VarableOperation()]
        add_operation_button = pn.widgets.Button(name="➕ Add Operation")
        add_operation_button.on_click(add_operation_function)
        return pn.Column(
            "#### Operations",
            add_operation_button,
            *(self._operation_layout(op) for op in self.variable.operations)
        )

    def __panel__(self) -> pn.viewable.Viewable:

        main_column = pn.Row(
            pn.widgets.Select.from_param(self.variable.param.group, width=200),
            pn.widgets.Select.from_param(self.variable.param.column_name, width=200),
        )
        return pn.Column(
            "### Variable",
            self.variable.param.variable_name,
            # self.variable.param.expression,
            "#### Main Variable",
            main_column,
            pn.layout.Divider(),
            self._operations_panel,
        )


class MicroDataViewer(pn.viewable.Viewer):
    data_collector: MicroDataCollector = param.ClassSelector(class_=MicroDataCollector, default=MicroDataCollector())

    def _variable_layout(self, variable: Variable) -> pn.viewable.Viewable:
        def remove_variable_function(event=None):
            self.data_collector.variables = [
                v for v in self.data_collector.variables if v is not variable
            ]

        remove_button = pn.widgets.Button(name="❌ Remove", button_type="danger")
        remove_button.on_click(remove_variable_function)
        card = pn.Card(
            VariableViewer(variable=variable),
            header=pn.Row(
                pn.pane.Markdown(
                    variable.param.variable_title,
                    sizing_mode="stretch_width",
                    styles={"text-align": "left"}
                ),
                remove_button,
                sizing_mode="stretch_width",
            ),
            sizing_mode="stretch_width",
        )
        return card

    @pn.depends("data_collector.variables")
    def _variable_panel(self) -> pn.viewable.Viewable:
        def add_variable_function(event=None) -> None:
            self.data_collector.variables = self.data_collector.variables + [Variable()]
        add_variable_button = pn.widgets.Button(name="➕ Add Variable")
        add_variable_button.on_click(add_variable_function)
        col = pn.Column(
            "## Variables",
            add_variable_button,
        )
        for variable in self.data_collector.variables:
            col.extend([pn.layout.Divider(), self._variable_layout(variable)])
        return col

    def __panel__(self) -> pn.viewable.Viewable:
        run_button = pn.widgets.Button(name="Run")
        run_button.on_click(self.data_collector.run)
        controls = pn.Column(
            "# Micro Data Collector",
            run_button,
            pn.layout.Divider(),
            # self.data_collector.param.schema,
            self._variable_panel,
            height=1000,
            width=600,
        )
        table = pn.widgets.Tabulator(self.data_collector.param.result)
        return pn.Row(controls, table)


mdv = MicroDataViewer()

mdv.servable()
