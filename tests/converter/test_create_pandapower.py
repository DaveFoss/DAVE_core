# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

import pytest
from geopandas import GeoDataFrame
from pandapower.create import create_bus
from pandapower.create import create_empty_network
from pandapower.create import create_line_from_parameters
from pandas import DataFrame
from shapely.geometry import LineString
from shapely.geometry import MultiLineString
from shapely.geometry import Point

cp = import_module("dave_core.converter.create_pandapower")


@pytest.fixture
def net_with_buses():
    net = create_empty_network()
    for name in ("node_a", "node_b", "node_c"):
        create_bus(net, vn_kv=20.0, name=name)
    return net


def test_create_pp_buses_renames_columns():
    net = create_empty_network()
    buses = GeoDataFrame(
        {
            "dave_name": ["node_a", "node_b"],
            "voltage_kv": [20.0, 0.4],
            "type": ["b", None],
            "in_service": [None, False],
        },
        geometry=[Point(0, 0), Point(1, 1)],
        crs="EPSG:4326",
    )

    cp.create_pp_buses(net, buses)

    assert net.bus.name.to_list() == ["node_a", "node_b"]
    assert net.bus.vn_kv.to_list() == [20.0, 0.4]
    assert net.bus.type.to_list() == ["b", "b"]
    assert net.bus.in_service.to_list() == [True, False]


def test_create_pp_buses_without_names_and_optional_columns():
    net = create_empty_network()
    buses = GeoDataFrame(
        {"vn_kv": [20.0]},
        geometry=[Point(0, 0)],
        crs="EPSG:4326",
    )

    cp.create_pp_buses(net, buses)

    assert net.bus.name.to_list() == ["node_0"]


def test_create_pp_ehvhv_lines_with_line_and_multiline(net_with_buses):
    lines = GeoDataFrame(
        {
            "dave_name": ["line_a", "line_b"],
            "from_bus": ["node_a", "node_b"],
            "to_bus": ["node_b", "node_c"],
            "length_km": [1.0, 2.0],
            "type": [None, "ol"],
            "r_ohm_per_km": [0.1, 0.2],
            "x_ohm_per_km": [0.1, 0.2],
            "c_nf_per_km": [0.0, 0.0],
            "max_i_ka": [0.4, 0.4],
        },
        geometry=[
            LineString([(0, 0), (1, 1)]),
            MultiLineString([[(1, 1), (2, 2)], [(2, 2), (3, 3)]]),
        ],
        crs="EPSG:4326",
    )

    cp.create_pp_ehvhv_lines(net_with_buses, lines)

    assert len(net_with_buses.line) == 2
    assert net_with_buses.line.type.to_list() == ["ol", "ol"]


def test_create_pp_ehvhv_lines_without_dave_name(net_with_buses):
    lines = GeoDataFrame(
        {
            "from_bus": [0],
            "to_bus": [1],
            "length_km": [1.0],
            "type": [None],
            "r_ohm_per_km": [0.1],
            "x_ohm_per_km": [0.1],
            "c_nf_per_km": [0.0],
            "max_i_ka": [0.4],
        },
        geometry=[LineString([(0, 0), (1, 1)])],
        crs="EPSG:4326",
    )

    cp.create_pp_ehvhv_lines(net_with_buses, lines)

    assert net_with_buses.line.name.to_list() == ["line_0"]


def test_create_pp_mvlv_lines_with_standard_types(net_with_buses):
    lines = GeoDataFrame(
        {
            "dave_name": ["line_a", "line_b"],
            "from_bus": ["node_a", "node_b"],
            "to_bus": ["node_b", "node_c"],
            "length_km": [1.0, 2.0],
            "voltage_level": [5, 7],
            "df": [None, 0.9],
            "parallel": [None, 2],
            "in_service": [None, False],
        },
        geometry=[LineString([(0, 0), (1, 1)]), LineString([(1, 1), (2, 2)])],
        crs="EPSG:4326",
    )

    cp.create_pp_mvlv_lines(net_with_buses, lines)

    assert len(net_with_buses.line) == 2
    assert net_with_buses.line.df.to_list() == [1.0, 0.9]
    assert net_with_buses.line.parallel.to_list() == [1, 2]
    assert net_with_buses.line.in_service.to_list() == [True, False]


def test_create_pp_mvlv_lines_without_dave_name():
    net = create_empty_network()
    create_bus(net, vn_kv=20.0, name="node_7_0")
    create_bus(net, vn_kv=20.0, name="node_7_1")
    lines = GeoDataFrame(
        {
            "from_bus": [0],
            "to_bus": [1],
            "length_km": [1.0],
            "voltage_level": [5],
            "std_type": ["NA2XS2Y 1x240 RM/25 12/20 kV"],
        },
        geometry=[LineString([(0, 0), (1, 1)])],
        crs="EPSG:4326",
    )

    cp.create_pp_mvlv_lines(net, lines)

    assert net.line.name.to_list() == ["line_0"]


