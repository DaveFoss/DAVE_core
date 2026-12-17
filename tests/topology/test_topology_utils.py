# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from contextlib import nullcontext
from importlib import import_module

import pytest
from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely.geometry import LineString
from shapely.geometry import Point

from dave_core.dave_structure import create_empty_dataset

topology_utils = import_module("dave_core.topology.topology_utils")


class _FakeDask:
    def __init__(self, obj):
        self.obj = obj

    def apply(self, func, *args, **kwargs):
        kwargs.pop("meta", None)
        return _FakeDask(self.obj.apply(func, *args, **kwargs))

    def compute(self):
        return self.obj

    def __getattr__(self, name):
        return _FakeDask(getattr(self.obj, name))


@pytest.fixture
def fake_dask(monkeypatch):
    monkeypatch.setattr(
        topology_utils, "from_geopandas", lambda obj, npartitions=None: _FakeDask(obj)
    )
    monkeypatch.setattr(topology_utils, "create_tqdm_dask", lambda **kwargs: nullcontext())


def _nodes(points):
    return GeoDataFrame(
        {"dave_name": [f"node_{i}" for i in range(len(points))]},
        geometry=points,
        crs="EPSG:3035",
    )


def test_split_line_at_node():
    line = LineString([(0, 0), (1000, 0)])
    nodes = _nodes([Point(500, 0)])

    result = topology_utils.split_line(line, nodes)

    assert len(result) == 2
    assert all(part.geom_type == "LineString" for part in result)


def test_split_line_without_nodes_returns_original():
    line = LineString([(0, 0), (1000, 0)])

    assert topology_utils.split_line(line, _nodes([Point(5000, 5000)])) == [line]


