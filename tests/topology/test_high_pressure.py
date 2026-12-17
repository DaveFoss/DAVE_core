# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely.geometry import LineString
from shapely.geometry import Point
from shapely.geometry import box

from dave_core.dave_structure import create_empty_dataset

high_pressure = import_module("dave_core.topology.high_pressure")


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


def _pipe(length, diameter=100.0, roughness=0.1, pressure_max=50.0):
    return {
        "length": {"@value": length},
        "diameter": {"@value": diameter},
        "roughness": {"@value": roughness},
        "pressureMax": {"@value": pressure_max},
    }


def _dataset():
    dataset = create_empty_dataset()
    dataset.area = GeoDataFrame(
        {"name": ["area"]},
        geometry=[box(0, 0, 1000, 1000)],
        crs="EPSG:3035",
    )
    return dataset


def _scigrid_data():
    nodes = GeoDataFrame(
        {
            "id": [1, 2, 3],
            "name": ["a", "b", "c"],
            "param": [str({"entsog_key": "k1"}), str({}), str({})],
        },
        geometry=[Point(100, 100), Point(200, 200), Point(5000, 5000)],
        crs="EPSG:3035",
    )
    pipe_param = {
        "diameter_mm": 100.0,
        "is_H_gas": 1,
        "is_bothDirection": 0,
        "length_km": 10.0,
        "max_cap_M_m3_per_d": 1000.0,
        "max_pressure_bar": 50.0,
        "operator_name": "op",
    }
    pipe_param_without_operator = dict(pipe_param)
    pipe_param_without_operator.pop("operator_name")
    pipes = GeoDataFrame(
        {
            "id": [10, 11],
            "name": ["p1", "p2"],
            "node_id": ["[1, 2]", "[1, 3]"],
            "param": [str(pipe_param), str(pipe_param_without_operator)],
        },
        geometry=[
            LineString([(100, 100), (200, 200)]),
            LineString([(100, 100), (5000, 5000)]),
        ],
        crs="EPSG:3035",
    )
    return {"nodes": nodes, "pipe_segments": pipes}


def test_gaslib_pipe_clustering(monkeypatch):
    gaslib = {
        "connections": {
            "pipe": [
                _pipe(10.0, 100.0, 0.1, 50.0),
                _pipe(10.0, 200.0, 0.2, 60.0),
                _pipe(20.0, 300.0, 0.3, 70.0),
            ]
        }
    }
    monkeypatch.setattr(high_pressure, "read_gaslib", lambda: (gaslib, {}))

    result = high_pressure.gaslib_pipe_clustering()

    assert result[10.0]["pipesUsedForData"] == 2
    assert result[10.0]["diameter"] == 200.0
    assert result[10.0]["roughness"] == 0.2
    assert result[10.0]["pressureMax"] == 60.0
    assert result[20.0]["pipesUsedForData"] == 1


def test_create_hp_topology(monkeypatch):
    dataset = _dataset()
    meta = {"Main": DataFrame({"Titel": ["scigrid"]})}
    monkeypatch.setattr(high_pressure, "read_scigridgas_iggielgn", lambda: (_scigrid_data(), meta))
    monkeypatch.setattr(
        high_pressure,
        "intersection_with_area",
        lambda frame, area: frame[frame.scigrid_id != 3].copy() if "scigrid_id" in frame else frame,
    )
    monkeypatch.setattr(
        high_pressure, "from_geopandas", lambda obj, npartitions=None: _FakeDask(obj)
    )
    monkeypatch.setattr(
        high_pressure,
        "gaslib_pipe_clustering",
        lambda: {10.0: {"roughness": 0.1}, 20.0: {"roughness": 0.3}},
    )

    high_pressure.create_hp_topology(dataset)

    junctions = dataset.hp_data.hp_junctions
    assert junctions.dave_name.tolist() == ["junction_1_0", "junction_1_1", "junction_1_2"]
    assert junctions.iloc[0].entsog_key == "k1"
    assert junctions.iloc[0].pressure_level == 1
    assert not junctions.iloc[0].is_export
    assert junctions.iloc[2].external
    assert junctions.iloc[2].is_export

    pipes = dataset.hp_data.hp_pipes
    assert len(pipes) == 2
    assert pipes.iloc[0].dave_name == "pipe_1_0"
    assert pipes.iloc[0].from_junction == "junction_1_0"
    assert pipes.iloc[0].to_junction == "junction_1_1"
    assert pipes.iloc[1].to_junction == "junction_1_2"
    assert pipes.iloc[0].is_H_gas
    assert not pipes.iloc[0].is_bothDirection
    assert pipes.iloc[0].operator_name == "op"
    assert pipes.iloc[1].operator_name == ""
    assert pipes.iloc[0].roughness == 0.1
    assert "scigrid" in dataset.meta_data.keys()


def test_create_hp_topology_with_single_junction_is_noop(monkeypatch):
    dataset = _dataset()
    meta = {"Main": DataFrame({"Titel": ["scigrid"]})}
    monkeypatch.setattr(high_pressure, "read_scigridgas_iggielgn", lambda: (_scigrid_data(), meta))
    monkeypatch.setattr(
        high_pressure,
        "intersection_with_area",
        lambda frame, area: frame[frame.scigrid_id == 1].copy() if "scigrid_id" in frame else frame,
    )

    high_pressure.create_hp_topology(dataset)

    assert dataset.hp_data.hp_junctions.empty
    assert dataset.hp_data.hp_pipes.empty
