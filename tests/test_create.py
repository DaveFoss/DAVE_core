# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module
from pathlib import Path

import pytest
from pandas import DataFrame

from dave_core.dave_structure import create_empty_dataset

create = import_module("dave_core.create")


@pytest.mark.parametrize(
    ("power_levels", "gas_levels", "expected"),
    [
        (["LV", "MV"], ["HP"], (["mv", "lv"], ["hp"])),
        (["ALL"], ["ALL"], (["ehv", "hv", "mv", "lv"], ["hp", "mp", "lp"])),
        ([], [], ([], [])),
    ],
)
def test_format_input_levels(power_levels, gas_levels, expected):
    assert create.format_input_levels(power_levels, gas_levels) == expected


@pytest.mark.parametrize(
    ("power_levels", "gas_levels", "loads", "expected"),
    [
        (["lv"], [], True, (True, True, True)),
        ([], ["lp"], False, (True, True, True)),
        (["mv"], [], True, (True, False, True)),
        (["mv"], [], False, (True, False, False)),
        ([], ["mp"], True, (True, False, True)),
        (["hv"], [], True, (False, False, True)),
        (["ehv"], [], False, (False, False, False)),
        ([], ["hp"], True, (False, False, False)),
    ],
)
def test_geo_info_needs(power_levels, gas_levels, loads, expected):
    assert create.geo_info_needs(power_levels, gas_levels, loads) == expected


@pytest.fixture
def fake_save(monkeypatch):
    calls = []
    monkeypatch.setattr(
        create,
        "save_dataset_to_user_folder",
        lambda grid_data, output_format, output_folder, filename, save_data: calls.append(
            output_format
        ),
    )
    return calls


def _fake_target_area(monkeypatch, file_exists=False, file_name="None"):
    def _target_area(grid_data, **kwargs):
        grid_data.target_input = DataFrame({"typ": ["postalcode"]})
        return file_exists, file_name

    monkeypatch.setattr(create, "target_area", _target_area)


def test_create_grid_without_levels(monkeypatch, fake_save):
    monkeypatch.setattr(
        create,
        "create_tqdm",
        lambda **kwargs: type(
            "B",
            (),
            {
                "update": lambda self, value: None,
                "close": lambda self: None,
            },
        )(),
    )
    _fake_target_area(monkeypatch)
    monkeypatch.setattr(create, "clean_up_data", lambda grid_data: None)

    grid_data = create.create_grid(
        postalcode=["11111"],
        power_levels=[],
        gas_levels=[],
        ensure_local_osm_data=False,
        save_data=False,
    )

    assert grid_data.target_input.iloc[0].typ == "postalcode"
    assert fake_save


def test_create_grid_power_and_gas(monkeypatch, fake_save):
    calls = []
    for name in [
        "create_ehv_topology",
        "create_hv_topology",
        "create_mv_topology",
        "create_lv_topology",
        "create_hp_topology",
        "create_transformers",
        "create_renewable_powerplants",
        "create_conventional_powerplants",
        "create_loads",
        "create_power_plant_lines",
    ]:
        monkeypatch.setattr(create, name, lambda grid_data, _name=name: calls.append(_name))
    monkeypatch.setattr(
        create, "gas_components", lambda grid_data, *args: calls.append("gas_components")
    )
    monkeypatch.setattr(create, "clean_up_data", lambda grid_data: calls.append("clean_up"))

    def conventional(grid_data):
        grid_data.components_power.conventional_powerplants = DataFrame({"name": ["pp"]})

    monkeypatch.setattr(create, "create_conventional_powerplants", conventional)
    _fake_target_area(monkeypatch)

    create.create_grid(
        postalcode=["11111"],
        power_levels=["ALL"],
        gas_levels=["ALL"],
        ensure_local_osm_data=False,
        save_data=False,
    )

    for name in [
        "create_ehv_topology",
        "create_hv_topology",
        "create_mv_topology",
        "create_lv_topology",
        "create_hp_topology",
        "gas_components",
        "create_loads",
        "create_power_plant_lines",
        "clean_up",
    ]:
        assert name in calls
    # transformers are created once for lv and once for the other power levels
    assert calls.count("create_transformers") == 2


