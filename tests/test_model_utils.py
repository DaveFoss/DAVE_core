# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

import networkx as nx
import pytest
from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely.geometry import LineString
from shapely.geometry import Point

from dave_core import model_utils
from dave_core.model_utils import correct_wrong_wording
from dave_core.model_utils import create_directed_graph
from dave_core.model_utils import create_graph
from dave_core.model_utils import direction_away_from_node
from dave_core.model_utils import filter_isolated_edges
from dave_core.model_utils import lv_net_by_net_group
from dave_core.model_utils import plot_graph


@pytest.fixture
def nodes():
    return GeoDataFrame(
        {"dave_name": ["n0", "n1", "n2", "n3"]},
        geometry=[Point(i, 0) for i in range(4)],
        crs="EPSG:3035",
    )


def test_filter_isolated_edges_drops_isolated_component(nodes):
    edges = GeoDataFrame(
        {
            "from_bus": [0, 1, 2, 4],
            "to_bus": [1, 2, 3, 5],
        },
        geometry=[
            LineString([(0, 0), (1, 0)]),
            LineString([(1, 0), (2, 0)]),
            LineString([(2, 0), (3, 0)]),
            LineString([(4, 0), (5, 0)]),
        ],
        crs="EPSG:3035",
    )

    filtered = filter_isolated_edges(edges, nodes)

    assert len(filtered) == 3
    assert 4 not in filtered.from_bus.to_list()


def test_correct_wrong_wording_only_from_node():
    edges = DataFrame({"from_node": ["0", 1], "to_node": ["1", 2]})
    result = correct_wrong_wording(edges)
    assert result.from_bus.to_list() == [0, 1]
    assert result.to_bus.to_list() == [1, 2]


def test_correct_wrong_wording_with_string_bus_values():
    edges = DataFrame(
        {
            "from_node": ["10", "11"],
            "to_node": ["11", "12"],
            "from_bus": ["0", 3],
            "to_bus": ["1", 4],
        }
    )
    result = correct_wrong_wording(edges)
    assert result.from_bus.to_list() == ["0", "11"]
    assert result.to_bus.to_list() == ["1", "12"]


def test_correct_wrong_wording_without_node_columns():
    edges = DataFrame({"from_bus": [0], "to_bus": [1]})
    result = correct_wrong_wording(edges)
    assert result.from_bus.to_list() == [0]
    assert result.to_bus.to_list() == [1]


def test_create_graph_basic(nodes, make_lines):
    edges = make_lines(n=3)
    graph = create_graph(nodes, edges)

    assert isinstance(graph, nx.Graph)
    assert set(graph.nodes) == {0, 1, 2, 3}
    assert graph.number_of_edges() == 3


def test_create_graph_with_weight(nodes, make_lines):
    edges = make_lines(n=2, length_km=[1.0, 2.0])
    graph = create_graph(nodes, edges, weight_parameter="length_km")
    assert graph[0][1]["weight"] == 1.0
    assert graph[1][2]["weight"] == 2.0


def test_create_directed_graph(nodes, make_lines):
    graph = create_directed_graph(nodes, make_lines(n=2))
    assert graph.is_directed()
    assert graph.has_edge(0, 1)


def test_direction_away_from_node_reverses_edges():
    graph = nx.DiGraph()
    graph.add_edges_from([(0, 1), (2, 1)])

    result = direction_away_from_node(graph, [0])

    assert result.has_edge(0, 1)
    assert result.has_edge(1, 2)
    assert not result.has_edge(2, 1)


def test_direction_away_from_multiple_targets():
    graph = nx.DiGraph()
    graph.add_edges_from([(1, 0), (2, 3)])

    result = direction_away_from_node(graph, [0, 3])

    assert result.has_edge(0, 1)
    assert result.has_edge(3, 2)


def test_plot_graph_uses_graphviz(monkeypatch):
    calls = {}
    monkeypatch.setattr(model_utils, "graphviz_layout", lambda g, prog: {n: (n, n) for n in g})
    monkeypatch.setattr(model_utils, "draw", lambda *a, **k: calls.setdefault("drawn", True))
    monkeypatch.setattr(model_utils.plt, "show", lambda: calls.setdefault("shown", True))

    plot_graph(nx.Graph([(0, 1)]))

    assert calls == {"drawn": True, "shown": True}


