import param
import panel as pn
import polars as pl

from microdata import Column, Variable, VariableViewer, Filter, DataCollector


class GroupbyVariable(Variable):
    ...


class AggregationPipeLine(DataCollector):
    filters = param.List(item_type=Filter)
    groupby_variables = param.List(item_type=GroupbyVariable)

    @param.depends("variables", "groupby_variables", on_init=True, watch=True)
    def _attach_operation_watchers(self):
        for variable in self.variables:
            variable.param.watch(self._on_column_change, ["column_names"])
            variable.param.watch(self._on_expression_change, ["expression"])
        for variable in self.groupby_variables:
            variable.param.watch(self._on_column_change, ["column_names"])
            variable.param.watch(self._on_expression_change, ["expression"])

    @param.depends("variables", "groupby_variables", on_init=True, watch=True)
    def update_column_names(self) -> None:
        names = ["Weight"]
        for variable in self.variables:
            names.extend(variable.column_names)
        for variable in self.groupby_variables:
            names.extend(variable.column_names)
        self.column_names = names

    @param.depends("variables", "groupby_variables", on_init=True, watch=True)
    def update_schema(self) -> None:
        if self.scan_schema is None:
            return

        self.schema = (
            self.scan_schema
            .group_by("Year", *(variable.expression for variable in self.groupby_variables))
            .agg(
                *(
                    variable.expression.dot(pl.col("Weight")).truediv(pl.col("Weight").sum())
                    for variable in self.variables
                ),
            )
            .sort("Year", *(variable.variable_title for variable in self.groupby_variables))
        )


class AggregationViewer(pn.viewable.Viewer):
    pipeline: AggregationPipeLine = param.ClassSelector(class_=AggregationPipeLine, default=AggregationPipeLine())

    def _variable_layout(self, variable: Variable, remove_variable_function) -> pn.viewable.Viewable:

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

    @pn.depends("pipeline.variables")
    def _variable_panel(self) -> pn.viewable.Viewable:
        def add_variable_function(event=None) -> None:
            self.pipeline.variables = self.pipeline.variables + [Variable()]
        def remove_variable_function(event=None):
            self.pipeline.variables = [
                v for v in self.pipeline.variables if v is not variable
            ]

        add_variable_button = pn.widgets.Button(name="➕ Add Variable")
        add_variable_button.on_click(add_variable_function)
        col = pn.Column(
            "## Variables",
            add_variable_button,
        )
        for variable in self.pipeline.variables:
            col.extend([pn.layout.Divider(), self._variable_layout(variable, remove_variable_function)])
        return col

    @pn.depends("pipeline.groupby_variables")
    def _groupby_variable_panel(self) -> pn.viewable.Viewable:
        def add_variable_function(event=None) -> None:
            self.pipeline.groupby_variables = self.pipeline.groupby_variables + [GroupbyVariable()]
        def remove_variable_function(event=None):
            self.pipeline.groupby_variables = [
                v for v in self.pipeline.groupby_variables if v is not variable
            ]

        add_variable_button = pn.widgets.Button(name="➕ Add Variable")
        add_variable_button.on_click(add_variable_function)
        col = pn.Column(
            "## Groupby Variables",
            add_variable_button,
        )
        for variable in self.pipeline.groupby_variables:
            col.extend([pn.layout.Divider(), self._variable_layout(variable, remove_variable_function)])
        return col

    def __panel__(self) -> pn.viewable.Viewable:
        run_button = pn.widgets.Button(name="Run")
        run_button.on_click(self.pipeline.run)
        download_button = pn.widgets.FileDownload(
            callback=pn.bind(self.pipeline.get_excel_file),
            filename="results.xlsx",
            button_type="success",
        )
        controls = pn.Column(
            "# Aggregation Pipeline",
            pn.Row(
                run_button,
                pn.Spacer(sizing_mode="stretch_width"),
                download_button,
            ),
            pn.layout.Divider(),
            # self.data_collector.param.schema,
            self._variable_panel,
            pn.layout.Divider(),
            self._groupby_variable_panel,
            height=1000,
            width=600,
        )
        table = pn.widgets.Tabulator(self.pipeline.param.result, show_index=False)
        return pn.Row(controls, table)


av = AggregationViewer()

av.servable()

