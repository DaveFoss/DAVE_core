# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from pandas import DataFrame

from dave_core.converter.elements import Element
from dave_core.converter.elements import Elements


def test_element_add_get_and_missing():
    element = Element("p", "pipe_0")
    element.addAttribute("length_km", 1.5)

    assert element.type == "p"
    assert element.name == "pipe_0"
    assert element.get("length_km") == 1.5
    assert element.get("unknown") is None


def test_element_props_iterates_attributes():
    element = Element()
    element.addAttribute("a", 1)
    element.addAttribute("b", 2)

    assert list(element.props()) == ["a", "b"]


def test_elements_insert_existing_dave_names():
    data = DataFrame(
        {"dave_name": ["pipe_a", "pipe_b"], "length_km": [1.0, 2.0]},
    )
    elements = Elements("p", data)

    assert elements.type == "p"
    assert elements.n_ele == 2
    assert elements.get("pipe_a").get("length_km") == 1.0
    assert elements.get("missing") is None


def test_elements_insert_generates_names_and_ignores_metadata():
    data = DataFrame(
        {
            "length_km": [1.0],
            "param": ["meta"],
            "uncertainty": [0.1],
            "method": ["x"],
        }
    )
    elements = Elements("p", data)

    assert elements.get("pipe_0") is not None
    element = elements.get("pipe_0")
    assert element.get("length_km") == 1.0
    assert element.get("param") is None
    assert element.get("uncertainty") is None
    assert element.get("method") is None


def test_elements_initial_without_data():
    elements = Elements()
    assert elements.type == "None"
    assert elements.n_ele == 0


def test_elements_next_ele_cycles():
    elements = Elements("n", DataFrame({"dave_name": ["n_0", "n_1"]}))

    first = elements.nextEle()
    second = elements.nextEle()
    assert first is not None
    assert second is not None
    assert {first.name, second.name} == {"n_0", "n_1"}
    assert elements.nextEle() is None
    assert elements.nextEle() is not None