def _empty_dataset():
    from dave_core.dave_structure import create_empty_dataset  # noqa: PLC0415

    return create_empty_dataset()


def _bus_frame(**extra):
    data = {
        "dave_name": ["trafo_0"],
        "bus_hv": ["node_a"],
        "bus_lv": ["node_b"],
    }
    data.update(extra)
    return DataFrame(data)


def test_create_pp_trafos_ehvhv(net_with_buses):
    dataset = _empty_dataset()
    dataset.components_power.transformers.ehv_ehv = _bus_frame(
        s_nom_mva=[100.0],
        voltage_kv_hv=[380.0],
        voltage_kv_lv=[110.0],
        phase_shift=[0.0],
    )

    cp.create_pp_trafos(net_with_buses, dataset)

    assert len(net_with_buses.trafo) == 1
    assert net_with_buses.trafo.vn_hv_kv.iloc[0] == 380.0


def test_create_pp_trafos_mvlv_from_std_type(net_with_buses):
    dataset = _empty_dataset()
    dataset.components_power.transformers.mv_lv = _bus_frame(voltage_level=[6])

    cp.create_pp_trafos(net_with_buses, dataset)

    assert len(net_with_buses.trafo) == 1
    assert net_with_buses.trafo.std_type.iloc[0] == cp.dave_settings["mvlv_trafo_std_type"]


def test_create_pp_sgens_and_gens(net_with_buses):
    net = net_with_buses
    sgens = DataFrame(
        {
            "dave_name": ["ren_0"],
            "name": ["plant_0"],
            "bus": ["node_a"],
            "electrical_capacity_kw": [1000.0],
            "generation_type": ["wind"],
        }
    )
    gens = DataFrame(
        {
            "dave_name": ["con_0"],
            "name": ["plant_1"],
            "bus": ["node_b"],
            "electrical_capacity_mw": [10.0],
            "type": ["gas"],
            "fuel": ["gas"],
        }
    )

    cp.create_pp_sgens(net, sgens)
    cp.create_pp_gens(net, gens)

    assert net.sgen.p_mw.to_list() == [1.0]
    assert net.sgen.name.to_list() == ["ren_0"]
    assert net.sgen.type.to_list() == ["wind"]
    assert net.gen.p_mw.to_list() == [10.0]
    assert net.gen.name.to_list() == ["con_0"]


def test_create_pp_sgens_and_gens_without_optional_columns(net_with_buses):
    net = net_with_buses
    cp.create_pp_sgens(
        net,
        DataFrame({"bus": ["node_a"], "electrical_capacity_kw": [500.0]}),
    )
    cp.create_pp_gens(net, DataFrame({"bus": ["node_b"], "p_mw": [1.0]}))

    assert net.sgen.name.to_list() == ["ren_powerplants_0"]
    assert net.gen.name.to_list() == ["con_powerplants_0"]


def test_create_pp_loads_with_and_without_optional_columns(net_with_buses):
    net = net_with_buses
    cp.create_pp_loads(
        net,
        DataFrame(
            {
                "bus": ["node_a"],
                "p_mw": [1.0],
                "q_mvar": [0.1],
                "name": ["load_0"],
                "scaling": [0.5],
                "in_service": [False],
                "type": ["wye"],
            }
        ),
    )
    cp.create_pp_loads(net, DataFrame({"bus": ["node_b"], "p_mw": [2.0], "name": ["load_1"]}))

    assert net.load.p_mw.to_list() == [1.0, 2.0]
    assert net.load.scaling.to_list() == [0.5, 1.0]
    assert net.load.in_service.to_list() == [False, True]


def test_create_pp_ext_grid_ehv_with_generator(net_with_buses):
    dataset = _empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["ehv"]]})
    dataset.ehv_data.ehv_nodes = GeoDataFrame({"dave_name": ["node_a"]})
    net = net_with_buses
    cp.create_pp_gens(net, DataFrame({"bus": ["node_a"], "p_mw": [5.0]}))

    cp.create_pp_ext_grid(net, dataset)

    assert net.gen.slack.to_list() == [True]


def test_create_pp_ext_grid_ehv_without_generator(net_with_buses):
    dataset = _empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["ehv"]]})
    dataset.ehv_data.ehv_nodes = GeoDataFrame({"dave_name": ["node_a"]})

    cp.create_pp_ext_grid(net_with_buses, dataset)

    assert len(net_with_buses.ext_grid) == 1
    assert net_with_buses.ext_grid.voltage_level.to_list() == [1]


