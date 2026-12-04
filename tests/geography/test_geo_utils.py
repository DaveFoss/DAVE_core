# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from contextlib import nullcontext
from importlib import import_module

import pytest
from geopandas import GeoDataFrame
from geopandas import GeoSeries
from shapely.geometry import LineString
from shapely.geometry import Point

geo_utils = import_module("dave_core.geography.geo_utils")


class _FakeDask:
    def __init__(self, obj):
        self.obj = obj

    def apply(self, func, *args, **kwargs):
        kwargs.pop("meta", None)
        return _FakeDask(self.obj.apply(func, *args, **kwargs))

    def compute(self):
        return self.obj


@pytest.fixture
def fake_dask(monkeypatch):
    monkeypatch.setattr(geo_utils, "from_geopandas", lambda obj, npartitions=None: _FakeDask(obj))
    monkeypatch.setattr(geo_utils, "create_tqdm_dask", lambda **kwargs: nullcontext())


def test_nearest_road_points(fake_dask):
    points = GeoSeries([Point(0, 10), Point(1000, 10)], crs="EPSG:3035")
    roads = GeoSeries([LineString([(0, 0), (1000, 0)])], crs="EPSG:3035")

    result = geo_utils.nearest_road_points(points, roads)

    assert result.tolist() == [Point(0, 0), Point(1000, 0)]


def test_generate_road_endings(fake_dask):
    roads = GeoDataFrame(
        {"name": ["a", "b"]},
        geometry=[
            LineString([(0, 0), (1000, 0)]),
            LineString([(1000, 0), (1000, 1000)]),
        ],
        crs="EPSG:3035",
    )
    nodes = GeoDataFrame(
        {"dave_name": ["start"]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )

    result = geo_utils.generate_road_endings(roads, nodes)

    assert len(result) == 3
    assert set(result.node_type) == {"road_ending"}
    assert set(result.source) == {"dave internal"}
    assert Point(0, 0) not in result.geometry.tolist()
