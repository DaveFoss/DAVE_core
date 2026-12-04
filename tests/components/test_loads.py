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
from dave_core.settings import dave_settings

loads = import_module("dave_core.components.loads")


class _Bar:
    def update(self, value):
        pass


def _square(x, y, size=1000.0):
    return LineString(
        [
            (x, y),
            (x + size, y),
            (x + size, y + size),
            (x, y + size),
            (x, y),
        ]
    )


def test_get_household_power():
    consumption = {
        "household_consumptions": DataFrame(
            {
                "Personen pro Haushalt": [1, 2],
                "Durchschnitt  [kwh/a]": [1000.0, 2000.0],
            }
        )
    }

    p_mw, q_mvar = loads.get_household_power(consumption, 2)

    assert p_mw == pytest.approx(2000.0 / 1000 / dave_settings["h_per_a"])
    assert q_mvar > 0


def test_create_lv_loads_industrial():
    dataset = create_empty_dataset()
    dataset.landuse = GeoDataFrame(
        {"landuse": ["industrial"], "area_km2": [2.0]},
        geometry=[box(0, 0, 2000, 2000)],
        crs="EPSG:3035",
    )
    dataset.buildings.commercial = GeoDataFrame(
        {"building": ["industrial"]},
        geometry=[_square(0, 0)],
        crs="EPSG:3035",
    )
    dataset.lv_data.lv_nodes = GeoDataFrame(
        {"dave_name": ["node_0"]},
        geometry=[Point(500, 500)],
        crs="EPSG:3035",
    )

    loads.create_lv_loads_industrial(dataset, _Bar())

    assert len(dataset.components_power.loads) == 1
    load = dataset.components_power.loads.iloc[0]
    assert load.bus == "node_0"
    assert load.landuse == "industrial"
    assert load.p_mw == pytest.approx(2.0 * loads.industrial_load)


def test_create_lv_loads_commercial():
    dataset = create_empty_dataset()
    dataset.landuse = GeoDataFrame(
        {"landuse": ["commercial"], "area_km2": [2.0]},
        geometry=[box(0, 0, 2000, 2000)],
        crs="EPSG:3035",
    )
    dataset.buildings.commercial = GeoDataFrame(
        {"building": ["commercial"]},
        geometry=[_square(0, 0)],
        crs="EPSG:3035",
    )
    dataset.lv_data.lv_nodes = GeoDataFrame(
        {"dave_name": ["node_0"]},
        geometry=[Point(500, 500)],
        crs="EPSG:3035",
    )

    loads.create_lv_loads_commercial(dataset, _Bar())

    assert len(dataset.components_power.loads) == 1
    assert dataset.components_power.loads.iloc[0].landuse == "commercial"


def test_create_lv_loads_industrial_without_building_node_is_noop():
    dataset = create_empty_dataset()
    dataset.landuse = GeoDataFrame(
        {"landuse": ["industrial"], "area_km2": [1.0]},
        geometry=[box(0, 0, 1000, 1000)],
        crs="EPSG:3035",
    )
    dataset.buildings.commercial = GeoDataFrame(
        {"building": ["industrial"]},
        geometry=[_square(0, 0)],
        crs="EPSG:3035",
    )
    dataset.lv_data.lv_nodes = GeoDataFrame(
        {"dave_name": ["node_0"]},
        geometry=[Point(5000, 5000)],
        crs="EPSG:3035",
    )

    loads.create_lv_loads_industrial(dataset, _Bar())

    assert dataset.components_power.loads.empty


@pytest.mark.parametrize("level", ["mv", "hv", "ehv"])
def test_create_mvhvehv_loads(monkeypatch, level):
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [[level]]})
    trafo = GeoDataFrame(
        {
            "dave_name": ["trafo_0"],
            "bus_lv": ["bus_0"],
        },
        geometry=[Point(500, 500)],
        crs="EPSG:3035",
    )
    dataset.components_power.transformers.mv_lv = trafo
    dataset.components_power.transformers.hv_mv = trafo
    dataset.components_power.transformers.ehv_hv = trafo

    monkeypatch.setattr(loads, "voronoi", lambda frame: frame)

    intersection = GeoDataFrame(
        {
            "dave_name": ["trafo_0", "trafo_0", "trafo_0"],
            "landuse": ["residential", "industrial", "commercial"],
            "area_km2": [1.0, 1.0, 1.0],
        },
        geometry=[box(0, 0, 1000, 1000), box(0, 0, 1000, 1000), box(0, 0, 1000, 1000)],
        crs="EPSG:3035",
    )
    monkeypatch.setattr(loads, "intersection_with_area", lambda *args, **kwargs: intersection)

    loads.create_mvhvehv_loads(dataset, _Bar())

    result = dataset.components_power.loads
    assert set(result.landuse) == {"residential", "industrial", "commercial"}
    assert (result.bus == "bus_0").all()
    assert result.voltage_level.tolist() == [{"mv": 6, "hv": 4, "ehv": 2}[level]] * 3


def test_create_loads_lv_branch(monkeypatch):
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["lv"]]})
    dataset.lv_data.lv_nodes = GeoDataFrame(
        {"dave_name": ["node_0"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    calls = []
    monkeypatch.setattr(loads, "create_lv_loads_residential", lambda g, p: calls.append("res"))
    monkeypatch.setattr(loads, "create_lv_loads_industrial", lambda g, p: calls.append("ind"))
    monkeypatch.setattr(loads, "create_lv_loads_commercial", lambda g, p: calls.append("com"))

    loads.create_loads(dataset)

    assert calls == ["res", "ind", "com"]


def test_create_loads_mvhvehv_branch(monkeypatch):
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["mv"]]})
    dataset.components_power.transformers.mv_lv = GeoDataFrame(
        {"dave_name": ["trafo_0"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    called = []
    monkeypatch.setattr(loads, "create_mvhvehv_loads", lambda g, p: called.append(True))

    loads.create_loads(dataset)

    assert called == [True]


def test_create_loads_adds_dave_name(monkeypatch):
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["lv"]]})
    dataset.lv_data.lv_nodes = GeoDataFrame(
        {"dave_name": ["node_0"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    dataset.components_power.loads = GeoDataFrame(
        {"bus": ["node_0"], "voltage_level": [7]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    monkeypatch.setattr(loads, "create_lv_loads_residential", lambda g, p: None)
    monkeypatch.setattr(loads, "create_lv_loads_industrial", lambda g, p: None)
    monkeypatch.setattr(loads, "create_lv_loads_commercial", lambda g, p: None)

    loads.create_loads(dataset)

    assert dataset.components_power.loads.dave_name.tolist() == ["load_7_0"]
