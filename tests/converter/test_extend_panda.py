# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module
from json import dumps

import pandapipes as ppi
from geopandas import GeoDataFrame
from pandapower.create import create_bus
from pandapower.create import create_empty_network
from pandapower.create import create_line_from_parameters
from pandas import DataFrame
from shapely.geometry import Point
from shapely.geometry import box

ep = import_module("dave_core.converter.extend_panda")


def _pp_net():
    net = create_empty_network()
    buses = [create_bus(net, vn_kv=20.0, name=f"b{i}") for i in range(3)]
    lines = [
        create_line_from_parameters(
            net,
            buses[0],
            buses[1],
            length_km=1.0,
            r_ohm_per_km=0.1,
            x_ohm_per_km=0.1,
            c_nf_per_km=0.0,
            max_i_ka=0.4,
        ),
        create_line_from_parameters(
            net,
            buses[1],
            buses[2],
            length_km=1.0,
            r_ohm_per_km=0.1,
            x_ohm_per_km=0.1,
            c_nf_per_km=0.0,
            max_i_ka=0.4,
        ),
    ]
    net.line["geo"] = [
        dumps({"coordinates": [[9.0, 51.0], [9.1, 51.1]], "type": "LineString"}),
        dumps({"coordinates": [[9.1, 51.1], [9.2, 51.2]], "type": "LineString"}),
    ]
    net.line_geodata = DataFrame(
        {"coords": [[(9.0, 51.0), (9.1, 51.1)], [(9.1, 51.1), (9.2, 51.2)]]},
        index=lines,
    )
    net.bus_geodata = DataFrame(
        {"x": [9.0, 9.1, 9.2], "y": [51.0, 51.1, 51.2]},
        index=buses,
    )
    return net


def _ppi_net():
    net = ppi.create_empty_network()
    junctions = [ppi.create_junction(net, pn_bar=1.0, tfluid_k=293.15) for _ in range(3)]
    pipes = [
        ppi.create_pipe_from_parameters(
            net,
            junctions[0],
            junctions[1],
            length_km=1.0,
            diameter_m=0.1,
            k_mm=0.1,
        ),
        ppi.create_pipe_from_parameters(
            net,
            junctions[1],
            junctions[2],
            length_km=1.0,
            diameter_m=0.1,
            k_mm=0.1,
        ),
    ]
    net.pipe_geodata = DataFrame(
        {"coords": [[(9.0, 51.0), (9.1, 51.1)], [(9.1, 51.1), (9.2, 51.2)]]},
        index=pipes,
    )
    net.junction_geodata = DataFrame(
        {"x": [9.0, 9.1, 9.2], "y": [51.0, 51.1, 51.2]},
        index=junctions,
    )
    return net


def test_get_grid_area_pandapower_convex_hull():
    area = ep.get_grid_area(_pp_net())

    assert area.is_valid


def test_get_grid_area_pandapower_without_convex_hull():
    area = ep.get_grid_area(_pp_net(), convex_hull=False)

    assert area.is_valid


def test_get_grid_area_pandapipes():
    area = ep.get_grid_area(_ppi_net())

    assert area.is_valid


def test_reduce_network_pandapower_cross_border():
    net = _pp_net()
    area = box(8.9, 50.9, 9.05, 51.05)

    ep.reduce_network(net, area, cross_border=True)

    assert net.bus.index.to_list() == [0, 1]


def test_reduce_network_pandapower_without_cross_border():
    net = _pp_net()
    area = box(8.9, 50.9, 9.15, 51.15)

    ep.reduce_network(net, area, cross_border=False)

    assert net.bus.index.to_list() == [0, 1]


def test_reduce_network_pandapipes_cross_border():
    net = _ppi_net()
    area = box(8.9, 50.9, 9.05, 51.05)

    ep.reduce_network(net, area, cross_border=True)

    assert net.junction.index.to_list() == [0, 1]


def test_reduce_network_pandapipes_without_cross_border():
    net = _ppi_net()
    area = box(8.9, 50.9, 9.15, 51.15)

    ep.reduce_network(net, area, cross_border=False)

    assert net.junction.index.to_list() == [0, 1]


def test_request_geo_data_without_reprojection(monkeypatch):
    called = {}

    def fake_create_grid(**kwargs):
        called.update(kwargs)
        return None, {"buildings": "data"}

    monkeypatch.setattr(ep, "create_grid", fake_create_grid)

    net = ep.request_geo_data(box(9.0, 51.0, 9.1, 51.1), "epsg:4326", save_data=False)

    assert net == {"buildings": "data"}
    assert called["geodata"] == ["ALL"]
    assert called["save_data"] is False


def test_request_geo_data_reprojects_geodata(monkeypatch):
    def fake_create_grid(**kwargs):
        buildings = GeoDataFrame(
            {"name": ["b"]},
            geometry=[Point(9.0, 51.0)],
            crs="EPSG:4326",
        )
        return None, {"buildings": buildings, "other": "unchanged"}

    monkeypatch.setattr(ep, "create_grid", fake_create_grid)

    net = ep.request_geo_data(box(9.0, 51.0, 9.1, 51.1), "epsg:3035")

    assert net["buildings"].geometry.iloc[0].x > 1e6
    assert net["other"] == "unchanged"


def test_add_geodata_extends_net(monkeypatch):
    monkeypatch.setattr(ep, "get_grid_area", lambda net, buffer, crs: box(9.0, 51.0, 9.1, 51.1))
    monkeypatch.setattr(
        ep,
        "request_geo_data",
        lambda area, crs, save_data: {"buildings": "b", "roads": "r"},
    )

    net = ep.add_geodata({}, save_data=False)

    assert net["buildings"] == "b"
    assert net["roads"] == "r"
