# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

import pytest
from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely.geometry import LineString
from shapely.geometry import Point
from shapely.geometry import box

from dave_core.dave_structure import create_empty_dataset

osm_data = import_module("dave_core.geography.osm_data")


class _FakeDask:
    def __init__(self, obj):
        self.obj = obj

    def apply(self, func, *args, **kwargs):
        kwargs.pop("meta", None)
        return _FakeDask(self.obj.apply(func, *args, **kwargs))

    def intersects(self, *args, **kwargs):
        return _FakeDask(self.obj.intersects(*args, **kwargs))

    def isin(self, *args, **kwargs):
        return _FakeDask(self.obj.isin(*args, **kwargs))

    def compute(self):
        return self.obj


class _Bar:
    def __init__(self):
        self.updates = []

    def update(self, value):
        self.updates.append(value)


@pytest.fixture
def fake_dask(monkeypatch):
    monkeypatch.setattr(osm_data, "from_geopandas", lambda obj, npartitions=None: _FakeDask(obj))


def _meta():
    return {"Main": DataFrame({"Titel": ["osm data"]})}


def test_get_osm_data_filters_and_reprojects(monkeypatch, fake_dask):
    dataset = create_empty_dataset()
    target = box(0.0, 0.0, 1.0, 1.0)
    raw = GeoDataFrame(
        {
            "id": [1, 2, 3],
            "name": ["road", "building", "outside"],
            "highway": ["residential", None, "residential"],
            "surface": [None, None, None],
            "sidewalk": [None, None, None],
        },
        geometry=[
            LineString([(0.0, 0.0), (0.5, 0.5)]),
            Point(0.2, 0.2),
            LineString([(5.0, 5.0), (6.0, 6.0)]),
        ],
        crs="EPSG:4326",
    )
    monkeypatch.setattr(osm_data, "osm_request", lambda data_type, area: (raw.copy(), _meta()))

    result = osm_data.get_osm_data(dataset, "road", target, target)

    assert len(result) == 1
    assert result.iloc[0].osm_id == 1
    assert result.crs.to_string() == osm_data.dave_settings["crs_main"]
    assert "osm data" in dataset.meta_data.keys()


def test_get_osm_data_empty_returns_empty(monkeypatch):
    dataset = create_empty_dataset()
    monkeypatch.setattr(osm_data, "osm_request", lambda data_type, area: (GeoDataFrame(), _meta()))

    result = osm_data.get_osm_data(dataset, "road", box(0, 0, 1, 1), box(0, 0, 1, 1))

    assert result.empty


def test_calculate_road_junctions():
    roads = GeoDataFrame(
        {"name": ["a", "b"]},
        geometry=[
            LineString([(0, 0), (1000, 0)]),
            LineString([(500, -500), (500, 500)]),
        ],
        crs="EPSG:3035",
    )

    result = osm_data.calculate_road_junctions(roads)

    assert len(result) == 1
    assert result.geometry.iloc[0] == Point(500, 0)
    assert result.iloc[0].node_type == "road_junction"


def test_calculate_road_junctions_empty_returns_none():
    assert osm_data.calculate_road_junctions(GeoDataFrame()) is None


