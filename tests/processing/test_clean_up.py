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

from dave_core.dave_structure import create_empty_dataset

clean_up = import_module("dave_core.processing.clean_up")


class _Bar:
    def __init__(self):
        self.updates = []
        self.closed = False

    def update(self, value):
        self.updates.append(value)

    def close(self):
        self.closed = True


def _power_dataset():
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["lv"]], "gas_levels": [[]]})
    dataset.lv_data.lv_nodes = GeoDataFrame(
        {
            "dave_name": ["node_0", "node_1"],
            "node_type": ["road_junction", "road_junction"],
            "subst_dave_name": ["sub_0", "sub_1"],
        },
        geometry=[Point(0, 0), Point(1000, 0)],
        crs="EPSG:3035",
    )
    dataset.lv_data.lv_lines = GeoDataFrame(
        {"from_bus": ["node_0", "node_1"], "to_bus": ["node_1", "node_0"]},
        geometry=[
            LineString([(0, 0), (1000, 0)]),
            LineString([(1000, 0), (2000, 0)]),
        ],
        crs="EPSG:3035",
    )
    dataset.components_power.loads = GeoDataFrame(
        {"bus": ["node_0", "node_1"], "p_mw": [0.1, 0.2]},
        geometry=[Point(0, 0), Point(1000, 0)],
        crs="EPSG:3035",
    )
    dataset.components_power.renewable_powerplants = GeoDataFrame(
        {"bus": ["node_0"], "electrical_capacity_kw": [100.0]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    dataset.components_power.transformers.mv_lv = GeoDataFrame(
        {"bus_hv": ["node_0"], "bus_lv": ["node_0"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    dataset.components_power.substations.hv_mv = GeoDataFrame(
        {"dave_name": ["sub_0", "sub_1"]},
        geometry=[Point(0, 0), Point(1000, 0)],
        crs="EPSG:3035",
    )
    return dataset


def test_clean_disconnected_elements_power(monkeypatch):
    dataset = _power_dataset()
    monkeypatch.setattr(clean_up, "disconnected_nodes", lambda **kwargs: ["node_0"])

    clean_up.clean_disconnected_elements_power(dataset, min_number_nodes=2)

    assert dataset.lv_data.lv_nodes.dave_name.tolist() == ["node_1"]
    # Both fixture lines touch the removed node_0, so no line remains.
    assert dataset.lv_data.lv_lines.empty
    assert dataset.components_power.loads.bus.tolist() == ["node_1"]
    assert dataset.components_power.renewable_powerplants.empty
    assert dataset.components_power.transformers.mv_lv.empty
    assert dataset.components_power.substations.hv_mv.dave_name.tolist() == ["sub_1"]


def test_clean_disconnected_elements_power_requires_dave_name():
    dataset = _power_dataset()
    dataset.lv_data.lv_nodes = GeoDataFrame(
        {"node_type": ["road_junction"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    dataset.lv_data.lv_nodes.index = [5]

    with pytest.raises(ValueError, match="Missing electrical node identifiers"):
        clean_up.clean_disconnected_elements_power(dataset, min_number_nodes=2)


def test_clean_disconnected_elements_power_without_from_bus(monkeypatch):
    dataset = _power_dataset()
    dataset.lv_data.lv_lines = GeoDataFrame(
        {"from_node": ["node_0"], "to_node": ["node_1"]},
        geometry=[LineString([(0, 0), (1000, 0)])],
        crs="EPSG:3035",
    )
    monkeypatch.setattr(clean_up, "disconnected_nodes", lambda **kwargs: ["node_0"])

    clean_up.clean_disconnected_elements_power(dataset, min_number_nodes=2)

    assert len(dataset.lv_data.lv_lines) == 1


def test_clean_disconnected_elements_power_empty_nodes_is_noop():
    dataset = _power_dataset()
    dataset.lv_data.lv_nodes = GeoDataFrame()
    dataset.lv_data.lv_lines = GeoDataFrame()

    clean_up.clean_disconnected_elements_power(dataset, min_number_nodes=2)

    assert dataset.lv_data.lv_nodes.empty


def _gas_dataset():
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [[]], "gas_levels": [["hp"]]})
    dataset.hp_data.hp_junctions = GeoDataFrame(
        {"dave_name": ["junction_0", "junction_1"]},
        geometry=[Point(0, 0), Point(1000, 0)],
        crs="EPSG:3035",
    )
    dataset.hp_data.hp_pipes = GeoDataFrame(
        {
            "from_junction": ["junction_0", "junction_1"],
            "to_junction": ["junction_1", "junction_0"],
        },
        geometry=[
            LineString([(0, 0), (1000, 0)]),
            LineString([(1000, 0), (2000, 0)]),
        ],
        crs="EPSG:3035",
    )
    dataset.components_gas.sinks = GeoDataFrame(
        {"junction": ["junction_0"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    return dataset


def test_clean_disconnected_elements_gas(monkeypatch):
    dataset = _gas_dataset()
    monkeypatch.setattr(clean_up, "disconnected_nodes", lambda **kwargs: ["junction_0"])

    clean_up.clean_disconnected_elements_gas(dataset, min_number_nodes=2)

    assert dataset.hp_data.hp_junctions.dave_name.tolist() == ["junction_1"]
    assert len(dataset.hp_data.hp_pipes) == 1
    assert dataset.components_gas.sinks.empty


def test_clean_disconnected_elements_gas_empty_is_noop():
    dataset = _gas_dataset()
    dataset.hp_data.hp_junctions = GeoDataFrame()
    dataset.hp_data.hp_pipes = GeoDataFrame()

    clean_up.clean_disconnected_elements_gas(dataset, min_number_nodes=2)

    assert dataset.hp_data.hp_junctions.empty


def test_clean_wrong_piplines_drops_self_loops():
    dataset = _gas_dataset()
    dataset.hp_data.hp_pipes = GeoDataFrame(
        {"from_junction": ["j0", "j0"], "to_junction": ["j0", "j1"]},
        geometry=[
            LineString([(0, 0), (0, 0)]),
            LineString([(0, 0), (1000, 0)]),
        ],
        crs="EPSG:3035",
    )

    clean_up.clean_wrong_piplines(dataset)

    assert len(dataset.hp_data.hp_pipes) == 1


def test_clean_wrong_lines_drops_self_loops():
    dataset = _power_dataset()
    dataset.lv_data.lv_lines = GeoDataFrame(
        {"from_bus": ["n0", "n0"], "to_bus": ["n0", "n1"]},
        geometry=[
            LineString([(0, 0), (0, 0)]),
            LineString([(0, 0), (1000, 0)]),
        ],
        crs="EPSG:3035",
    )

    clean_up.clean_wrong_lines(dataset)

    assert len(dataset.lv_data.lv_lines) == 1


def test_clean_up_data_dispatches_power_and_gas(monkeypatch):
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["lv"]], "gas_levels": [["hp"]]})
    calls = []
    bar = _Bar()
    monkeypatch.setattr(clean_up, "create_tqdm", lambda **kwargs: bar)
    for name in (
        "clean_disconnected_elements_power",
        "clean_wrong_lines",
        "clean_disconnected_elements_gas",
        "clean_wrong_piplines",
    ):
        monkeypatch.setattr(clean_up, name, lambda *a, _name=name, **k: calls.append(_name))

    clean_up.clean_up_data(dataset)

    assert calls == [
        "clean_disconnected_elements_power",
        "clean_wrong_lines",
        "clean_disconnected_elements_gas",
        "clean_wrong_piplines",
    ]
    assert bar.closed
    assert bar.updates == [40, 10, 40, 10]


def test_clean_up_data_without_levels(monkeypatch):
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [[]], "gas_levels": [[]]})
    bar = _Bar()
    monkeypatch.setattr(clean_up, "create_tqdm", lambda **kwargs: bar)

    clean_up.clean_up_data(dataset)

    assert bar.updates == [50, 50]
    assert bar.closed
