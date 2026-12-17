# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

import pytest
from geopandas import GeoDataFrame
from lxml import etree
from pandas import DataFrame
from shapely.geometry import LineString
from shapely.geometry import Point

rs = import_module("dave_core.converter.read_simone")


def _add_node(parent, node_id, name, x, y, supply=None):
    attrib = {
        "id": node_id,
        "name": name,
        "alias": "",
        "x": str(x),
        "y": str(y),
        "height": "100.0",
    }
    if supply is not None:
        attrib["supply"] = str(supply)
    return etree.SubElement(parent, "NODE", attrib)


def _add_element(parent, element_type, element_id, name, from_id, to_id, **extra):
    attrib = {
        "type": element_type,
        "id": element_id,
        "name": name,
        "alias": "",
        "pwm": "0",
        "dm": "0",
        "pwp": "0",
        "roughness": "0.1",
        "roughness_unit": "mm",
        "diameter": "300",
        "diameter_unit": "mm",
        "length": "1.0",
        "length_unit": "km",
    }
    attrib.update({key: str(value) for key, value in extra.items()})
    element = etree.SubElement(parent, "ELEMENT", attrib)
    etree.SubElement(element, "FROM", id=from_id)
    etree.SubElement(element, "TO", id=to_id)
    return element


def _write_topology(tmp_path):
    root = etree.Element("SIMONE")
    nodes = etree.SubElement(root, "NODES")
    _add_node(nodes, "1", "node_a", 9.0, 51.0, supply=1)
    _add_node(nodes, "2", "node_b", 9.1, 51.1)
    _add_node(nodes, "3", "node_c", 9.2, 51.2)
    elements = etree.SubElement(root, "ELEMENTS")
    _add_element(elements, "pipe", "p1", "pipe_1", "1", "2")
    _add_element(
        elements,
        "compressor station",
        "c1",
        "comp_1",
        "1",
        "3",
        Rin="0",
        PIMin="1",
        Rout="0",
        POMax="50",
    )
    _add_element(elements, "valve", "v1", "valve_1", "2", "3")
    _add_element(
        elements,
        "control valve",
        "v2",
        "valve_2",
        "1",
        "2",
        POMax="50",
        Rin="0",
        PIMin="1",
        Rout="0",
    )
    path = tmp_path / "topology.xml"
    etree.ElementTree(root).write(str(path), encoding="UTF-8", xml_declaration=True)
    return path


def test_read_simone_file_parses_nodes_and_elements(tmp_path):
    data = rs.read_simone_file(str(_write_topology(tmp_path)))

    assert set(data) == {"node", "pipe", "compressor station", "valve"}
    assert len(data["node"]) == 3
    assert data["node"].loc["1", "source_name"] == "node_a"
    assert data["node"].loc["1", "supply"] == 1
    assert data["node"].geometry.iloc[0] == Point(9.0, 51.0)
    assert len(data["pipe"]) == 1
    assert data["pipe"].iloc[0]["from_junction"] == "1"
    assert data["pipe"].iloc[0]["diameter_mm"] == pytest.approx(300.0)
    assert data["pipe"].iloc[0]["roughness_mm"] == pytest.approx(0.1)
    assert len(data["compressor station"]) == 1
    assert len(data["valve"]) == 2
    assert data["valve"].loc["v2", "POMax"] == "50"


def test_read_simone_file_non_mm_units_are_kept_as_strings(tmp_path):
    root = etree.Element("SIMONE")
    nodes = etree.SubElement(root, "NODES")
    _add_node(nodes, "1", "node_a", 9.0, 51.0)
    _add_node(nodes, "2", "node_b", 9.1, 51.1)
    elements = etree.SubElement(root, "ELEMENTS")
    _add_element(
        elements,
        "pipe",
        "p1",
        "pipe_1",
        "1",
        "2",
        roughness="0.0001",
        roughness_unit="m",
        diameter="0.3",
        diameter_unit="m",
        length="1000",
        length_unit="m",
    )
    path = tmp_path / "topology.xml"
    etree.ElementTree(root).write(str(path), encoding="UTF-8", xml_declaration=True)

    data = rs.read_simone_file(str(path))

    assert data["pipe"].iloc[0]["roughness_mm"] == "0.0001_m"
    assert data["pipe"].iloc[0]["diameter_mm"] == "0.3_m"
    assert data["pipe"].iloc[0]["length_km"] == "1000_m"