def _lv_dataset():
    from dave_core.dave_structure import create_empty_dataset  # noqa: PLC0415

    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["mv", "lv"]]})
    dataset.lv_data.lv_nodes = GeoDataFrame(
        {"dave_name": ["lv_0", "lv_1"], "net_group": [1, 2]},
        geometry=[Point(0, 0), Point(1, 0)],
        crs="EPSG:3035",
    )
    dataset.lv_data.lv_lines = GeoDataFrame(
        {"dave_name": ["line_0", "line_1"], "net_group": [1, 2]},
        geometry=[LineString([(0, 0), (1, 0)]), LineString([(1, 0), (2, 0)])],
        crs="EPSG:3035",
    )
    dataset.components_power.loads = GeoDataFrame(
        {"dave_name": ["load_0", "load_1"], "bus": ["lv_0", "lv_1"]},
        geometry=[Point(0, 0), Point(1, 0)],
        crs="EPSG:3035",
    )
    dataset.components_power.renewable_powerplants = GeoDataFrame(
        {"dave_name": ["ren_0", "ren_1"], "bus": ["lv_0", "lv_1"]},
        geometry=[Point(0, 0), Point(1, 0)],
        crs="EPSG:3035",
    )
    dataset.components_power.conventional_powerplants = GeoDataFrame(
        {"dave_name": ["con_0", "con_1"], "bus": ["lv_0", "lv_1"]},
        geometry=[Point(0, 0), Point(1, 0)],
        crs="EPSG:3035",
    )
    dataset.components_power.transformers.mv_lv = GeoDataFrame(
        {
            "dave_name": ["trafo_0", "trafo_1"],
            "bus_lv": ["lv_0", "lv_1"],
            "bus_hv": ["mv_0", "mv_1"],
            "ego_subst_id": [10, 20],
        },
        geometry=[Point(0, 0), Point(1, 0)],
        crs="EPSG:3035",
    )
    dataset.components_power.substations.mv_lv = GeoDataFrame(
        {"dave_name": ["subst_0", "subst_1"], "ego_subst_id": [10, 20]},
        geometry=[Point(0, 0), Point(1, 0)],
        crs="EPSG:3035",
    )
    dataset.mv_data.mv_nodes = GeoDataFrame(
        {"dave_name": ["mv_0", "mv_1"]},
        geometry=[Point(0, 0), Point(1, 0)],
        crs="EPSG:3035",
    )
    return dataset


def test_lv_net_by_net_group_reduces_dataset():
    result = lv_net_by_net_group(_lv_dataset(), net_group=1)

    assert result.lv_data.lv_nodes.dave_name.to_list() == ["lv_0"]
    assert result.lv_data.lv_lines.dave_name.to_list() == ["line_0"]
    assert result.components_power.loads.dave_name.to_list() == ["load_0"]
    assert result.components_power.renewable_powerplants.dave_name.to_list() == ["ren_0"]
    assert result.components_power.conventional_powerplants.dave_name.to_list() == ["con_0"]
    assert result.components_power.transformers.mv_lv.dave_name.to_list() == ["trafo_0"]
    assert result.components_power.substations.mv_lv.dave_name.to_list() == ["subst_0"]
    assert result.mv_data.mv_nodes.dave_name.to_list() == ["mv_0"]
    assert result.target_input.power_levels.iloc[0] == ["lv"]
    assert result.ehv_data.ehv_nodes.empty
    assert result.hv_data.hv_lines.empty


def test_lv_net_by_net_group_without_geo():
    result = lv_net_by_net_group(_lv_dataset(), net_group=1, keep_geo=False)
    assert result.buildings.commercial.empty
    assert result.road_data.roads.empty
    assert result.landuse.empty


def test_lv_net_by_net_group_with_empty_tables():
    from dave_core.dave_structure import create_empty_dataset  # noqa: PLC0415

    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["mv"]]})
    dataset.lv_data.lv_nodes = GeoDataFrame({"dave_name": []})
    dataset.mv_data.mv_nodes = GeoDataFrame({"dave_name": []})
    dataset.components_power.transformers.mv_lv = GeoDataFrame({"bus_hv": []})

    result = lv_net_by_net_group(dataset, net_group=1)

    assert result.target_input.power_levels.iloc[0] == ["lv"]


@pytest.mark.xfail(
    strict=True,
    raises=AttributeError,
    reason="lv_net_by_net_group expects a dave_name column even for empty lv_nodes",
)
def test_lv_net_by_net_group_with_completely_empty_dataset():
    from dave_core.dave_structure import create_empty_dataset  # noqa: PLC0415

    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["mv"]]})

    lv_net_by_net_group(dataset, net_group=1)
