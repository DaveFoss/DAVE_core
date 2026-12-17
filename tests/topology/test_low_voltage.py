# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from contextlib import nullcontext
from importlib import import_module
from pathlib import Path

import pytest
from geopandas import GeoDataFrame
from geopandas import GeoSeries
from geopandas import read_file
from shapely.geometry import LineString
from shapely.geometry import Point
from shapely.geometry import Polygon

from dave_core import create_grid
from dave_core.dave_structure import create_empty_dataset

low_voltage = import_module("dave_core.topology.low_voltage")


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
    monkeypatch.setattr(low_voltage, "from_geopandas", lambda obj, npartitions=None: _FakeDask(obj))
    monkeypatch.setattr(low_voltage, "create_tqdm_dask", lambda **kwargs: nullcontext())


def _buildings():
    return GeoDataFrame(
        {"dave_name": ["b0"]},
        geometry=[Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])],
        crs="EPSG:3035",
    )


def test_create_lv_lines(fake_dask, monkeypatch):
    node_pair = GeoDataFrame(
        {"building_centroid": [Point(0, 0)], "nearest_point": [Point(1000, 0)]},
        geometry="building_centroid",
        crs="EPSG:3035",
    )
    nodes = GeoDataFrame(
        {"dave_name": ["a", "b"]},
        geometry=[Point(0, 0), Point(1000, 0)],
        crs="EPSG:3035",
    )
    monkeypatch.setattr(
        low_voltage,
        "search_end_point_id",
        lambda line, nodes, considered_end: 0 if considered_end == "from" else 1,
    )

    result = low_voltage.create_lv_lines(nodes, node_pair, "line_building")

    assert len(result) == 1
    assert result.iloc[0].line_type == "line_building"
    assert result.iloc[0].from_node == 0
    assert result.iloc[0].to_node == 1
    assert result.iloc[0].length_km == 1.0
    assert result.crs.to_string() == low_voltage.dave_settings["crs_main"]


def test_create_trafo_nodes(fake_dask, monkeypatch):
    dataset = create_empty_dataset()
    dataset.components_power.substations.mv_lv = GeoDataFrame(
        {"dave_name": ["sub"]},
        geometry=[Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])],
        crs="EPSG:3035",
    )
    monkeypatch.setattr(
        low_voltage, "related_sub", lambda point, substations: ("id", "sub", "subst")
    )

    result = low_voltage.create_trafo_nodes(
        dataset, GeoSeries([Point(0, 0)], crs="EPSG:3035"), "trafo_grid_connection"
    )

    assert result.iloc[0].ego_subst_id == "id"
    assert result.iloc[0].subst_dave_name == "sub"
    assert result.iloc[0].node_type == "trafo_grid_connection"
    assert result.iloc[0].voltage_level == 7


def test_create_trafo_nodes_creates_mvlv_substations(monkeypatch):
    dataset = create_empty_dataset()
    called = []
    monkeypatch.setattr(
        low_voltage,
        "create_mv_lv_substations",
        lambda grid_data: called.append(True) or GeoDataFrame(),
    )
    monkeypatch.setattr(low_voltage, "related_sub", lambda point, substations: (None, None, None))
    monkeypatch.setattr(low_voltage, "from_geopandas", lambda obj, npartitions=None: _FakeDask(obj))
    monkeypatch.setattr(low_voltage, "create_tqdm_dask", lambda **kwargs: nullcontext())

    low_voltage.create_trafo_nodes(dataset, GeoSeries([Point(0, 0)]), "trafo_grid_connection")

    assert called == [True]