def test_road_processing(monkeypatch, fake_dask):
    dataset = create_empty_dataset()
    roads = GeoDataFrame(
        {"highway": ["residential", "service"]},
        geometry=[
            LineString([(0, 0), (1000, 0)]),
            LineString([(1000, 0), (2000, 0)]),
        ],
        crs="EPSG:3035",
    )
    junctions = GeoDataFrame(
        {"node_type": ["road_junction"]}, geometry=[Point(0, 0)], crs="EPSG:3035"
    )
    endings = GeoDataFrame(
        {"node_type": ["road_ending"]}, geometry=[Point(2000, 0)], crs="EPSG:3035"
    )
    split_roads = GeoDataFrame(
        {"from_bus": [0], "to_bus": [1]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )
    monkeypatch.setattr(osm_data, "calculate_road_junctions", lambda roads: junctions)
    monkeypatch.setattr(osm_data, "generate_road_endings", lambda roads, nodes: endings)
    monkeypatch.setattr(osm_data, "add_nodes_to_lines", lambda nodes, lines_existing: split_roads)
    monkeypatch.setattr(osm_data, "filter_isolated_edges", lambda roads, nodes: roads)

    osm_data.road_processing(dataset, roads)

    assert len(dataset.road_data.road_junctions) == 1
    assert len(dataset.road_data.road_endings) == 1
    assert len(dataset.road_data.roads) == 1


def test_landuse_processing(monkeypatch):
    dataset = create_empty_dataset()
    dataset.area = GeoDataFrame(
        {"name": ["area"]}, geometry=[box(0, 0, 2000, 2000)], crs="EPSG:3035"
    )
    landuse = GeoDataFrame(
        {"landuse": ["residential", "point"]},
        geometry=[
            LineString([(0, 0), (1000, 0), (1000, 1000), (0, 0)]),
            Point(100, 100),
        ],
        crs="EPSG:3035",
    )
    monkeypatch.setattr(
        osm_data, "intersection_with_area", lambda landuse, area: landuse.iloc[:1].copy()
    )

    osm_data.landuse_processing(dataset, landuse)

    assert len(dataset.landuse) == 1
    assert dataset.landuse.iloc[0].area_km2 == 0.5


def test_improve_building_tag():
    building = Point(0, 0)
    retail = box(-1, -1, 1, 1)
    industrial = box(2, 2, 3, 3)
    commercial = box(4, 4, 5, 5)

    assert (
        osm_data.improve_building_tag("house", building, retail, industrial, commercial) == "retail"
    )
    assert (
        osm_data.improve_building_tag("house", Point(2.5, 2.5), retail, industrial, commercial)
        == "industrial"
    )
    assert (
        osm_data.improve_building_tag("house", Point(4.5, 4.5), retail, industrial, commercial)
        == "commercial"
    )
    assert (
        osm_data.improve_building_tag("house", Point(9, 9), retail, industrial, commercial)
        == "house"
    )
    assert osm_data.improve_building_tag("house", Point(9, 9), None, None, None) == "house"


def test_building_processing_with_landuse(monkeypatch, fake_dask):
    dataset = create_empty_dataset()
    buildings = GeoDataFrame(
        {"building": ["house", "commercial", "industrial"]},
        geometry=[Point(5, 5), Point(5, 5), Point(5, 5)],
        crs="EPSG:3035",
    )
    landuse = GeoDataFrame(
        {"landuse": ["retail", "industrial", "commercial"]},
        geometry=[
            box(0, 0, 10, 10),
            box(0, 0, 10, 10),
            box(0, 0, 10, 10),
        ],
        crs="EPSG:3035",
    )

    osm_data.building_processing(dataset, buildings, landuse)

    assert dataset.buildings.residential.empty
    assert set(dataset.buildings.commercial.building) == {
        "retail",
        "commercial",
        "industrial",
    }
    assert dataset.buildings.other.empty


def test_building_processing_without_landuse():
    dataset = create_empty_dataset()
    buildings = GeoDataFrame(
        {"building": ["house", "commercial", "industrial"]},
        geometry=[Point(0, 0), Point(1, 1), Point(2, 2)],
        crs="EPSG:3035",
    )

    osm_data.building_processing(dataset, buildings, GeoDataFrame())

    assert dataset.buildings.residential.building.tolist() == ["house"]
    assert set(dataset.buildings.commercial.building) == {"commercial", "industrial"}
    assert dataset.buildings.other.empty


def test_from_osm_all_object_types(monkeypatch):
    dataset = create_empty_dataset()
    bar = _Bar()
    calls = []

    def fake_get_osm_data(grid_data, key, border, target_geom):
        calls.append(key)
        if key == "road":
            return GeoDataFrame({"highway": ["residential"]})
        return GeoDataFrame()

    monkeypatch.setattr(osm_data, "get_osm_data", fake_get_osm_data)
    monkeypatch.setattr(osm_data, "road_processing", lambda g, r: calls.append("road_processing"))
    monkeypatch.setattr(osm_data, "landuse_processing", lambda g, landuse: calls.append("landuse"))
    monkeypatch.setattr(
        osm_data, "building_processing", lambda g, b, landuse: calls.append("building")
    )

    osm_data.from_osm(
        dataset,
        bar,
        roads=True,
        buildings=True,
        landuse=True,
        railways=True,
        waterways=True,
        target_geom=box(0, 0, 1, 1),
        progress_step=100,
    )

    assert calls == [
        "road",
        "road_processing",
        "landuse",
        "leisure",
        "natural",
        "building",
        "railway",
        "waterway",
    ]
    assert bar.updates == [20.0, 20.0, 20.0, 20.0, 20.0]


def test_from_osm_nothing_to_do(monkeypatch):
    dataset = create_empty_dataset()
    bar = _Bar()
    monkeypatch.setattr(
        osm_data, "get_osm_data", lambda grid_data, key, border, target_geom: GeoDataFrame()
    )

    osm_data.from_osm(
        dataset,
        bar,
        roads=False,
        buildings=False,
        landuse=False,
        railways=False,
        waterways=False,
        target_geom=box(0, 0, 1, 1),
        progress_step=100,
    )

    assert bar.updates == [100]
