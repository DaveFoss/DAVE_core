# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely.geometry import Point
from shapely.geometry import box

from dave_core.dave_structure import create_empty_dataset

gc = import_module("dave_core.components.gas_components")


def _dataset():
    dataset = create_empty_dataset()
    dataset.area = GeoDataFrame(
        {"region": ["test"]},
        geometry=[box(4400000.0, 3100000.0, 4600000.0, 3300000.0)],
        crs="EPSG:3035",
    )
    dataset.hp_data.hp_junctions = GeoDataFrame(
        {
            "scigrid_id": [101, 102],
            "dave_name": ["junction_1_0", "junction_1_1"],
            "source_name": ["j0", "j1"],
            "is_import": [False, False],
            "is_export": [False, False],
        },
        geometry=[Point(4500000.0, 3200000.0), Point(4500100.0, 3200100.0)],
        crs="EPSG:3035",
    )
    return dataset


def _scigrid_frame(column, value):
    return GeoDataFrame(
        {
            "id": [1],
            "name": ["element_1"],
            "node_id": ["[101, 102]"],
            "param": [str({column: value})],
        },
        geometry=[Point(4500000.0, 3200000.0)],
        crs="EPSG:3035",
    )


def test_create_sources():
    dataset = _dataset()

    gc.create_sources(dataset, _scigrid_frame("max_supply_M_m3_per_d", 1000.0))

    sources = dataset.components_gas.sources
    assert len(sources) == 1
    assert sources.iloc[0].scigrid_id == 1
    assert sources.iloc[0].source == "scigridgas"
    assert sources.iloc[0].junction == "junction_1_0"
    assert sources.iloc[0].max_supply_M_m3_per_d == 1000.0
    assert sources.iloc[0].dave_name == "source_1_0"
    assert dataset.hp_data.hp_junctions.iloc[0].is_import


def test_create_sources_outside_area_is_noop():
    dataset = _dataset()
    outside = _scigrid_frame("max_supply_M_m3_per_d", 1000.0)
    outside.geometry = [Point(0.0, 0.0)]

    gc.create_sources(dataset, outside)

    assert dataset.components_gas.sources.empty


def test_create_compressors():
    dataset = _dataset()
    compressors = _scigrid_frame("max_cap_M_m3_per_d", 1000.0)
    compressors["param"] = ["{'max_cap_M_m3_per_d': 1000.0, 'max_pressure_bar': 50.0}"]

    gc.create_compressors(dataset, compressors)

    result = dataset.components_gas.compressors
    assert len(result) == 1
    assert result.iloc[0].junction == "junction_1_0"
    assert result.iloc[0].max_cap_M_m3_per_d == 1000.0
    assert result.iloc[0].max_pressure_bar == 50.0
    assert result.iloc[0].dave_name == "compressor_1_0"


def test_create_compressors_outside_area_is_noop():
    dataset = _dataset()
    outside = _scigrid_frame("max_cap_M_m3_per_d", 1000.0)
    outside.geometry = [Point(0.0, 0.0)]

    gc.create_compressors(dataset, outside)

    assert dataset.components_gas.compressors.empty


def test_create_sinks():
    dataset = _dataset()

    gc.create_sinks(dataset, _scigrid_frame("max_demand_M_m3_per_d", 500.0))

    sinks = dataset.components_gas.sinks
    assert len(sinks) == 1
    assert sinks.iloc[0].junction == "junction_1_0"
    assert sinks.iloc[0].max_demand_M_m3_per_d == 500.0
    assert sinks.iloc[0].dave_name == "sink_1_0"
    assert dataset.hp_data.hp_junctions.iloc[0].is_export


def test_create_sinks_outside_area_is_noop():
    dataset = _dataset()
    outside = _scigrid_frame("max_demand_M_m3_per_d", 500.0)
    outside.geometry = [Point(0.0, 0.0)]

    gc.create_sinks(dataset, outside)

    assert dataset.components_gas.sinks.empty


def test_gas_components_wrapper(monkeypatch):
    dataset = _dataset()
    scigrid_data = {
        "compressors": _scigrid_frame("max_cap_M_m3_per_d", 1.0),
        "consumers": _scigrid_frame("max_demand_M_m3_per_d", 1.0),
        "productions": _scigrid_frame("max_supply_M_m3_per_d", 1.0),
        "storages": GeoDataFrame(),
    }
    scigrid_data["compressors"]["param"] = ["{'max_cap_M_m3_per_d': 1.0, 'max_pressure_bar': 2.0}"]
    meta_data = {"Main": DataFrame({"Titel": ["scigridgas"]})}
    monkeypatch.setattr(gc, "read_scigridgas_iggielgn", lambda: (scigrid_data, meta_data))

    gc.gas_components(
        dataset, compressor=True, sink=True, source=True, storage_gas=False, valve=True
    )

    assert len(dataset.components_gas.compressors) == 1
    assert len(dataset.components_gas.sinks) == 1
    assert len(dataset.components_gas.sources) == 1
    assert "scigridgas" in dataset.meta_data.keys()


def test_gas_components_without_junctions_does_nothing(monkeypatch):
    dataset = _dataset()
    dataset.hp_data.hp_junctions = GeoDataFrame()
    called = {"read": False}

    def fake_read():
        called["read"] = True
        return {}, {}

    monkeypatch.setattr(gc, "read_scigridgas_iggielgn", fake_read)

    gc.gas_components(
        dataset, compressor=True, sink=True, source=True, storage_gas=True, valve=True
    )

    assert called["read"] is False
