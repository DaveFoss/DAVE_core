# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely import wkb
from shapely.geometry import Point
from shapely.geometry import box

from dave_core.dave_structure import create_empty_dataset
from dave_core.settings import dave_settings

transformers = import_module("dave_core.components.transformers")


class _Bar:
    def update(self, value):
        pass


def _meta():
    return {"Main": DataFrame({"Titel": ["oep dataset"]})}


def _substation(name="sub_0", subst_id=1):
    return {
        "dave_name": name,
        "ego_subst_id": subst_id,
        "ego_version": "v1",
        "osm_id": ["1"],
        "osm_www": ["www"],
        "subst_name": "Substation",
        "operator": "Operator",
        "Gemeindeschluessel": "123",
        "geometry": box(0, 0, 1000, 1000),
        "point": wkb.dumps(Point(9.0, 51.0), hex=True),
        "power_type": None,
        "substation": None,
        "frequency": None,
        "ref": None,
        "dbahn": None,
        "status": None,
        "otg_id": None,
        "geom": None,
    }


def _substation_frame(rows):
    return GeoDataFrame(rows, geometry="geometry", crs="EPSG:3035")


def test_create_transformer_matching_substation_ids():
    mv_buses = GeoDataFrame(
        {
            "node_type": ["mvlv_substation", "road_junction"],
            "ego_subst_id": [1, 2],
            "dave_name": ["mv_node", "road_node"],
        },
        geometry=[Point(0, 0), Point(1000, 1000)],
        crs="EPSG:3035",
    )
    lv_buses = GeoDataFrame(
        {
            "ego_subst_id": [1, 2],
            "dave_name": ["lv_node", "other_lv"],
            "node_type": ["mvlv_substation", "road_junction"],
        },
        geometry=[Point(0, 0), Point(1000, 1000)],
        crs="EPSG:3035",
    )
    substation = _substation_frame([_substation()]).iloc[0]

    result = transformers.create_transformer(substation, mv_buses, lv_buses)

    assert result[0] == "mv_node"
    assert result[1] == "lv_node"
    assert result[2] == dave_settings["mv_voltage"]
    assert result[4] == 6


def test_create_transformer_falls_back_to_nearest_nodes():
    mv_buses = GeoDataFrame(
        {
            "node_type": ["road_junction", "road_junction"],
            "dave_name": ["near", "far"],
        },
        geometry=[Point(500, 500), Point(5000, 5000)],
        crs="EPSG:3035",
    )
    lv_buses = GeoDataFrame(
        {
            "node_type": ["road_junction", "road_junction"],
            "dave_name": ["lv_near", "lv_far"],
        },
        geometry=[Point(500, 500), Point(5000, 5000)],
        crs="EPSG:3035",
    )
    substation = _substation_frame([_substation()]).iloc[0]

    result = transformers.create_transformer(substation, mv_buses, lv_buses)

    assert result[0] == "near"
    assert result[1] == "lv_near"


def test_create_mv_nodes_from_wkb_points():
    substations = _substation_frame([_substation()])

    result = transformers.create_mv_nodes(substations, "hvmv_substation")

    assert result.node_type.tolist() == ["hvmv_substation"]
    assert result.voltage_level.tolist() == [5]
    assert result.voltage_kv.tolist() == [dave_settings["mv_voltage"]]
    assert result.source.tolist() == ["OEP"]
    assert result.dave_name.tolist() == ["node_5_0"]
    assert result.geometry.iloc[0].x > 1e6


def test_create_mv_nodes_from_existing_point_geometry():
    substations = GeoDataFrame(
        {
            "dave_name": ["sub_0"],
            "point": [None],
        },
        geometry=[Point(4500000.0, 3200000.0)],
        crs="EPSG:3035",
    )

    result = transformers.create_mv_nodes(substations, "mvlv_substation")

    assert result.geometry.iloc[0] == Point(4500000.0, 3200000.0)


def test_create_hv_mv_trafos_creates_nodes_and_transformers(monkeypatch):
    dataset = create_empty_dataset()
    substations = _substation_frame([_substation()])
    monkeypatch.setattr(transformers, "create_hv_mv_substations", lambda grid_data: substations)

    hv_bus = GeoDataFrame(
        {
            "ego_bus_id": [10],
            "ego_version": ["v1"],
            "ego_scn_name": ["Status Quo"],
            "voltage_kv": [110.0],
            "current_type": ["AC"],
            "v_mag_pu_min": [0.9],
            "v_mag_pu_max": [1.1],
            "geom": ["x"],
            "ego_subst_id": [1],
        },
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )

    def fake_oep(table):
        return hv_bus.copy(), _meta()

    monkeypatch.setattr(transformers, "oep_request", fake_oep)
    monkeypatch.setattr(
        transformers,
        "intersection_with_area",
        lambda frame, area, remove_columns=True: frame,
    )

    transformers.create_hv_mv_trafos(dataset, _Bar())

    assert "oep dataset" in dataset.meta_data.keys()
    assert len(dataset.hv_data.hv_nodes) == 1
    assert len(dataset.mv_data.mv_nodes) == 1
    trafos = dataset.components_power.transformers.hv_mv
    assert len(trafos) == 1
    assert trafos.iloc[0].voltage_level == 4
    assert trafos.iloc[0].bus_hv == "node_3_0"
    assert trafos.iloc[0].bus_lv == "node_5_0"
    assert trafos.iloc[0].dave_name == "trafo_4_0"


def test_create_hv_mv_trafos_without_substations_is_noop(monkeypatch):
    dataset = create_empty_dataset()
    monkeypatch.setattr(
        transformers,
        "create_hv_mv_substations",
        lambda grid_data: GeoDataFrame(),
    )

    transformers.create_hv_mv_trafos(dataset, _Bar())

    assert dataset.components_power.transformers.hv_mv.empty


def test_create_transformers_dispatch(monkeypatch):
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["ehv", "hv", "mv", "lv"]]})
    dataset.ehv_data.ehv_nodes = GeoDataFrame(
        {"dave_name": ["node_1_0"]}, geometry=[Point(0, 0)], crs="EPSG:3035"
    )
    dataset.hv_data.hv_nodes = GeoDataFrame(
        {"dave_name": ["node_3_0"]}, geometry=[Point(0, 0)], crs="EPSG:3035"
    )
    calls = []
    monkeypatch.setattr(
        transformers, "create_ehv_hv_trafos", lambda g, p, b: calls.append("ehv_hv")
    )
    monkeypatch.setattr(transformers, "create_hv_mv_trafos", lambda g, b: calls.append("hv_mv"))
    monkeypatch.setattr(transformers, "create_mv_lv_trafos", lambda g, p, b: calls.append("mv_lv"))

    transformers.create_transformers(dataset)

    assert calls == ["ehv_hv", "hv_mv", "mv_lv"]


def test_create_transformers_skips_when_data_exists(monkeypatch):
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["ehv", "hv", "mv", "lv"]]})
    dataset.components_power.transformers.hv_mv = GeoDataFrame({"x": [1]})
    dataset.components_power.transformers.mv_lv = GeoDataFrame({"x": [1]})
    calls = []
    monkeypatch.setattr(
        transformers, "create_ehv_hv_trafos", lambda g, p, b: calls.append("ehv_hv")
    )
    monkeypatch.setattr(transformers, "create_hv_mv_trafos", lambda g, b: calls.append("hv_mv"))
    monkeypatch.setattr(transformers, "create_mv_lv_trafos", lambda g, p, b: calls.append("mv_lv"))

    transformers.create_transformers(dataset)

    assert calls == []
