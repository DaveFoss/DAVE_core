# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

import json
from io import StringIO

import fiona
import pytest
from geopandas import GeoDataFrame
from pandapipes.create import create_empty_network as create_empty_network_ppi
from pandapipes.create import create_junction
from pandapipes.create import create_pipe_from_parameters
from pandapower.create import create_bus
from pandapower.create import create_empty_network
from pandapower.create import create_line_from_parameters
from pandas import DataFrame
from shapely.geometry import LineString
from shapely.geometry import Point

from dave_core.dave_structure import create_empty_dataset
from dave_core.dave_structure import davestructure
from dave_core.io.convert_format import change_empty_gpd
from dave_core.io.file_io import check_json_readability
from dave_core.io.file_io import df_lists_to_str
from dave_core.io.file_io import find_empty_strings
from dave_core.io.file_io import from_hdf
from dave_core.io.file_io import from_json
from dave_core.io.file_io import json_to_pp
from dave_core.io.file_io import json_to_ppi
from dave_core.io.file_io import pp_to_json
from dave_core.io.file_io import ppi_to_json
from dave_core.io.file_io import to_gpkg
from dave_core.io.file_io import to_hdf
from dave_core.io.file_io import to_json
from dave_core.io.io_utils import DAVEJSONEncoder


@pytest.fixture
def small_dataset():
    dataset = create_empty_dataset()
    dataset.area = GeoDataFrame({"name": ["area"]}, geometry=[Point(0, 0)], crs="EPSG:3035")
    dataset.road_data.roads = GeoDataFrame(
        {"name": ["road"], "tags": [["a", "b"]]},
        geometry=[LineString([(0, 0), (1, 1)])],
        crs="EPSG:3035",
    )
    dataset.components_power.transformers.mv_lv = GeoDataFrame(
        {"bus_hv": ["mv_0"], "bus_lv": ["lv_0"]},
        geometry=[Point(1, 1)],
        crs="EPSG:3035",
    )
    return dataset


@pytest.fixture
def pandapower_net():
    net = create_empty_network()
    for name in (
        "substations",
        "buildings",
        "roads",
        "road_junctions",
        "railways",
        "waterways",
        "landuse",
    ):
        net[name] = DataFrame()
    bus_0 = create_bus(net, vn_kv=20.0, name="bus_0")
    bus_1 = create_bus(net, vn_kv=20.0, name="bus_1")
    create_line_from_parameters(
        net,
        bus_0,
        bus_1,
        length_km=1.0,
        r_ohm_per_km=0.1,
        x_ohm_per_km=0.1,
        c_nf_per_km=0.0,
        max_i_ka=0.4,
    )
    net.bus["geometry"] = [Point(0, 0), Point(1, 1)]
    net.line["geometry"] = [LineString([(0, 0), (1, 1)])]
    return net


@pytest.fixture
def pandapipes_net():
    net = create_empty_network_ppi(add_stdtypes=False)
    junction_0 = create_junction(net, pn_bar=1.0, tfluid_k=293.15, name="j0")
    junction_1 = create_junction(net, pn_bar=1.0, tfluid_k=293.15, name="j1")
    create_pipe_from_parameters(
        net,
        junction_0,
        junction_1,
        length_km=1.0,
        diameter_m=0.1,
    )
    net.junction["geometry"] = [Point(0, 0), Point(1, 1)]
    net.pipe["geometry"] = [LineString([(0, 0), (1, 1)])]
    return net


# --- JSON ---------------------------------------------------------------------------


def test_to_json_and_from_json_roundtrip(tmp_path):
    dataset = create_empty_dataset()
    file_path = tmp_path / "dataset.json"

    to_json(dataset, file_path=file_path)

    restored = from_json(file_path)
    assert isinstance(restored, davestructure)
    assert restored.coordinate_system == dataset.coordinate_system
    assert restored.dave_version == dataset.dave_version


def test_to_json_returns_string_and_writes_file_like():
    dataset = create_empty_dataset()
    json_string = to_json(dataset)
    assert isinstance(json_string, str)
    assert "_module" in json_string

    buffer = StringIO()
    to_json(dataset, file_path=buffer)
    assert buffer.getvalue() == json_string


