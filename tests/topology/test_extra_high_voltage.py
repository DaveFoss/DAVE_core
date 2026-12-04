# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

import pytest
from geopandas import GeoDataFrame
from shapely.geometry import box

from dave_core import create_grid
from dave_core.dave_structure import create_empty_dataset

extra_high_voltage = import_module("dave_core.topology.extra_high_voltage")


def _dataset():
    dataset = create_empty_dataset()
    dataset.area = GeoDataFrame(
        {"name": ["area"]},
        geometry=[box(0, 0, 1000, 1000)],
        crs="EPSG:3035",
    )
    return dataset


def test_create_ehv_topology(ehv_frames, patch_oep):
    dataset = _dataset()
    patch_oep(extra_high_voltage, ehv_frames)

    extra_high_voltage.create_ehv_topology(dataset)

    assert dataset.components_power.substations.ehv_hv.dave_name.tolist() == ["substation_2_0"]
    nodes = dataset.ehv_data.ehv_nodes
    assert nodes.dave_name.tolist() == ["node_1_0", "node_1_1"]
    assert set(nodes.voltage_kv) == {380}
    lines = dataset.ehv_data.ehv_lines
    assert len(lines) == 1
    assert lines.iloc[0].dave_name == "line_1_0"
    assert lines.iloc[0].voltage_level == 1
    assert lines.iloc[0].from_bus == "node_1_0"
    assert lines.iloc[0].to_bus == "node_1_1"
    assert "OEP table" in dataset.meta_data.keys()


def test_create_ehv_topology_without_lines(ehv_frames, patch_oep):
    dataset = _dataset()
    frames = dict(ehv_frames)
    frames["ego_pf_hv_line"] = ehv_frames["ego_pf_hv_line"].iloc[0:0].copy()
    patch_oep(extra_high_voltage, frames)

    extra_high_voltage.create_ehv_topology(dataset)

    assert dataset.ehv_data.ehv_nodes.empty
    assert dataset.ehv_data.ehv_lines.empty


@pytest.mark.local
def test_ehv_topo():
    """Generate an extra high voltage grid for a real federal state (network data)."""
    grid_data = create_grid(
        federal_state=["Hessen"],
        power_levels=["ehv"],
        transformers=False,
        renewable_powerplants=False,
        conventional_powerplants=False,
        loads=False,
        save_data=False,
    )
    assert not grid_data.ehv_data.ehv_nodes.empty
    assert not grid_data.ehv_data.ehv_lines.empty
