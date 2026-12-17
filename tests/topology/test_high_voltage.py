# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

from geopandas import GeoDataFrame
from shapely.geometry import box

from dave_core.dave_structure import create_empty_dataset

high_voltage = import_module("dave_core.topology.high_voltage")


def _dataset():
    dataset = create_empty_dataset()
    dataset.area = GeoDataFrame(
        {"name": ["area"]},
        geometry=[box(0, 0, 1000, 1000)],
        crs="EPSG:3035",
    )
    return dataset


def test_create_hv_topology(oep_frames, patch_oep):
    dataset = _dataset()
    patch_oep(high_voltage, oep_frames)

    high_voltage.create_hv_topology(dataset)

    assert dataset.components_power.substations.ehv_hv.dave_name.tolist() == ["substation_2_0"]
    assert dataset.components_power.substations.hv_mv.dave_name.tolist() == ["substation_4_0"]
    assert dataset.hv_data.hv_nodes.dave_name.tolist() == ["node_3_0", "node_3_1"]
    lines = dataset.hv_data.hv_lines
    assert len(lines) == 1
    assert lines.iloc[0].dave_name == "line_3_0"
    assert lines.iloc[0].voltage_kv == 110
    assert lines.iloc[0].from_bus == "node_3_0"
    assert lines.iloc[0].to_bus == "node_3_1"
    assert "OEP table" in dataset.meta_data.keys()
    assert lines.iloc[0].r_ohm_per_km == 0.1
    assert lines.iloc[0].parallel == 1.0


def test_create_hv_topology_with_existing_substations(oep_frames, patch_oep):
    dataset = _dataset()
    dataset.components_power.substations.ehv_hv = oep_frames["ego_dp_ehv_substation"].copy()
    dataset.components_power.substations.hv_mv = oep_frames["ego_dp_hvmv_substation"].copy()
    frames = dict(oep_frames)
    empty_lines = oep_frames["ego_pf_hv_line"].iloc[0:0].copy()
    frames["ego_pf_hv_line"] = empty_lines
    patch_oep(high_voltage, frames)

    high_voltage.create_hv_topology(dataset)

    assert dataset.hv_data.hv_nodes.empty
    assert dataset.hv_data.hv_lines.empty
