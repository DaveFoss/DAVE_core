# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

import pytest
from geopandas import GeoDataFrame
from shapely.geometry import LineString
from shapely.geometry import Point
from shapely.geometry import Polygon

from dave_core.dave_structure import create_empty_dataset
from dave_core.plotting import plot


def _lines(voltage_kv=None):
    data = {}
    if voltage_kv is not None:
        data["voltage_kv"] = [voltage_kv]
    return GeoDataFrame(
        data,
        geometry=[LineString([(0, 0), (100, 100)])],
        crs="EPSG:3035",
    )


def _points(**extra):
    return GeoDataFrame(extra or {"name": ["point"]}, geometry=[Point(50, 50)], crs="EPSG:3035")


def _polygons(**extra):
    geometry = [Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])]
    data = {key: [value] for key, value in extra.items()} or {"name": ["poly"]}
    return GeoDataFrame(data, geometry=geometry, crs="EPSG:3035")


@pytest.fixture
def plot_dataset():
    data = create_empty_dataset()
    data.area = _polygons(name="area")
    data.road_data.roads = _lines()
    data.road_data.road_junctions = _points()
    data.buildings.residential = _polygons(building="house")
    data.buildings.commercial = _polygons(building="office")
    data.buildings.other = _polygons(building="yes")
    data.railways = _lines()
    data.lv_data.lv_nodes = _points()
    data.lv_data.lv_lines = _lines()
    data.mv_data.mv_nodes = _points()
    data.mv_data.mv_lines = _lines()
    data.ehv_data.ehv_nodes = _points()
    data.ehv_data.ehv_lines = _lines(voltage_kv=380)
    data.hv_data.hv_nodes = _points()
    data.hv_data.hv_lines = _lines()
    data.hp_data.hp_junctions = _points()
    data.hp_data.hp_pipes = _lines()
    data.components_power.renewable_powerplants = _points()
    data.components_power.conventional_powerplants = _points()
    data.components_power.substations.ehv_hv = _polygons()
    data.components_power.substations.hv_mv = _polygons()
    data.landuse = GeoDataFrame(
        {
            "landuse": [
                "basin",
                "farmland",
                "farmyard",
                "forest",
                "grass",
                "landfill",
                "meadow",
                "orchad",
                "residential",
                "industrial",
                "commercial",
                "retail",
                None,
                None,
                None,
            ],
            "leisure": [None] * 12 + ["garden", None, None],
            "natural": [None] * 13 + ["scrub", "wood"],
        },
        geometry=[_polygons().geometry.iloc[0]] * 15,
        crs="EPSG:3035",
    )
    return data


def test_plot_land_returns_axes():
    area = _polygons()
    assert plot.plot_land(area) is not None
    assert plot.plot_land(area, only_area=True) is not None


def test_plot_geographical_data_with_data(plot_dataset, tmp_path, monkeypatch):
    calls = {}
    monkeypatch.setattr(plot.plt, "savefig", lambda *a, **k: calls.setdefault("path", a[0]))
    plot.plot_geographical_data(plot_dataset, save_image=True, output_folder=str(tmp_path))
    assert len(plot.plt.get_fignums()) == 1
    assert "geographical_data.svg" in calls["path"]


def test_plot_geographical_data_only_area():
    data = create_empty_dataset()
    data.area = _polygons()
    plot.plot_geographical_data(data)


def test_plot_grid_data_with_data(plot_dataset, tmp_path, monkeypatch):
    calls = {}
    monkeypatch.setattr(plot.plt, "savefig", lambda *a, **k: calls.setdefault("path", a[0]))
    plot.plot_grid_data(plot_dataset, save_image=True, output_folder=str(tmp_path))
    assert len(plot.plt.get_fignums()) == 1
    assert "grid_data.svg" in calls["path"]


def test_plot_grid_data_only_area():
    data = create_empty_dataset()
    data.area = _polygons()
    plot.plot_grid_data(data)


def test_plot_grid_data_osm_with_data(plot_dataset, monkeypatch):
    basemap_calls = []
    monkeypatch.setattr(plot, "add_basemap", lambda *a, **k: basemap_calls.append(a))
    plot.plot_grid_data_osm(plot_dataset)
    assert len(basemap_calls) == 1


def test_plot_grid_data_osm_only_area(monkeypatch):
    monkeypatch.setattr(plot, "add_basemap", lambda *a, **k: None)
    data = create_empty_dataset()
    data.area = _polygons()
    plot.plot_grid_data_osm(data)


def test_plot_landuse_with_all_categories(plot_dataset):
    plot.plot_landuse(plot_dataset)
    assert len(plot.plt.get_fignums()) == 1


def test_plot_landuse_empty():
    data = create_empty_dataset()
    plot.plot_landuse(data)
    assert len(plot.plt.get_fignums()) == 0


def test_plot_generator_is_noop():
    assert plot.plot_generator() is None