def test_create_building_nodes(monkeypatch):
    dataset = create_empty_dataset()
    dataset.buildings.residential = _buildings()
    dataset.buildings.commercial = _buildings()
    dataset.components_power.substations.mv_lv = GeoDataFrame(
        {"dave_name": ["sub"]},
        geometry=[Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])],
        crs="EPSG:3035",
    )
    roads = GeoDataFrame(
        {"name": ["road"]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )
    monkeypatch.setattr(
        low_voltage,
        "nearest_road_points",
        lambda points, roads: GeoSeries([Point(1000, 0)] * len(points), crs="EPSG:3035"),
    )
    monkeypatch.setattr(
        low_voltage, "related_sub", lambda point, substations: ("id", "sub", "subst")
    )

    connections, nodes = low_voltage.create_building_nodes(dataset, roads)

    assert list(connections.columns) == ["building_centroid", "nearest_point"]
    assert set(nodes.node_type) == {"building_connection", "grid_connection"}
    assert set(nodes.subst_dave_name) == {"sub"}


def test_create_building_nodes_creates_mvlv_substations(monkeypatch):
    dataset = create_empty_dataset()
    dataset.buildings.residential = _buildings()
    dataset.buildings.commercial = _buildings()
    called = []
    monkeypatch.setattr(
        low_voltage,
        "create_mv_lv_substations",
        lambda grid_data: called.append(True) or GeoDataFrame(),
    )
    monkeypatch.setattr(
        low_voltage,
        "nearest_road_points",
        lambda points, roads: GeoSeries([Point(1000, 0)] * len(points), crs="EPSG:3035"),
    )
    monkeypatch.setattr(low_voltage, "related_sub", lambda point, substations: (None, None, None))
    roads = GeoDataFrame(geometry=[LineString([(0, 0), (1000, 0)])], crs="EPSG:3035")

    low_voltage.create_building_nodes(dataset, roads)

    assert called == [True]


def test_reconnect_lines():
    nodes = GeoDataFrame(
        {"dave_name": ["a", "b", "c"]},
        geometry=[Point(0, 0), Point(100, 0), Point(5000, 0)],
        crs="EPSG:3035",
    )
    lines = GeoDataFrame(
        {"from_node": [0], "to_node": [2], "length_km": [5.0]},
        geometry=[LineString([(0, 0), (5000, 0)])],
        crs="EPSG:3035",
    )

    result = low_voltage.reconnect_lines(lines, nodes, [2])

    assert result.iloc[0].to_node == 1
    assert result.geometry.iloc[0] == LineString([(0, 0), (100, 0)])
    assert result.length_km.iloc[0] == pytest.approx(0.1)


def test_reconnect_lines_removes_line_beyond_max_distance(monkeypatch):
    nodes = GeoDataFrame(
        {"dave_name": ["a", "b", "c"]},
        geometry=[Point(0, 0), Point(1000, 0), Point(5000, 0)],
        crs="EPSG:3035",
    )
    lines = GeoDataFrame(
        {"from_node": [0], "to_node": [2], "length_km": [5.0]},
        geometry=[LineString([(0, 0), (5000, 0)])],
        crs="EPSG:3035",
    )
    written = []
    monkeypatch.setattr(low_voltage.tqdm, "write", lambda message: written.append(message))

    result = low_voltage.reconnect_lines(lines, nodes, [2], max_distance=500)

    assert result.empty
    assert "1 connection line(s) removed" in written[0]


def test_reconnect_lines_handles_duplicate_row_labels():
    nodes = GeoDataFrame(
        {"dave_name": ["a", "b", "c"]},
        geometry=[Point(0, 0), Point(100, 0), Point(200, 0)],
        crs="EPSG:3035",
    )
    # identical row labels like after concat of building and transformer lines
    lines = GeoDataFrame(
        {"from_node": [0, 1], "to_node": [1, 2], "length_km": [0.1, 0.1]},
        geometry=[LineString([(0, 0), (100, 0)]), LineString([(100, 0), (200, 0)])],
        index=[0, 0],
        crs="EPSG:3035",
    )

    result = low_voltage.reconnect_lines(lines, nodes, [2])

    # only the line pointing to the disconnected node is changed
    assert result.to_node.tolist() == [1, 0]
    assert result.geometry.iloc[0] == LineString([(0, 0), (100, 0)])
    assert result.length_km.iloc[1] == pytest.approx(0.1)


@pytest.mark.local
def test_lv_topo():
    """Generate a low voltage grid for a real example area (network/geo data)."""
    own_area_path = Path(__file__).resolve().parents[2] / "examples" / "example_geodata.gpkg"
    own_area_polygon = read_file(own_area_path, layer="hertingshausen").iloc[0].geometry
    grid_data = create_grid(
        own_area=own_area_polygon,
        power_levels=["lv"],
        transformers=False,
        renewable_powerplants=False,
        conventional_powerplants=False,
        loads=False,
        save_data=False,
    )
    assert not grid_data.area.empty, "No area was defined."
    assert not grid_data.buildings.commercial.empty, "No commercial building data were collected."
    assert not grid_data.buildings.residential.empty, "No residential building data were collected."
    assert not grid_data.road_data.roads.empty, "No road data were collected."
    assert not grid_data.road_data.road_junctions.empty, "No road junctions were calculated."
    assert not grid_data.landuse.empty, "No landuse data were collected."
    assert not grid_data.lv_data.lv_nodes.empty, "No low voltage nodes were generated."
    assert not grid_data.lv_data.lv_lines.empty, "No low voltage lines were generated."
    assert not grid_data.components_power.substations.mv_lv.empty, (
        "No mv/lv substation data were collected."
    )
