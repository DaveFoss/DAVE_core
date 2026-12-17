# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

from geopandas import GeoDataFrame
from geopandas import GeoSeries
from shapely.geometry import LineString
from shapely.geometry import Point
from shapely.geometry import Polygon
from shapely.wkb import dumps

from dave_core.dave_structure import create_empty_dataset

medium_voltage = import_module("dave_core.topology.medium_voltage")


class _Bar:
    def __init__(self):
        self.updates = []
        self.closed = False

    def update(self, value):
        self.updates.append(value)

    def refresh(self):
        pass

    def close(self):
        self.closed = True


def _hvmv_frame():
    point = dumps(Point(9.0, 51.0), hex=True)
    return GeoDataFrame(
        {
            "dave_name": ["sub"],
            "lon": [9.0],
            "lat": [51.0],
            "polygon": ["x"],
            "voltage_kv": ["110000"],
            "power_type": ["x"],
            "substation": ["x"],
            "osm_id": ["x"],
            "osm_www": ["x"],
            "frequency": ["x"],
            "subst_name": ["x"],
            "ref": ["x"],
            "operator": ["x"],
            "dbahn": ["x"],
            "status": ["x"],
            "otg_id": ["x"],
            "Gemeindeschluessel": ["x"],
            "geom": ["x"],
            "voltage_level": [2],
            "point": [point],
        },
        geometry=[Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])],
        crs="EPSG:3035",
    )


def _mvlv_frame():
    return GeoDataFrame(
        {
            "dave_name": ["sub"],
            "la_id": [1],
            "subst_id": [2],
            "geom": ["x"],
            "is_dummy": [False],
            "subst_cnt": [1],
            "voltage_level": [6],
        },
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )


def test_create_mv_lines_trafos(monkeypatch):
    mv_buses = GeoDataFrame(
        {"dave_name": ["a"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    roads = GeoSeries([LineString([(0, 100), (1000, 100)])], crs="EPSG:3035")
    monkeypatch.setattr(
        medium_voltage,
        "nearest_road_points",
        lambda points, roads_geometry: GeoSeries([Point(1000, 0)], crs="EPSG:3035"),
    )

    lines, nearest = medium_voltage.create_mv_lines_trafos(mv_buses, roads)

    assert lines.iloc[0].line_type == "transformer_connection"
    assert lines.iloc[0].length_km == 1.0
    assert lines.iloc[0].voltage_level == 5
    assert nearest.iloc[0].node_type == "transformer_connection"


def test_create_nodes_hvmv_subs_from_substations(monkeypatch):
    dataset = create_empty_dataset()
    monkeypatch.setattr(medium_voltage, "intersection_with_area", lambda frame, area: frame.copy())

    result = medium_voltage.create_nodes_hvmv_subs(dataset, _hvmv_frame())

    assert result.iloc[0].node_type == "hvmv_substation"
    assert result.iloc[0].voltage_level == 5
    assert result.iloc[0].source == "OEP"
    assert result.crs.to_string() == medium_voltage.dave_settings["crs_main"]
    assert result.geometry.iloc[0].geom_type == "Point"


def test_create_nodes_hvmv_subs_uses_existing_nodes():
    dataset = create_empty_dataset()
    dataset.mv_data.mv_nodes = GeoDataFrame(
        {"node_type": ["hvmv_substation", "road_junction"], "dave_name": ["a", "b"]},
        geometry=[Point(0, 0), Point(1, 1)],
        crs="EPSG:3035",
    )

    result = medium_voltage.create_nodes_hvmv_subs(dataset, GeoDataFrame())

    assert result.dave_name.tolist() == ["a"]


def test_collect_mv_nodes():
    dataset = create_empty_dataset()
    dataset.mv_data.mv_nodes = GeoDataFrame(
        {"node_type": ["road_junction"], "dave_name": ["a"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    dataset.road_data.road_junctions = GeoDataFrame(
        {"dave_name": ["b"]}, geometry=[Point(1, 0)], crs="EPSG:3035"
    )
    dataset.road_data.road_endings = GeoDataFrame(
        {"dave_name": ["c"]}, geometry=[Point(2, 0)], crs="EPSG:3035"
    )

    result = medium_voltage._collect_mv_nodes(dataset)

    assert result.dave_name.tolist() == ["a", "b", "c"]
    assert (result.voltage_level == 5).all()
    assert (result.voltage_kv == medium_voltage.dave_settings["mv_voltage"]).all()


def test_collect_mvlv_nodes_from_substations():
    dataset = create_empty_dataset()

    result = medium_voltage._collect_mvlv_nodes(dataset, _mvlv_frame())

    assert result.iloc[0].node_type == "mvlv_substation"
    assert result.iloc[0].voltage_level == 5
    assert result.iloc[0].source == "OEP"
    assert "dave_name" not in result.columns


def test_collect_mvlv_nodes_uses_existing_nodes():
    dataset = create_empty_dataset()
    dataset.mv_data.mv_nodes = GeoDataFrame(
        {"node_type": ["mvlv_substation", "road_junction"], "dave_name": ["a", "b"]},
        geometry=[Point(0, 0), Point(1, 1)],
        crs="EPSG:3035",
    )

    result = medium_voltage._collect_mvlv_nodes(dataset, GeoDataFrame())

    assert result.dave_name.tolist() == ["a"]


def test_create_mv_topology_with_too_few_nodes(monkeypatch):
    dataset = create_empty_dataset()
    bar = _Bar()
    monkeypatch.setattr(medium_voltage, "create_tqdm", lambda **kwargs: bar)
    monkeypatch.setattr(
        medium_voltage, "create_hv_mv_substations", lambda grid_data: GeoDataFrame()
    )
    monkeypatch.setattr(
        medium_voltage, "create_mv_lv_substations", lambda grid_data: GeoDataFrame()
    )
    monkeypatch.setattr(
        medium_voltage, "create_nodes_hvmv_subs", lambda grid_data, subs: GeoDataFrame()
    )
    monkeypatch.setattr(
        medium_voltage,
        "_collect_mvlv_nodes",
        lambda grid_data, subs: GeoDataFrame(
            {"node_type": ["mvlv_substation"], "dave_name": ["a"]},
            geometry=[Point(0, 0)],
            crs="EPSG:3035",
        ),
    )

    medium_voltage.create_mv_topology(dataset)

    assert bar.updates[-1] == 80
    assert bar.closed