def test_to_json_with_encryption_key(tmp_path):
    pytest.importorskip("cryptography")
    from dave_core.io.io_utils import decrypt_string  # noqa: PLC0415
    from dave_core.io.io_utils import from_json_string  # noqa: PLC0415

    file_path = tmp_path / "encrypted.json"
    to_json(create_empty_dataset(), file_path=file_path, encryption_key="secret")

    encrypted = file_path.read_text()
    assert "_module" not in encrypted
    decrypted = decrypt_string(encrypted, "secret")
    restored = from_json_string(decrypted)
    assert restored is not None


def test_from_json_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        from_json(tmp_path / "does_not_exist.json")


def test_from_json_without_structure(tmp_path):
    dataset = change_empty_gpd(create_empty_dataset())
    data = json.loads(json.dumps(dataset, cls=DAVEJSONEncoder))
    raw = data["_object"]
    file_path = tmp_path / "raw.json"
    file_path.write_text(json.dumps(raw))

    restored = from_json(file_path)
    assert isinstance(restored, davestructure)
    assert restored.dave_version == dataset.dave_version


def test_from_json_unknown_module_raises(tmp_path):
    file_path = tmp_path / "unknown.json"
    file_path.write_text(json.dumps({"_module": "unknown.module", "_class": "x", "_object": {}}))
    with pytest.raises(UserWarning):
        from_json(file_path)


def test_find_empty_strings(capsys):
    find_empty_strings({"a": "", "nested": {"b": ""}, "items": [{"c": ""}]})
    output = capsys.readouterr().out
    assert "root.a" in output
    assert "root.nested.b" in output
    assert "root.items[0].c" in output


def test_check_json_readability(tmp_path, capsys):
    file_path = tmp_path / "check.json"
    file_path.write_text(json.dumps({"empty": ""}))
    check_json_readability(file_path)
    assert "empty" in capsys.readouterr().out


# --- HDF5 ---------------------------------------------------------------------------


def test_to_hdf_writes_file(tmp_path):
    file_path = tmp_path / "dataset.h5"
    to_hdf(create_empty_dataset(), file_path)
    assert file_path.exists()
    assert file_path.stat().st_size > 0


@pytest.mark.xfail(
    strict=True,
    raises=AttributeError,
    reason="from_hdf still uses the removed pandas DataFrame.append API",
)
def test_from_hdf_roundtrip(tmp_path):
    file_path = tmp_path / "dataset.h5"
    dataset = change_empty_gpd(create_empty_dataset())
    to_hdf(dataset, file_path)
    restored = from_hdf(file_path)
    assert restored is not None


def test_from_hdf_missing_file_returns_none(tmp_path, capsys):
    assert from_hdf(tmp_path / "missing.h5") is None
    assert "no suitable file" in capsys.readouterr().out


# --- GeoPackage ---------------------------------------------------------------------


def test_df_lists_to_str():
    data = DataFrame({"values": [[1, 2], "plain"], "other": [1, 2]})
    result = df_lists_to_str(data)
    assert result["values"].iloc[0] == "[1, 2]"
    assert result["values"].iloc[1] == "plain"


def test_to_gpkg_writes_all_layers(tmp_path, small_dataset):
    file_path = tmp_path / "dataset.gpkg"
    small_dataset.road_data.roads["geom"] = [None]

    to_gpkg(small_dataset, file_path)

    layers = set(fiona.listlayers(file_path))
    assert {"area", "road_data/roads", "components_power/transformers/mv_lv"} <= layers


def test_to_gpkg_skips_empty_tables(tmp_path):
    file_path = tmp_path / "empty.gpkg"
    to_gpkg(create_empty_dataset(), file_path)
    assert not file_path.exists()


# --- pandapower / pandapipes --------------------------------------------------------


def test_pp_to_json_and_json_to_pp_roundtrip(tmp_path, pandapower_net):
    file_path = tmp_path / "net.json"
    pp_to_json(pandapower_net, file_path)

    restored = json_to_pp(file_path)
    assert restored.bus.geometry.iloc[0].equals(Point(0, 0))
    assert restored.line.geometry.iloc[0].equals(LineString([(0, 0), (1, 1)]))


def test_ppi_to_json_and_json_to_ppi_roundtrip(tmp_path, pandapipes_net):
    file_path = tmp_path / "net_ppi.json"
    ppi_to_json(pandapipes_net, file_path)

    restored = json_to_ppi(file_path)
    assert restored.junction.geometry.iloc[0].equals(Point(0, 0))
    assert restored.pipe.geometry.iloc[0].equals(LineString([(0, 0), (1, 1)]))
