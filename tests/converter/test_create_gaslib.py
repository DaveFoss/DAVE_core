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

from dave_core.dave_structure import create_empty_dataset

cg = import_module("dave_core.converter.create_gaslib")
rg = import_module("dave_core.converter.read_gaslib")


def _fake_cs():
    root = etree.Element("compressorStations")
    etree.SubElement(root, "compressorStation", id="compressorStation_5")
    return {"compressor_station": []}, root


@pytest.fixture(autouse=True)
def _patch_gaslib_cs(monkeypatch):
    monkeypatch.setattr(cg, "read_gaslib_cs", _fake_cs)


def _node(name, external=False, is_import=False, is_export=False, **extra):
    data = {
        "dave_name": name,
        "external": external,
        "is_import": is_import,
        "is_export": is_export,
        "long": 9.0,
        "lat": 51.0,
        "height_m": 100.0,
    }
    data.update(extra)
    return data


def _pipe(from_junction, to_junction, **extra):
    data = {
        "dave_name": f"pipe_{from_junction}_{to_junction}",
        "from_junction": from_junction,
        "to_junction": to_junction,
        "max_pressure_bar": 50.0,
        "length_km": 1.0,
        "diameter_mm": 300.0,
        "max_cap_M_m3_per_d": 1000.0,
        "roughness": 0.1,
    }
    data.update(extra)
    return data


def _dataset(nodes, pipes, target=None, compressors=None, sources=None, sinks=None):
    dataset = create_empty_dataset()
    dataset.dave_version = "1.0"
    dataset.target_input = DataFrame(
        target
        or {
            "typ": ["own area"],
            "data": ["x"],
            "gas_levels": [["hp"]],
        }
    )
    dataset.hp_data.hp_junctions = GeoDataFrame(
        nodes,
        geometry=[Point(9.0, 51.0) for _ in nodes],
        crs="EPSG:4326",
    )
    dataset.hp_data.hp_pipes = GeoDataFrame(
        pipes,
        geometry=[LineString([(9.0, 51.0), (9.1, 51.1)]) for _ in pipes],
        crs="EPSG:4326",
    )
    dataset.components_gas.compressors = DataFrame(compressors or [])
    dataset.components_gas.sources = DataFrame(sources or [])
    dataset.components_gas.sinks = DataFrame(sinks or [])
    return dataset


def _parse(path):
    return etree.parse(str(path)).getroot()


@pytest.mark.xfail(
    reason="CompressorStations.xsd imports Framework.xsd and Gas.xsd which are not shipped",
    strict=False,
)
def test_read_gaslib_cs_returns_dict_and_xml_root():
    gaslib_dict, xml_root = rg.read_gaslib_cs()

    assert "compressor_station" in gaslib_dict
    assert xml_root.tag.endswith("compressorStations")


def test_create_gaslib_writes_net_and_cs_files(tmp_path):
    dataset = _dataset(
        [_node("j0"), _node("j1")],
        [_pipe("j0", "j1")],
    )

    cg.create_gaslib(dataset, str(tmp_path), save_data=True)

    net_file = tmp_path / "dave_gaslib.net"
    cs_file = tmp_path / "dave_gaslib.cs"
    assert net_file.exists()
    assert cs_file.exists()

    root = _parse(net_file)
    assert root.find(".//{http://gaslib.zib.de/Framework}nodes") is not None
    ids = [n.get("id") for n in root.iter() if n.get("id") is not None]
    assert "innode_j0" in ids
    assert "innode_j1" in ids
    assert any(i.startswith("pipe_") for i in ids)


def test_create_gaslib_without_saving_does_not_write_files(tmp_path):
    dataset = _dataset([_node("j0"), _node("j1")], [_pipe("j0", "j1")])

    cg.create_gaslib(dataset, str(tmp_path), save_data=False)

    assert not (tmp_path / "dave_gaslib.net").exists()


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (
            {"typ": ["postalcode"], "data": ["34117"], "gas_levels": [["hp"]]},
            "postalcode: 34117",
        ),
        (
            {"typ": ["town name"], "data": ["Kassel"], "gas_levels": [["hp"]]},
            "town name: Kassel",
        ),
        (
            {
                "typ": ["federal state"],
                "data": ["x"],
                "federal_states": ["Hessen"],
                "gas_levels": [["hp"]],
            },
            "federal state: Hessen",
        ),
        (
            {
                "typ": ["nuts region"],
                "data": ["x"],
                "nuts_regions": ["DE73"],
                "gas_levels": [["hp"]],
            },
            "nuts region: DE73",
        ),
        (
            {"typ": ["own area"], "data": ["x"], "gas_levels": [["hp"]]},
            "own area: A user given shapefile defines the grid area",
        ),
    ],
)
def test_create_gaslib_area_information(tmp_path, target, expected):
    dataset = _dataset(
        [_node("j0"), _node("j1")],
        [_pipe("j0", "j1")],
        target=target,
    )

    cg.create_gaslib(dataset, str(tmp_path), save_data=True)

    root = _parse(tmp_path / "dave_gaslib.net")
    information = root.find("{http://gaslib.zib.de/Framework}information")
    assert information.get("area") == expected
    assert information.get("dave_version") == "1.0"


def test_create_gaslib_with_source_and_sink_nodes(tmp_path):
    dataset = _dataset(
        [
            _node("in", is_import=True),
            _node("out", is_export=True),
            _node("both", is_import=True, is_export=True),
        ],
        [_pipe("in", "out"), _pipe("out", "both")],
        sources=[
            {
                "dave_name": "src",
                "junction": "in",
                "max_supply_M_m3_per_d": 24.0,
            }
        ],
        sinks=[
            {
                "dave_name": "snk",
                "junction": "out",
                "max_demand_M_m3_per_d": 24.0,
            }
        ],
    )

    cg.create_gaslib(dataset, str(tmp_path), save_data=True)

    root = _parse(tmp_path / "dave_gaslib.net")
    tags = [element.tag.split("}")[-1] for element in root.iter()]
    assert "source" in tags
    assert "sink" in tags
    assert "shortPipe" in tags


def test_create_gaslib_with_compressor_station(tmp_path, capsys):
    dataset = _dataset(
        [_node("j0"), _node("j1")],
        [_pipe("j0", "j1")],
        compressors=[
            {
                "dave_name": "comp_0",
                "junction": "j1",
                "max_cap_M_m3_per_d": 1000.0,
                "max_pressure_bar": 50.0,
            }
        ],
    )

    cg.create_gaslib(dataset, str(tmp_path), save_data=True)

    root = _parse(tmp_path / "dave_gaslib.net")
    compressors = [
        element for element in root.iter() if element.tag.split("}")[-1] == "compressorStation"
    ]
    assert len(compressors) == 1
    assert compressors[0].get("id") == "comp_0"
    capsys.readouterr()