def test_split_lines(fake_dask):
    lines = GeoDataFrame(
        {"id": [1]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )
    nodes = _nodes([Point(500, 0)])

    result = topology_utils.split_lines(lines, nodes)

    assert len(result) == 2
    assert result.crs.to_string() == topology_utils.dave_settings["crs_main"]
    assert (result.length_km == 0.5).all()


def test_search_end_point_id_from_and_to():
    nodes = _nodes([Point(0, 0), Point(1000, 0)])
    line = LineString([(0, 0), (1000, 0)])

    assert topology_utils.search_end_point_id(line, nodes, "from") == 0
    assert topology_utils.search_end_point_id(line, nodes, "to") == 1
    assert (
        topology_utils.search_end_point_id(LineString([(5000, 5000), (6000, 6000)]), nodes, "from")
        is None
    )


def test_add_nodes_to_lines(fake_dask):
    lines = GeoDataFrame(
        {"id": [1]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )
    nodes = _nodes([Point(0, 0), Point(500, 0), Point(1000, 0)])

    result = topology_utils.add_nodes_to_lines(nodes, lines)

    assert len(result) == 2
    assert set(result.from_bus) == {0, 1}
    assert set(result.to_bus) == {1, 2}
    assert set(result.line_type) == {"line_connection"}
    assert set(result.source) == {"dave_internal"}


def test_build_steiner_tree():
    nodes = _nodes([Point(0, 0), Point(1000, 0), Point(2000, 0)])
    edges = GeoDataFrame(
        {
            "from_bus": [0, 1],
            "to_bus": [1, 2],
            "length_km": [1.0, 1.0],
        },
        geometry=[
            LineString([(0, 0), (1000, 0)]),
            LineString([(1000, 0), (2000, 0)]),
        ],
        crs="EPSG:3035",
    )

    nodes_res, edges_res = topology_utils.build_steiner_tree(nodes, [0, 2], edges)

    assert set(nodes_res) == {0, 1, 2}
    assert len(edges_res) == 2


def test_build_steiner_tree_skips_unconnected_terminals():
    nodes = _nodes([Point(0, 0), Point(1000, 0), Point(2000, 0), Point(5000, 5000)])
    edges = GeoDataFrame(
        {
            "from_bus": [0, 1],
            "to_bus": [1, 2],
            "length_km": [1.0, 1.0],
        },
        geometry=[
            LineString([(0, 0), (1000, 0)]),
            LineString([(1000, 0), (2000, 0)]),
        ],
        crs="EPSG:3035",
    )

    # node 3 is isolated and node 99 does not exist at all
    nodes_res, edges_res = topology_utils.build_steiner_tree(nodes, [0, 2, 3, 99], edges)

    assert set(nodes_res) == {0, 1, 2}
    assert len(edges_res) == 2


def test_build_steiner_tree_preferred_terminal_selects_component():
    nodes = _nodes([Point(0, 0), Point(1000, 0), Point(0, 5000), Point(1000, 5000)])
    edges = GeoDataFrame(
        {
            "from_bus": [0, 2],
            "to_bus": [1, 3],
            "length_km": [1.0, 1.0],
        },
        geometry=[
            LineString([(0, 0), (1000, 0)]),
            LineString([(0, 5000), (1000, 5000)]),
        ],
        crs="EPSG:3035",
    )

    # without a preferred terminal the component is chosen by the number of terminals,
    # with a preferred terminal the component of this terminal is used
    nodes_res, _ = topology_utils.build_steiner_tree(
        nodes, [0, 1, 2, 3], edges, preferred_terminal=2
    )

    assert set(nodes_res) == {2, 3}


def test_run_steiner_tree(monkeypatch):
    nodes = _nodes([Point(0, 0), Point(1000, 0), Point(2000, 0)])
    edges = GeoDataFrame(
        {"from_bus": [0, 1, 1], "to_bus": [1, 2, 0]},
        geometry=[
            LineString([(0, 0), (1000, 0)]),
            LineString([(1000, 0), (2000, 0)]),
            LineString([(1000, 0), (0, 0)]),
        ],
        crs="EPSG:3035",
    )
    monkeypatch.setattr(
        topology_utils,
        "build_steiner_tree",
        lambda n, t, e, **kwargs: ([0, 1], [(1, 0)]),
    )

    nodes_res, edges_res = topology_utils.run_steiner_tree(nodes, [0, 1], edges, net_group=3)

    assert nodes_res.index.tolist() == [0, 1]
    assert (nodes_res.net_group == 3).all()
    assert len(edges_res) == 2
    assert (edges_res.net_group == 3).all()


def test_run_steiner_tree_logs_skipped_terminals(monkeypatch):
    nodes = _nodes([Point(0, 0), Point(1000, 0), Point(5000, 5000)])
    edges = GeoDataFrame(
        {"from_bus": [0], "to_bus": [1], "length_km": [1.0]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )
    written = []
    monkeypatch.setattr(topology_utils.tqdm, "write", lambda message: written.append(message))

    nodes_res, _ = topology_utils.run_steiner_tree(nodes, [0, 1, 2], edges, net_group=4)

    assert nodes_res.index.tolist() == [0, 1]
    assert "net group 4" in written[0]
    assert "node_2" in written[0]
    assert "skipped 1 unconnected terminal node(s)" in written[0]


def _net_group_data():
    dataset = create_empty_dataset()
    dataset.lv_data.lv_nodes = GeoDataFrame(
        {"dave_name": ["existing"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    dataset.lv_data.lv_lines = GeoDataFrame(
        {"from_bus": ["existing"], "to_bus": ["other"]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )
    return dataset


def test_run_steiner_tree_net_group_success(monkeypatch):
    dataset = _net_group_data()
    nodes = _nodes([Point(0, 0), Point(1000, 0)])
    nodes.loc[0, "node_type"] = "mvlv_substation"
    nodes.loc[1, "node_type"] = "building_connection"
    nodes.loc[1, "dave_name"] = "building"
    edges = GeoDataFrame(
        {"from_bus": [0], "to_bus": [1]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )
    net_group = DataFrame(
        {
            "net_group": [1],
            "dave_name": ["node_0"],
        },
        index=[0],
    )
    net_group = GeoDataFrame(net_group, geometry=[Point(0, 0)], crs="EPSG:3035")
    terminal_nodes = DataFrame({"net_group": [1], "node_idx": [1]})
    new_nodes = GeoDataFrame(
        {"dave_name": ["new"], "net_group": [1]},
        geometry=[Point(1000, 0)],
        crs="EPSG:3035",
    )
    new_edges = GeoDataFrame(
        {"from_bus": [0], "to_bus": [1], "net_group": [1]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )
    monkeypatch.setattr(topology_utils, "run_steiner_tree", lambda *a, **k: (new_nodes, new_edges))

    result = topology_utils.run_steiner_tree_net_group(
        dataset, net_group.iloc[0], terminal_nodes, nodes, edges
    )

    assert result is None
    assert "new" in dataset.lv_data.lv_nodes.dave_name.tolist()
    assert len(dataset.lv_data.lv_lines) == 2


def test_run_steiner_tree_net_group_handles_failure(monkeypatch):
    dataset = _net_group_data()
    nodes = _nodes([Point(0, 0), Point(1000, 0)])
    nodes.loc[1, "dave_name"] = "building"
    edges = GeoDataFrame(
        {"from_bus": [0], "to_bus": [1]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )
    net_group = GeoDataFrame(
        {"net_group": [1], "dave_name": ["node_0"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    terminal_nodes = DataFrame({"net_group": [1], "node_idx": [1]})
    written = []
    monkeypatch.setattr(topology_utils.tqdm, "write", lambda message: written.append(message))

    def raising(*args, **kwargs):
        raise ValueError("tree failed")

    monkeypatch.setattr(topology_utils, "run_steiner_tree", raising)

    result = topology_utils.run_steiner_tree_net_group(
        dataset, net_group.iloc[0], terminal_nodes, nodes, edges
    )

    assert result == 1
    assert "tree failed" in written[0]


def test_run_steiner_tree_net_group_fails_without_substation(monkeypatch):
    dataset = _net_group_data()
    nodes = _nodes([Point(0, 0), Point(1000, 0)])
    nodes.loc[0, "node_type"] = "mvlv_substation"
    nodes.loc[1, "dave_name"] = "building"
    edges = GeoDataFrame(
        {"from_bus": [0], "to_bus": [1]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )
    net_group = GeoDataFrame(
        {"net_group": [1], "dave_name": ["node_0"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    terminal_nodes = DataFrame({"net_group": [1], "node_idx": [1]})
    written = []
    monkeypatch.setattr(topology_utils.tqdm, "write", lambda message: written.append(message))

    # the steiner tree result does not contain the substation node (index 0)
    result_nodes = GeoDataFrame(
        {"dave_name": ["building"], "net_group": [1]},
        geometry=[Point(1000, 0)],
        crs="EPSG:3035",
    )
    result_nodes.index = [5]
    result_edges = GeoDataFrame(
        {"from_bus": [5], "to_bus": [5], "net_group": [1]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )
    monkeypatch.setattr(
        topology_utils, "run_steiner_tree", lambda *args, **kwargs: (result_nodes, result_edges)
    )

    result = topology_utils.run_steiner_tree_net_group(
        dataset, net_group.iloc[0], terminal_nodes, nodes, edges
    )

    assert result == 1
    assert "not connected to the LV grid" in written[0]
    assert dataset.lv_data.lv_nodes.dave_name.tolist() == ["existing"]


def test_run_steiner_tree_net_group_deletes_unused_transformer():
    dataset = _net_group_data()
    nodes = _nodes([Point(0, 0)])
    nodes.loc[0, "node_type"] = "mvlv_substation"
    nodes.loc[0, "dave_name"] = "lv_node"
    nodes.index = [0]
    edges = GeoDataFrame()
    net_group = GeoDataFrame(
        {"net_group": [1], "dave_name": ["lv_node"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    terminal_nodes = DataFrame({"net_group": [2], "node_idx": [0]})
    dataset.components_power.transformers.mv_lv = GeoDataFrame(
        {"bus_lv": ["lv_node"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )

    result = topology_utils.run_steiner_tree_net_group(
        dataset, net_group.iloc[0], terminal_nodes, nodes, edges
    )

    assert result is None
    assert dataset.components_power.transformers.mv_lv.empty


def test_create_subgraphs():
    nodes = _nodes([Point(0, 0), Point(1000, 0), Point(5000, 0)])
    edges = GeoDataFrame(
        {"from_node": [0], "to_node": [1], "length_km": [1.0]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )

    subgraphs = topology_utils.create_subgraphs(nodes, edges)

    assert sorted(len(subgraph) for subgraph in subgraphs) == [1, 2]
