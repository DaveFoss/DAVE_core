# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

from geopandas import GeoDataFrame
from shapely.geometry import Point

from dave_core.dave_structure import create_empty_dataset

electrical_check = import_module("dave_core.plausibility.electrical_check")


def test_check_power_flow_lv_net_group(monkeypatch, capsys):
    dataset = create_empty_dataset()
    dataset.lv_data.lv_nodes = GeoDataFrame(
        {"net_group": [1, 1, 2]},
        geometry=[Point(0, 0), Point(1, 1), Point(2, 2)],
        crs="EPSG:3035",
    )
    groups = []
    monkeypatch.setattr(
        electrical_check,
        "lv_net_by_net_group",
        lambda grid_data, net_group=None, keep_geo=True: (
            groups.append(net_group) or f"net_{net_group}"
        ),
    )

    electrical_check.check_power_flow_lv_net_group(dataset)

    assert groups == [1, 2]
    output = capsys.readouterr().out
    assert "net_1" in output
    assert "net_2" in output
