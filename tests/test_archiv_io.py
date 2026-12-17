# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

import pytest
from pandas import DataFrame
from pandas import read_csv

from dave_core.archiv_io import archiv_inventory
from dave_core.archiv_io import from_archiv
from dave_core.archiv_io import to_archiv
from dave_core.dave_structure import create_empty_dataset
from dave_core.settings import dave_settings


@pytest.fixture
def archiv_dir(tmp_path, monkeypatch):
    monkeypatch.setitem(dave_settings, "dave_dir", tmp_path)
    directory = tmp_path / "datapool" / "dave_archiv"
    directory.mkdir(parents=True)
    return directory


def _dataset(data="34117", typ="postalcode"):
    dataset = create_empty_dataset()
    dataset.target_input = DataFrame(
        {
            "data": [data],
            "typ": [typ],
            "power_levels": [["lv"]],
            "gas_levels": [[]],
        }
    )
    return dataset


def test_archiv_inventory_creates_new_inventory(archiv_dir):
    exists, file_name = archiv_inventory(_dataset())

    assert exists is False
    assert file_name == "dataset_1"
    inventory = read_csv(archiv_dir / "inventory.csv")
    assert inventory.id.to_list() == [1]
    assert inventory.postalcode.to_list() == [34117]


def test_archiv_inventory_read_only_does_not_write(archiv_dir):
    exists, file_name = archiv_inventory(_dataset(), read_only=True)

    assert exists is False
    assert file_name == "dataset_1"
    assert not (archiv_dir / "inventory.csv").exists()


@pytest.mark.xfail(
    strict=True,
    raises=AttributeError,
    reason="CSV round-trip changes dtypes, so existing entries never match and append fails",
)
def test_archiv_inventory_finds_existing_dataset(archiv_dir):
    archiv_inventory(_dataset())

    exists, file_name = archiv_inventory(_dataset())

    assert exists is True
    assert file_name == "dataset_1"


def test_archiv_inventory_distinguishes_datasets(archiv_dir):
    archiv_inventory(_dataset())
    exists, file_name = archiv_inventory(_dataset(data="34118"), read_only=True)

    assert exists is False
    assert file_name == "dataset_2"


@pytest.mark.xfail(
    strict=True,
    raises=AttributeError,
    reason="archiv_inventory still uses the removed pandas DataFrame.append API",
)
def test_archiv_inventory_adds_second_dataset(archiv_dir):
    archiv_inventory(_dataset())
    archiv_inventory(_dataset(data="34118"))


def test_archiv_inventory_handles_other_target_types(archiv_dir):
    archiv_inventory(_dataset(data="Kassel", typ="town name"))

    inventory = read_csv(archiv_dir / "inventory.csv")
    assert inventory.town_name.to_list() == ["Kassel"]
    assert inventory.postalcode.isna().all()


def test_to_archiv_writes_dataset(archiv_dir):
    file_name = to_archiv(_dataset())

    assert file_name == "dataset_1"
    assert (archiv_dir / "dataset_1.h5").exists()
    assert (archiv_dir / "inventory.csv").exists()


@pytest.mark.xfail(
    strict=True,
    raises=AttributeError,
    reason="archiv_inventory uses the removed pandas DataFrame.append API",
)
def test_to_archiv_existing_dataset_does_not_overwrite(archiv_dir, capsys):
    to_archiv(_dataset())
    file_name = to_archiv(_dataset())

    assert file_name == "dataset_1"
    assert "already exist in the DaVe archiv" in capsys.readouterr().out


@pytest.mark.xfail(
    strict=True,
    raises=AttributeError,
    reason="from_archiv passes a string to Path.iterdir",
)
def test_from_archiv_reads_dataset(archiv_dir):
    to_archiv(_dataset())
    assert from_archiv("dataset_1.h5") is not None
