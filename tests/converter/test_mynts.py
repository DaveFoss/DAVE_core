# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from geopandas import GeoDataFrame
from shapely.geometry import LineString
from shapely.geometry import Point

from dave_core.converter.create_mynts import MyntsWriter
from dave_core.converter.create_mynts import convertPropValue2Mynts
from dave_core.converter.create_mynts import create_mynts
from dave_core.converter.create_mynts import daveProp
from dave_core.converter.create_mynts import myntsProp
from dave_core.converter.elements import Element
from dave_core.dave_structure import create_empty_dataset


def test_convert_prop_value_units():
    assert convertPropValue2Mynts("diameter_mm", 1000) == "1.0"
    assert convertPropValue2Mynts("length_km", 1.5) == "1500.0"
    assert convertPropValue2Mynts("roughness", "0.1") == "0.1"
    assert convertPropValue2Mynts("roughness", "") == "-1"


def test_mynts_prop_and_dave_prop_mapping():
    assert myntsProp("dave_name") == "name"
    assert myntsProp("diameter_mm") == "D"
    assert myntsProp("unknown") == "unknown"
    assert daveProp("name") == "dave_name"
    assert daveProp("D") == "diameter_mm"
    assert daveProp("unknown") == "unknown"


def test_writer_headers_and_footer(tmp_path):
    file_path = tmp_path / "output.jsn"
    with file_path.open("w") as file:
        writer = MyntsWriter(file)
        writer.writeGeomHeader()
        writer.writeScenHeader()
        writer.writeFooter()

    content = file_path.read_text()
    assert "#MYNTS_GEOM" in content
    assert "#MYNTS_SCEN" in content
    assert content.endswith("}\n")


def test_write_geom_element_for_node(tmp_path):
    element = Element("n", "node_0")
    element.addAttribute("lat", 51.0)
    element.addAttribute("long", 9.0)
    element.addAttribute("height_m", 1.0)

    file_path = tmp_path / "geom.jsn"
    with file_path.open("w") as file:
        MyntsWriter(file).writeGeomElement(element)

    content = file_path.read_text()
    assert '"node_0"' in content
    assert '"obj_type":"n"' in content
    assert '"X":"9.0"' in content
    assert '"Y":"51.0"' in content


def test_write_geom_element_for_sink_creates_extra_element(tmp_path):
    element = Element("n", "sink_0")
    element.addAttribute("junction", "node_0")
    element.addAttribute("lat", 51.0)
    element.addAttribute("long", 9.0)

    file_path = tmp_path / "geom.jsn"
    with file_path.open("w") as file:
        MyntsWriter(file).writeGeomElement(element)

    content = file_path.read_text()
    assert '"s_sink_0"' in content
    assert '"50.99"' in content


def test_write_scen_element(tmp_path):
    element = Element("n", "node_0")
    element.addAttribute("junction", "node_1")
    element.addAttribute("custom", "value")

    file_path = tmp_path / "scen.jsn"
    with file_path.open("w") as file:
        MyntsWriter(file).writeScenElement(element)

    content = file_path.read_text()
    assert '"node":"node_1"' in content
    assert '"custom":"value"' in content


def _mynts_dataset():
    dataset = create_empty_dataset()
    dataset.hp_data.hp_junctions = GeoDataFrame(
        {"dave_name": ["node_0", "node_1"], "height_m": [1.0, 1.0]},
        geometry=[Point(9.0, 51.0), Point(9.1, 51.1)],
        crs="EPSG:4326",
    )
    dataset.hp_data.hp_pipes = GeoDataFrame(
        {
            "dave_name": ["pipe_0"],
            "from_junction": ["node_0"],
            "to_junction": ["node_1"],
            "length_km": [1.0],
            "diameter_mm": [100.0],
            "roughness": [0.1],
        },
        geometry=[LineString([(9.0, 51.0), (9.1, 51.1)])],
        crs="EPSG:4326",
    )
    dataset.components_gas.valves = GeoDataFrame(
        {
            "dave_name": ["valve_0"],
            "from_junction": ["node_0"],
            "to_junction": ["node_1"],
            "diameter_mm": [100.0],
        },
        geometry=[Point(9.05, 51.05)],
        crs="EPSG:4326",
    )
    dataset.components_gas.sinks = GeoDataFrame(
        {
            "dave_name": ["sink_0"],
            "junction": ["node_1"],
            "lat": [51.1],
            "long": [9.1],
        },
        geometry=[Point(9.1, 51.1)],
        crs="EPSG:4326",
    )
    dataset.components_gas.sources = GeoDataFrame(
        {
            "dave_name": ["source_0"],
            "junction": ["node_0"],
            "lat": [51.0],
            "long": [9.0],
        },
        geometry=[Point(9.0, 51.0)],
        crs="EPSG:4326",
    )
    return dataset


def test_create_mynts_writes_geom_and_scen_files(tmp_path):
    create_mynts(_mynts_dataset(), str(tmp_path))

    geom_file = tmp_path / "dave_mynts.geom.jsn"
    scen_file = tmp_path / "dave_mynts.scen.jsn"
    assert geom_file.exists()
    assert scen_file.exists()

    geom_content = geom_file.read_text()
    assert "#MYNTS_GEOM" in geom_content
    assert '"node_0"' in geom_content
    assert '"pipe_0"' in geom_content
    assert '"s_sink_0"' in geom_content

    scen_content = scen_file.read_text()
    assert "#MYNTS_SCEN" in scen_content