def test_read_simone_file_projects_non_wgs84(tmp_path):
    path = _write_topology(tmp_path)

    data = rs.read_simone_file(str(path), crs="epsg:32632")

    assert data["node"].crs.to_epsg() == 4326


def test_read_json_simone(tmp_path):
    nodes = tmp_path / "scenario_nodes.json"
    elements = tmp_path / "scenario_elements.json"
    nodes.write_text('{"name": "node_a", "values": [1.0]}\n', encoding="UTF-8")
    elements.write_text('{"name": "pipe_1", "values": [1.0]}\n', encoding="UTF-8")

    node_df, element_df = rs.read_json_simone(str(tmp_path / "scenario"))

    assert node_df.name.tolist() == ["node_a"]
    assert element_df.name.tolist() == ["pipe_1"]


def _simone_data():
    node = GeoDataFrame(
        {
            "source_name": ["node_a", "node_b"],
            "source_id": ["1", "2"],
            "supply": [1, 0],
        },
        geometry=[Point(9.0, 51.0), Point(9.1, 51.1)],
        crs="EPSG:4326",
    )
    pipe = GeoDataFrame(
        {
            "from_junction": ["1"],
            "to_junction": ["2"],
            "source_name": ["pipe_1"],
        },
        geometry=[LineString([(9.0, 51.0), (9.1, 51.1)])],
        crs="EPSG:4326",
    )
    compressor = DataFrame({"source_name": ["comp_1"]})
    valve = DataFrame({"source_name": ["valve_1"]})
    return {
        "node": node,
        "pipe": pipe,
        "compressor station": compressor,
        "valve": valve,
    }


def test_simone_to_dave_basic():
    grid_data = rs.simone_to_dave(_simone_data())

    assert grid_data.hp_data.hp_junctions.dave_name.tolist() == [
        "junction_1_0",
        "junction_1_1",
    ]
    assert grid_data.hp_data.hp_pipes.dave_name.tolist() == ["pipe_1_0"]
    assert grid_data.hp_data.hp_pipes.max_pressure_bar.tolist() == [80]
    assert grid_data.components_gas.compressors.source_name.tolist() == ["comp_1"]
    assert grid_data.components_gas.valves.source_name.tolist() == ["valve_1"]


def test_simone_to_dave_with_scenario_and_result_data(monkeypatch):
    from dave_core.settings import dave_settings  # noqa: PLC0415

    monkeypatch.setitem(dave_settings, "factor_mw_to_kb_per_s", 0.02)
    data = _simone_data()
    data["node_parameter"] = DataFrame(
        {
            "name": ["node_a", "node_b", "node_b"],
            "supply": [1, 0, 1],
            "parameters": [["Q"], ["Q"], ["PSET"]],
            "values": [[10.0], [5.0], [0.0, 50.0]],
            "units": [["MW"], ["MW"], ["MW", "bar"]],
        }
    )
    data["element_parameter"] = DataFrame(
        {
            "name": ["valve_1"],
            "values": [["BP"]],
        }
    )
    data["node_results"] = DataFrame(
        {
            "name": ["node_a", "node_b"],
            "values": [[1.0, 49.0], [2.0, 48.0]],
        }
    )
    data["element_results"] = DataFrame(
        {
            "type": ["pipe"],
            "name": ["pipe_1"],
            "values": [[1.0, 2.0, 3.0]],
        }
    )

    grid_data = rs.simone_to_dave(data)

    assert len(grid_data.components_gas.sources) == 1
    assert len(grid_data.components_gas.sinks) == 1
    assert grid_data.components_gas.valves.opened.tolist() == [True]
    assert "Pset_bar" in grid_data.hp_data.hp_junctions.columns
    assert grid_data.hp_data.hp_junctions["res_simone_p_barg"].tolist() == [49.0, 48.0]
    assert grid_data.hp_data.hp_junctions["res_simone_q_eff_mw"].tolist() == [1.0, 2.0]
    assert grid_data.hp_data.hp_pipes["res_simone_p_barg"].tolist() == [3.0]
    assert grid_data.hp_data.hp_pipes["res_simone_v_m/s"].tolist() == [2.0]