def test_create_grid_skips_existing_topology(monkeypatch, fake_save):
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"typ": ["postalcode"], "data": [["11111"]]})
    dataset.ehv_data.ehv_lines = DataFrame({"x": [1]})
    dataset.hv_data.hv_lines = DataFrame({"x": [1]})
    dataset.mv_data.mv_lines = DataFrame({"x": [1]})
    dataset.lv_data.lv_lines = DataFrame({"x": [1]})
    called = []
    for name in [
        "create_ehv_topology",
        "create_hv_topology",
        "create_mv_topology",
        "create_lv_topology",
    ]:
        monkeypatch.setattr(create, name, lambda grid_data, _name=name: called.append(_name))
    monkeypatch.setattr(create, "target_area", lambda grid_data, **kwargs: (True, "file"))
    monkeypatch.setattr(create, "from_archiv", lambda name: dataset)
    monkeypatch.setattr(create, "create_transformers", lambda grid_data: None)
    monkeypatch.setattr(create, "create_loads", lambda grid_data: None)
    monkeypatch.setattr(create, "gas_components", lambda grid_data, *args: None)
    monkeypatch.setattr(create, "clean_up_data", lambda grid_data: None)
    monkeypatch.setattr(create, "create_renewable_powerplants", lambda grid_data: None)
    monkeypatch.setattr(create, "create_conventional_powerplants", lambda grid_data: None)

    result = create.create_grid(
        postalcode=["11111"],
        power_levels=["ALL"],
        ensure_local_osm_data=False,
        save_data=False,
    )

    assert result is dataset
    assert called == []


def test_create_grid_uses_existing_dave_data(monkeypatch, fake_save):
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"typ": ["postalcode"], "data": [["11111"]]})
    pbar_calls = []

    class _Bar:
        def update(self, value):
            pbar_calls.append(value)

        def close(self):
            pbar_calls.append("closed")

    monkeypatch.setattr(create, "create_tqdm", lambda **kwargs: _Bar())
    monkeypatch.setattr(create, "from_json", lambda path: dataset)
    monkeypatch.setattr(create, "change_crs", lambda grid_data, crs: grid_data)
    _fake_target_area(monkeypatch)
    monkeypatch.setattr(create, "clean_up_data", lambda grid_data: None)

    result = create.create_grid(
        postalcode=["11111"],
        dave_data="dataset.json",
        power_levels=[],
        ensure_local_osm_data=False,
        save_data=False,
    )

    assert result is dataset
    assert pbar_calls == [100, "closed"]


def test_create_grid_dave_data_mismatch_raises(monkeypatch):
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame({"typ": ["postalcode"], "data": [["22222"]]})
    monkeypatch.setattr(
        create,
        "create_tqdm",
        lambda **kwargs: type(
            "B",
            (),
            {
                "update": lambda self, value: None,
                "close": lambda self: None,
            },
        )(),
    )
    monkeypatch.setattr(create, "from_json", lambda path: dataset)
    monkeypatch.setattr(create, "change_crs", lambda grid_data, crs: grid_data)

    with pytest.raises(AssertionError):
        create.create_grid(
            postalcode=["11111"],
            dave_data="dataset.json",
            ensure_local_osm_data=False,
            save_data=False,
        )


def test_create_grid_combine_areas(monkeypatch, fake_save):
    _fake_target_area(monkeypatch)
    monkeypatch.setattr(create, "create_interim_area", lambda area: "combined")
    monkeypatch.setattr(create, "clean_up_data", lambda grid_data: None)
    monkeypatch.setattr(create, "create_ehv_topology", lambda grid_data: None)
    monkeypatch.setattr(create, "create_transformers", lambda grid_data: None)
    monkeypatch.setattr(create, "create_renewable_powerplants", lambda grid_data: None)
    monkeypatch.setattr(create, "create_conventional_powerplants", lambda grid_data: None)
    monkeypatch.setattr(create, "create_loads", lambda grid_data: None)

    create.create_grid(
        postalcode=["11111"],
        power_levels=["ehv"],
        combine_areas=["EHV"],
        ensure_local_osm_data=False,
        save_data=False,
    )


def test_create_grid_convert_power_and_gas(monkeypatch, fake_save):
    _fake_target_area(monkeypatch)
    monkeypatch.setattr(create, "clean_up_data", lambda grid_data: None)
    monkeypatch.setattr(create, "create_pandapower", lambda grid_data, **kwargs: "net_power")
    monkeypatch.setattr(create, "create_pandapipes", lambda grid_data, **kwargs: "net_gas")
    monkeypatch.setattr(create, "create_gaslib", lambda grid_data, **kwargs: None)
    monkeypatch.setattr(create, "create_mynts", lambda grid_data, **kwargs: None)

    result = create.create_grid(
        postalcode=["11111"],
        power_levels=[],
        gas_levels=[],
        convert_power=["pandapower"],
        convert_gas=["pandapipes", "gaslib", "mynts"],
        ensure_local_osm_data=False,
        save_data=False,
    )

    assert result[1] == "net_power"
    assert result[2] == "net_gas"