def test_create_pp_ext_grid_hv_with_trafo(net_with_buses):
    dataset = _empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["hv"]]})
    dataset.hv_data.hv_nodes = GeoDataFrame({"dave_name": ["node_a"]})
    dataset.components_power.transformers.ehv_hv = _bus_frame()

    cp.create_pp_ext_grid(net_with_buses, dataset)

    assert net_with_buses.ext_grid.voltage_level.to_list() == [2]


def test_create_pp_ext_grid_hv_open_ends(net_with_buses):
    dataset = _empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["hv"]]})
    dataset.hv_data.hv_nodes = GeoDataFrame(
        {"dave_name": ["node_a", "node_b", "node_c"]},
    )
    dataset.hv_data.hv_lines = GeoDataFrame(
        {"from_bus": ["node_a", "node_b"], "to_bus": ["node_b", "node_c"]}
    )
    dataset.components_power.transformers.hv_mv = DataFrame({"bus_hv": []})

    cp.create_pp_ext_grid(net_with_buses, dataset)

    assert net_with_buses.ext_grid.voltage_level.to_list() == [2, 2]


def test_create_pp_ext_grid_mv(net_with_buses):
    dataset = _empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["mv"]]})
    dataset.components_power.transformers.hv_mv = _bus_frame()

    cp.create_pp_ext_grid(net_with_buses, dataset)

    assert net_with_buses.ext_grid.voltage_level.to_list() == [4]


def test_create_pp_ext_grid_lv(net_with_buses):
    dataset = _empty_dataset()
    dataset.target_input = DataFrame({"power_levels": [["lv"]]})
    dataset.components_power.transformers.mv_lv = _bus_frame()

    cp.create_pp_ext_grid(net_with_buses, dataset)

    assert net_with_buses.ext_grid.voltage_level.to_list() == [6]


def _frames_for_processing():
    net = create_empty_network()
    create_bus(net, vn_kv=20.0, name="bus_0")
    create_bus(net, vn_kv=20.0, name="bus_1")
    create_line_from_parameters(
        net,
        0,
        1,
        length_km=1.0,
        r_ohm_per_km=0.1,
        x_ohm_per_km=0.1,
        c_nf_per_km=0.0,
        max_i_ka=0.4,
    )
    net.gen = DataFrame({"p_mw": [1.0]}, index=["gen_0"])
    net.switch = DataFrame({"bus": [0, 0]}, index=[0, 1])
    return net


@pytest.fixture
def patch_processing(monkeypatch):
    calls = {"dropped_buses": [], "dropped_lines": [], "switches": []}
    monkeypatch.setattr(cp, "drop_buses", lambda net, buses: calls["dropped_buses"].append(buses))
    monkeypatch.setattr(cp, "drop_lines", lambda net, lines: calls["dropped_lines"].append(lines))
    monkeypatch.setattr(
        cp,
        "create_replacement_switch_for_branch",
        lambda net, element_type, element_index: calls["switches"].append(element_index),
    )
    return calls


def test_power_processing_drops_disconnected_elements(monkeypatch, patch_processing):
    monkeypatch.setattr(
        cp,
        "diagnostic",
        lambda net, report_style: (
            {"disconnected_elements": [{"buses": [1]}, {"buses": [2]}]}
            if not patch_processing["dropped_buses"]
            else {}
        ),
    )

    cp.power_processing(_frames_for_processing())

    assert patch_processing["dropped_buses"] == [[1], [2]]


def test_power_processing_replaces_zero_impedance_lines(monkeypatch, patch_processing):
    calls = {"count": 0}

    def diagnostic(net, report_style):
        calls["count"] += 1
        if calls["count"] == 1:
            return {"impedance_values_close_to_zero": [{"line": [0]}]}
        return {}

    monkeypatch.setattr(cp, "diagnostic", diagnostic)

    cp.power_processing(_frames_for_processing())

    assert patch_processing["switches"] == [0]
    assert patch_processing["dropped_lines"] == [[0]]


def test_power_processing_fixes_invalid_values(monkeypatch, patch_processing):
    calls = {"count": 0}

    def diagnostic(net, report_style):
        calls["count"] += 1
        if calls["count"] == 1:
            return {
                "invalid_values": {"gen": [("gen_0", "p_mw", "nan")], "line": [(0, "length_km", 0)]}
            }
        return {}

    monkeypatch.setattr(cp, "diagnostic", diagnostic)
    net = _frames_for_processing()
    net.gen.at["gen_0", "p_mw"] = float("nan")

    cp.power_processing(net)

    assert net.gen.at["gen_0", "p_mw"] == 0
    assert patch_processing["dropped_lines"] == [[0]]


def test_power_processing_removes_parallel_switches(monkeypatch, patch_processing):
    monkeypatch.setattr(cp, "diagnostic", lambda net, report_style: {"parallel_switches": [[0, 1]]})
    net = _frames_for_processing()

    cp.power_processing(net)

    assert net.switch.index.to_list() == [0]
