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

cp = import_module("dave_core.converter.create_pandapipes")


def _gas_dataset(with_ext_grid=True):
    dataset = create_empty_dataset()
    dataset.dave_version = "1.0"
    dataset.target_input = DataFrame(
        {
            "typ": ["own area"],
            "data": ["x"],
            "power_levels": [["lv"]],
            "gas_levels": [["hp"]],
        }
    )
    dataset.hp_data.hp_junctions = GeoDataFrame(
        {
            "dave_name": ["j0", "j1"],
            "source_id": [101, 102],
            "source_name": ["j0", "j1"],
            "source": ["SIMONE", "SIMONE"],
            "height_m": [1.0, 2.0],
            "Pset_barg": [50.0, None] if with_ext_grid else [None, None],
        },
        geometry=[Point(0, 0), Point(1, 0)],
        crs="EPSG:4326",
    )
    dataset.hp_data.hp_pipes = GeoDataFrame(
        {
            "dave_name": ["p0"],
            "from_junction": ["j0"],
            "to_junction": ["j1"],
            "length_km": [1.0],
            "diameter_mm": [100.0],
            "max_pressure_bar": [50.0],
            "max_cap_M_m3_per_d": [1000.0],
            "roughness_mm": [0.1],
        },
        geometry=[LineString([(0, 0), (1, 0)])],
        crs="EPSG:4326",
    )
    dataset.components_gas.compressors = GeoDataFrame(
        {"from_junction": [], "to_junction": []},
        geometry=[],
    )
    dataset.components_gas.valves = GeoDataFrame(
        {"from_junction": [], "to_junction": [], "diameter_mm": []},
        geometry=[],
    )
    return dataset


def test_create_pandapipes_junctions_pipes_and_ext_grid():
    net = cp.create_pandapipes(_gas_dataset(), save_data=False, idx_ref="name")

    assert len(net.junction) == 2
    assert net.junction.name.to_list() == ["j0", "j1"]
    assert net.junction.source_id.to_list() == [101, 102]
    assert len(net.pipe) == 1
    assert net.pipe.inner_diameter_mm.iloc[0] == pytest.approx(100.0)
    assert net.pipe.k_mm.iloc[0] == pytest.approx(0.1)
    assert len(net.ext_grid) == 1

    assert net["dave_version"] == "1.0"


def test_create_pandapipes_without_pset_barg_warns_and_uses_dummy():
    with pytest.warns(UserWarning, match="No Pset_barg found"):
        net = cp.create_pandapipes(
            _gas_dataset(with_ext_grid=False), save_data=False, idx_ref="name"
        )

    assert len(net.ext_grid) == 1
    assert net.ext_grid.p_bar.iloc[0] == pytest.approx(50.0)


def test_create_pandapipes_drops_circle_and_zero_length_pipes():
    dataset = _gas_dataset()
    dataset.hp_data.hp_junctions = GeoDataFrame(
        {
            "dave_name": ["j0", "j1"],
            "source_id": [101, 102],
            "source_name": ["j0", "j1"],
            "source": ["SIMONE", "SIMONE"],
            "height_m": [1.0, 1.0],
            "Pset_barg": [50.0, None],
        },
        geometry=[Point(0, 0), Point(1, 0)],
        crs="EPSG:4326",
    )
    dataset.hp_data.hp_pipes = GeoDataFrame(
        {
            "dave_name": ["circle", "zero", "ok"],
            "from_junction": ["j0", "j0", "j0"],
            "to_junction": ["j0", "j1", "j1"],
            "length_km": [1.0, 0.0, 1.0],
            "diameter_mm": [100.0, 100.0, 100.0],
            "max_pressure_bar": [50.0, 50.0, 50.0],
        },
        geometry=[
            LineString([(0, 0), (0, 0)]),
            LineString([(0, 0), (1, 0)]),
            LineString([(0, 0), (1, 0)]),
        ],
        crs="EPSG:4326",
    )

    net = cp.create_pandapipes(dataset, save_data=False, idx_ref="name")

    assert net.pipe.name.to_list() == ["ok"]


def test_create_pandapipes_gas_processing_is_identity():
    net = cp.create_pandapipes(_gas_dataset(), save_data=False, idx_ref="name")

    assert cp.gas_processing(net) is net


def test_create_pandapipes_sinks_sources_compressors_and_valves():
    dataset = _gas_dataset()
    dataset.components_gas.sinks = DataFrame(
        {
            "dave_name": ["sink_0"],
            "junction": ["j1"],
            "mdot_kg_per_s": [0.5],
        }
    )
    dataset.components_gas.sources = DataFrame(
        {
            "dave_name": ["source_0"],
            "junction": ["j0"],
            "mdot_kg_per_s": [0.25],
        }
    )
    dataset.components_gas.compressors = DataFrame(
        {
            "dave_name": ["comp_0"],
            "from_junction": [101],
            "to_junction": [102],
            "max_cap_M_m3_per_d": [1000.0],
            "max_pressure_bar": [50.0],
        }
    )
    dataset.components_gas.valves = DataFrame(
        {
            "dave_name": ["valve_0"],
            "from_junction": [102],
            "to_junction": [101],
            "diameter_mm": [100.0],
            "opened": [True],
        }
    )

    net = cp.create_pandapipes(dataset, save_data=False, idx_ref="name")

    assert net.sink.name.to_list() == ["sink_0"]
    assert net.sink.mdot_kg_per_s.to_list() == [0.5]
    assert net.source.name.to_list() == ["source_0"]
    assert net.source.mdot_kg_per_s.to_list() == [0.25]
    assert len(net.compressor) == 1
    assert net.compressor.from_junction.to_list() == [0]
    assert net.compressor.to_junction.to_list() == [1]
    assert len(net.valve) == 1
    assert net.valve.junction.to_list() == [1]
    assert net.valve.element.to_list() == [0]
