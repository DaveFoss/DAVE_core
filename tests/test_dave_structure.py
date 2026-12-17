# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

import pytest
from geopandas import GeoDataFrame
from pandas import DataFrame

from dave_core.dave_structure import create_empty_dataset
from dave_core.dave_structure import davestructure
from dave_core.settings import dave_settings


def test_create_empty_dataset_returns_davestructure():
    dataset = create_empty_dataset()
    assert isinstance(dataset, davestructure)
    assert dataset.coordinate_system == dave_settings["crs_main"]
    assert isinstance(dataset.dave_version, str)


def test_create_empty_dataset_contains_all_sections():
    dataset = create_empty_dataset()

    for key in ("area", "target_input", "buildings", "road_data", "landuse", "railways"):
        assert key in dataset
    for key in ("ehv_data", "hv_data", "mv_data", "lv_data"):
        assert isinstance(dataset[key], davestructure)
    for key in ("compressors", "sinks", "sources", "storages_gas", "valves"):
        assert key in dataset.components_gas


def test_create_empty_dataset_tables_are_empty():
    dataset = create_empty_dataset()

    assert dataset.area.empty
    assert dataset.target_input.empty
    assert dataset.hp_data.hp_junctions.empty
    assert dataset.components_power.transformers.mv_lv.empty


@pytest.mark.xfail(
    strict=True,
    raises=AttributeError,
    reason="davestructure does not provide the deepcopy method used by its copy constructor",
)
def test_davestructure_copy_constructor_deep_copies():
    original = create_empty_dataset()
    original.target_input = DataFrame({"value": [1]})

    copied = davestructure(original)

    copied.target_input["value"] = 2
    assert original.target_input["value"].iloc[0] == 1
    assert copied.target_input["value"].iloc[0] == 2


def test_davestructure_accepts_geodataframes():
    structure = davestructure({"table": GeoDataFrame([])})
    assert "table" in structure
    assert structure["table"].empty
