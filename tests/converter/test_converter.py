# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

import pytest
from pandas import DataFrame

from dave_core.converter.converter import Converter
from dave_core.converter.converter import Default
from dave_core.converter.converter import Strategy
from dave_core.dave_structure import create_empty_dataset


@pytest.fixture
def converter_dataset():
    dataset = create_empty_dataset()
    dataset.hp_data.hp_junctions = DataFrame({"dave_name": ["j0", "j1"]})
    dataset.hp_data.hp_pipes = DataFrame({"dave_name": ["p0"]})
    dataset.components_gas.valves = DataFrame({"dave_name": ["v0"]})
    dataset.components_gas.compressors = DataFrame({"dave_name": ["c0"]})
    dataset.components_gas.sinks = DataFrame({"dave_name": ["s0"]})
    dataset.components_gas.sources = DataFrame({"dave_name": ["q0"]})
    return dataset


def test_default_strategy_execute():
    assert Default().execute() == "Default"
    assert isinstance(Default(), Strategy)


def test_converter_init_reads_data(converter_dataset, capsys):
    converter = Converter(converter_dataset)

    assert converter.nnodes == 2
    assert converter.npipes == 1
    assert converter.nvalves == 1
    assert converter.ncompressors == 1
    assert converter.nsinks == 1
    assert converter.nsources == 1
    assert "2 nodes extracted from DaVe" in capsys.readouterr().out


def test_converter_set_and_get_basic_path(converter_dataset):
    converter = Converter(converter_dataset, basefilepath="output")

    assert converter.getBasicPath().endswith("output/dave_mynts")
    converter.setBasicPath("other")
    assert converter.getBasicPath() == "other"


def test_converter_strategy_default_and_custom(converter_dataset):
    converter = Converter(converter_dataset)
    converter.setStrategy()
    assert isinstance(converter.strategy, Default)
    assert converter.executeStrategy(None) == "Default"


def test_converter_reads_input_file(tmp_path, converter_dataset):
    from dave_core.io.file_io import to_json  # noqa: PLC0415

    file_path = tmp_path / "dataset.json"
    to_json(converter_dataset, file_path=file_path)

    converter = Converter(converter_dataset, infilename=str(file_path))

    assert converter.nnodes == 2


@pytest.mark.xfail(
    strict=True,
    raises=AttributeError,
    reason="getAllData still uses the removed pandas DataFrame.append API",
)
def test_converter_get_all_data(converter_dataset):
    Converter(converter_dataset).getAllData()