def test_create_grid_downloads_osm_data(monkeypatch, fake_save):
    _fake_target_area(monkeypatch)
    monkeypatch.setattr(create, "clean_up_data", lambda grid_data: None)
    called = []
    monkeypatch.setattr(create, "download_basic_data", lambda: called.append(True))

    create.create_grid(
        postalcode=["11111"],
        power_levels=[],
        gas_levels=[],
        geodata=["roads"],
        ensure_local_osm_data=True,
        save_data=False,
    )

    assert called == [True]


def test_create_grid_download_failure_is_logged(monkeypatch, fake_save):
    _fake_target_area(monkeypatch)
    monkeypatch.setattr(create, "clean_up_data", lambda grid_data: None)
    written = []

    def failing():
        raise RuntimeError("offline")

    monkeypatch.setattr(create, "download_basic_data", failing)
    monkeypatch.setattr(create.tqdm, "write", lambda message: written.append(message))

    create.create_grid(
        postalcode=["11111"],
        power_levels=[],
        gas_levels=[],
        geodata=["roads"],
        ensure_local_osm_data=True,
        save_data=False,
    )

    assert "offline" in written[0]


def test_format_input_levels_rejects_unknown():
    with pytest.raises(ValueError, match="not in list"):
        create.format_input_levels(["unknown"], [])


def test_save_dataset_to_archiv(monkeypatch, tmp_path):
    called = []
    monkeypatch.setattr(create, "dave_settings", {"dave_dir": tmp_path})
    monkeypatch.setattr(create, "to_archiv", lambda grid_data: called.append(grid_data))

    dataset = create_empty_dataset()
    create.save_dataset_to_archiv(dataset)

    assert called == [dataset]
    assert (Path(tmp_path) / "datapool" / "dave_archiv").exists()


@pytest.fixture
def fake_output(monkeypatch):
    calls = {}

    def fake_change_crs(grid_data, target_crs=None):
        calls["crs"] = target_crs
        return grid_data

    monkeypatch.setattr(create, "change_crs", fake_change_crs)
    monkeypatch.setattr(create, "change_nan", lambda grid_data: grid_data)
    monkeypatch.setattr(create, "osname", "posix")
    for name in ["to_json", "to_hdf", "to_gpkg"]:
        monkeypatch.setattr(
            create,
            name,
            lambda grid_data, file_path=None, _name=name: calls.__setitem__(_name, file_path),
        )
    return calls


@pytest.mark.parametrize(
    ("output_format", "expected_key", "extension"),
    [("json", "to_json", "json"), ("hdf", "to_hdf", "h5"), ("gpkg", "to_gpkg", "gpkg")],
)
def test_save_dataset_to_user_folder_formats(
    fake_output, output_format, expected_key, extension, tmp_path
):
    dataset = create_empty_dataset()
    dataset["coordinate_system"] = create.dave_settings["crs_main"]
    output = str(tmp_path / "out")

    create.save_dataset_to_user_folder(dataset, output_format, output, "dataset", save_data=True)

    assert fake_output[expected_key] == f"{output}/dataset.{extension}"


def test_save_dataset_to_user_folder_changes_crs(fake_output, tmp_path):
    dataset = create_empty_dataset()
    dataset["coordinate_system"] = "EPSG:4326"

    create.save_dataset_to_user_folder(dataset, "json", str(tmp_path), "dataset", save_data=True)

    assert fake_output["crs"] == "EPSG:4326"


def test_save_dataset_to_user_folder_skips_when_disabled(fake_output, tmp_path):
    dataset = create_empty_dataset()

    create.save_dataset_to_user_folder(dataset, "json", str(tmp_path), "dataset", save_data=False)

    assert fake_output == {}


def test_save_dataset_to_user_folder_windows_path(fake_output, monkeypatch, tmp_path):
    monkeypatch.setattr(create, "osname", "nt")
    dataset = create_empty_dataset()
    dataset["coordinate_system"] = create.dave_settings["crs_main"]
    output = str(tmp_path / "out")

    create.save_dataset_to_user_folder(dataset, "json", output, "dataset", save_data=True)

    assert fake_output["to_json"] == f"{output}\\dataset.json"
