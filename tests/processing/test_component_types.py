# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from contextlib import nullcontext
from importlib import import_module

import networkx as nx
import pytest
from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely.geometry import LineString
from shapely.geometry import Point

from dave_core.dave_structure import create_empty_dataset

component_types = import_module("dave_core.processing.component_types")


class _FakeDask:
    def __init__(self, obj):
        self.obj = obj

    def apply(self, func, *args, **kwargs):
        kwargs.pop("meta", None)
        return _FakeDask(self.obj.apply(func, *args, **kwargs))

    def compute(self):
        return self.obj


@pytest.fixture
def pandas_dask(monkeypatch):
    monkeypatch.setattr(
        component_types, "from_geopandas", lambda obj, npartitions=None: _FakeDask(obj)
    )
    monkeypatch.setattr(component_types, "create_tqdm_dask", lambda **kwargs: nullcontext())


def _empty_power_components():
    dataset = create_empty_dataset()
    return dataset


def _ren(bus, capacity):
    return GeoDataFrame(
        {"bus": [bus], "electrical_capacity_kw": [capacity]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )


def _conv(bus, capacity):
    return GeoDataFrame(
        {"bus": [bus], "electrical_capacity_kw": [capacity]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )


def test_node_gen_power_empty_components():
    dataset = _empty_power_components()

    assert component_types.node_gen_power(dataset, "node_0") == 0


def test_node_gen_power_sums_matching_plants():
    dataset = _empty_power_components()
    dataset.components_power.renewable_powerplants = _ren("node_0", 1000.0)
    dataset.components_power.conventional_powerplants = _conv("node_0", 500.0)

    assert component_types.node_gen_power(dataset, "node_0") == 1500.0
    assert component_types.node_gen_power(dataset, "other") == 0


def test_node_consum_power_empty_and_matching():
    dataset = _empty_power_components()
    assert component_types.node_consum_power(dataset, "node_0") == 0

    dataset.components_power.loads = GeoDataFrame(
        {"bus": ["node_0", "other"], "p_mw": [0.5, 1.0]},
        geometry=[Point(0, 0), Point(1, 1)],
        crs="EPSG:3035",
    )

    assert component_types.node_consum_power(dataset, "node_0") == 500.0
    assert component_types.node_consum_power(dataset, "missing") == 0


def test_descendant_line_power_forward_and_reverse():
    graph = nx.DiGraph()
    graph.add_edges_from([("a", "b"), ("b", "c")])
    nodes = DataFrame(
        {
            "dave_name": ["a", "b", "c"],
            "power_gen_kw": [1.0, 2.0, 3.0],
            "power_load_kw": [10.0, 20.0, 30.0],
        }
    )

    forward = component_types.descendant_line_power(graph, nodes, ("a", "b"))
    reverse = component_types.descendant_line_power(graph, nodes, ("b", "a"))

    assert forward == (5.0, 50.0)
    assert reverse == (5.0, 50.0)


def test_descendant_line_power_missing_line_raises():
    graph = nx.DiGraph()
    graph.add_edge("a", "b")
    nodes = DataFrame({"dave_name": ["a"], "power_gen_kw": [0.0], "power_load_kw": [0.0]})

    with pytest.raises(TypeError, match="Line is missing in graph"):
        component_types.descendant_line_power(graph, nodes, ("x", "y"))


def test_find_line_std_type_suitable_and_parallel():
    std_types = DataFrame(
        {
            "type": ["cs", "cs", "ol"],
            "max_power_kw": [100.0, 200.0, 300.0],
        },
        index=["cs_100", "cs_200", "ol_300"],
    )

    assert component_types.find_line_std_type(std_types, "cs", 50.0) == ("cs_100", 1)
    assert component_types.find_line_std_type(std_types, "ol", 900.0) == ("ol_300", 3)


def test_find_trafo_std_type_suitable_and_parallel():
    std_types = DataFrame(
        {"max_power_kva": [400.0, 630.0, 1000.0]},
        index=["trafo_400", "trafo_630", "trafo_1000"],
    )

    assert component_types.find_trafo_std_type(std_types, 500.0) == ("trafo_630", 1)
    assert component_types.find_trafo_std_type(std_types, 2500.0) == ("trafo_1000", 3)


def _lv_network(pandas_dask):
    dataset = create_empty_dataset()
    dataset.lv_data.lv_nodes = GeoDataFrame(
        {
            "dave_name": ["node_0", "node_1"],
            "node_type": ["mvlv_substation", "road_junction"],
        },
        geometry=[Point(0, 0), Point(1000, 0)],
        crs="EPSG:3035",
    )
    dataset.lv_data.lv_lines = GeoDataFrame(
        {
            "from_bus": ["node_0", "node_1"],
            "to_bus": ["node_1", "node_2"],
            "from_node": ["node_0", "node_1"],
            "to_node": ["node_1", "node_2"],
            "line_type": ["line_mvlv_transformer", "line_connection"],
        },
        geometry=[
            LineString([(0, 0), (1000, 0)]),
            LineString([(1000, 0), (2000, 0)]),
        ],
        crs="EPSG:3035",
    )
    dataset.lv_data.lv_nodes = GeoDataFrame(
        {
            "dave_name": ["node_0", "node_1", "node_2"],
            "node_type": ["mvlv_substation", "road_junction", "building_connection"],
        },
        geometry=[Point(0, 0), Point(1000, 0), Point(2000, 0)],
        crs="EPSG:3035",
    )
    return dataset


def test_calculate_line_types_lv(pandas_dask):
    dataset = _lv_network(pandas_dask)

    component_types.calculate_line_types_lv(dataset, ol_share=1.0)

    lines = dataset.lv_data.lv_lines
    assert {"power_gen_desc_kw", "power_load_desc_kw", "type", "std_type", "parallel"} <= set(
        lines.columns
    )
    assert set(lines["type"]) == {"ol"}


def test_calculate_line_types_lv_with_custom_standard_types(pandas_dask):
    dataset = _lv_network(pandas_dask)
    standard_types = DataFrame(
        {"type": ["cs"], "max_power_kw": [10_000.0]},
        index=["cs_big"],
    )

    component_types.calculate_line_types_lv(dataset, ol_share=0.0, standard_types=standard_types)

    lines = dataset.lv_data.lv_lines
    assert set(lines["type"]) == {"cs"}
    assert set(lines.std_type) == {"cs_big"}


def test_calculate_trafo_types_lv(pandas_dask):
    dataset = _lv_network(pandas_dask)
    component_types.calculate_line_types_lv(dataset, ol_share=1.0)
    dataset.components_power.transformers.mv_lv = GeoDataFrame(
        {"bus_lv": ["node_0"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )

    component_types.calculate_trafo_types_lv(dataset)

    trafos = dataset.components_power.transformers.mv_lv
    assert "std_type" in trafos.columns
    assert "parallel" in trafos.columns
    assert trafos.parallel.iloc[0] >= 1


def test_calculate_trafo_types_lv_without_transformer_raises(pandas_dask):
    dataset = _lv_network(pandas_dask)

    with pytest.raises(ValueError, match="no transformer"):
        component_types.calculate_trafo_types_lv(dataset)


def test_lv_processing_components(monkeypatch):
    calls = []

    class _Bar:
        def update(self, value):
            calls.append(("update", value))

        def refresh(self):
            calls.append(("refresh", None))

    monkeypatch.setattr(component_types, "create_tqdm", lambda **kwargs: _Bar())
    monkeypatch.setattr(
        component_types, "calculate_line_types_lv", lambda *a, **k: calls.append("lines")
    )
    monkeypatch.setattr(
        component_types, "calculate_trafo_types_lv", lambda *a, **k: calls.append("trafos")
    )

    component_types.lv_processing_components(create_empty_dataset())

    assert "lines" in calls
    assert "trafos" in calls
    assert ("update", 50) in calls
