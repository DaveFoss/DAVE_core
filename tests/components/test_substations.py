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
from dave_core.settings import dave_settings

substations = import_module("dave_core.components.substations")


def _meta():
    return {"Main": DataFrame({"Titel": ["oep dataset"]})}


def _substation_frame(column):
    return GeoDataFrame(
        {
            "version": ["v1", "v1", "v1"],
            column: [1, 2, 3],
            "voltage": ["20", "20", "20"],
            "ags_0": ["a", "b", "c"],
        },
        geometry=[
            Point(0, 0),
            LineString([(0, 0), (1, 1)]),
            box(0, 0, 1000, 1000),
        ],
        crs="EPSG:3035",
    )


def test_create_hv_mv_substations_from_datapool(monkeypatch):
    dataset = create_empty_dataset()
    monkeypatch.setattr(
        substations,
        "oep_request",
        lambda table: (_substation_frame("subst_id"), _meta()),
    )
    monkeypatch.setattr(
        substations,
        "intersection_with_area",
        lambda frame, area: frame[frame.geometry.geom_type == "Polygon"],
    )

    result = substations.create_hv_mv_substations(dataset)

    assert len(result) == 1
    assert result.iloc[0].voltage_level == 4
    assert result.iloc[0].dave_name == "substation_4_0"
    assert result.crs == dave_settings["crs_main"]
    assert "oep dataset" in dataset.meta_data.keys()
    assert len(dataset.components_power.substations.hv_mv) == 1


def test_create_hv_mv_substations_existing_is_copied():
    dataset = create_empty_dataset()
    dataset.components_power.substations.hv_mv = GeoDataFrame(
        {"dave_name": ["existing"]},
        geometry=[box(0, 0, 1, 1)],
        crs="EPSG:3035",
    )

    result = substations.create_hv_mv_substations(dataset)

    assert result.dave_name.tolist() == ["existing"]
    assert result is not dataset.components_power.substations.hv_mv


def test_create_mv_lv_substations_from_datapool(monkeypatch):
    dataset = create_empty_dataset()
    monkeypatch.setattr(
        substations,
        "oep_request",
        lambda table: (_substation_frame("mvlv_subst_id"), _meta()),
    )
    monkeypatch.setattr(
        substations,
        "intersection_with_area",
        lambda frame, area: frame[frame.geometry.geom_type == "Polygon"],
    )

    result = substations.create_mv_lv_substations(dataset)

    assert len(result) == 1
    assert result.iloc[0].voltage_level == 6
    assert result.iloc[0].dave_name == "substation_6_0"
    assert len(dataset.components_power.substations.mv_lv) == 1


def test_create_mv_lv_substations_existing_is_copied():
    dataset = create_empty_dataset()
    dataset.components_power.substations.mv_lv = GeoDataFrame(
        {"dave_name": ["existing"]},
        geometry=[box(0, 0, 1, 1)],
        crs="EPSG:3035",
    )

    result = substations.create_mv_lv_substations(dataset)

    assert result.dave_name.tolist() == ["existing"]
