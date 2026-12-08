# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

"""Shared fixtures for the topology tests (OEP frames with DAVE target layout)."""

import pytest
from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely.geometry import LineString
from shapely.geometry import Point
from shapely.geometry import box


def _substations(voltage):
    return GeoDataFrame(
        {
            "version": ["v1"],
            "subst_id": [1],
            "voltage": [voltage],
            "ags_0": ["123"],
        },
        geometry=[box(0, 0, 1000, 1000)],
        crs="EPSG:3035",
    )


def _hvmv_substations():
    return GeoDataFrame(
        {
            "version": ["v1"],
            "subst_id": [2],
            "voltage": ["20000"],
            "ags_0": ["456"],
        },
        geometry=[box(0, 0, 1000, 1000)],
        crs="EPSG:3035",
    )


def _lines(box_coords):
    return GeoDataFrame(
        {
            "version": ["v1"],
            "subst_id": [1],
            "scn_name": ["Status Quo"],
            "line_id": [10],
            "length": [10.0],
            "s_nom": [100.0],
            "r": [1.0],
            "x": [2.0],
            "g": [0.0],
            "b": [3.0],
            "frequency": [50.0],
            "cables": [3],
            "bus0": [101],
            "bus1": [102],
        },
        geometry=[LineString(box_coords)],
        crs="EPSG:3035",
    )


def _buses(voltage):
    return GeoDataFrame(
        {
            "version": ["v1", "v1"],
            "scn_name": ["Status Quo", "Status Quo"],
            "bus_id": [101, 102],
            "v_nom": [voltage, voltage],
            "current_type": ["AC", "AC"],
            "v_mag_pu_min": [0.9, 0.9],
            "v_mag_pu_max": [1.1, 1.1],
            "geom": ["a", "b"],
        },
        geometry=[Point(100, 100), Point(900, 900)],
        crs="EPSG:3035",
    )


@pytest.fixture
def oep_frames():
    return {
        "ego_dp_ehv_substation": _substations("110000;380000"),
        "ego_dp_hvmv_substation": _hvmv_substations(),
        "ego_pf_hv_line": _lines([(100, 100), (900, 900)]),
        "ego_pf_hv_bus": _buses(110),
        "meta": {"Main": DataFrame({"Titel": ["OEP table"]})},
    }


@pytest.fixture
def ehv_frames(oep_frames):
    frames = dict(oep_frames)
    frames["ego_pf_hv_bus"] = _buses(380)
    return frames


@pytest.fixture
def patch_oep(monkeypatch):
    """Patch the OEP access helpers and geometry/area helpers of a topology module."""

    def _patch(module, frames):
        monkeypatch.setattr(
            module,
            "oep_request",
            lambda table, **kwargs: (frames[table].copy(), frames["meta"]),
        )
        monkeypatch.setattr(
            module, "intersection_with_area", lambda frame, area, *a, **k: frame.copy()
        )
        monkeypatch.setattr(module, "related_sub", lambda point, substations: ("id", "sub", "name"))

    return _patch
