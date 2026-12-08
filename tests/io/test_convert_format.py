# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

import numpy as np
import pytest
from geopandas import GeoDataFrame
from geopandas import GeoSeries
from pandas import DataFrame
from pandas import Series
from shapely.geometry import LineString
from shapely.geometry import Point
from shapely.wkb import dumps

from dave_core.dave_structure import create_empty_dataset
from dave_core.io.convert_format import change_crs
from dave_core.io.convert_format import change_empty_gpd
from dave_core.io.convert_format import change_nan
from dave_core.io.convert_format import wkb_to_wkt
from dave_core.io.convert_format import wkt_to_wkb
from dave_core.io.convert_format import wkt_to_wkb_dataset


@pytest.fixture
def geodataframe():
    return GeoDataFrame(
        {"dave_name": ["line_0", "line_1"]},
        geometry=[
            LineString([(0, 0), (1, 1)]),
            LineString([(1, 1), (2, 2)]),
        ],
        crs="EPSG:3035",
    )


def test_wkb_to_wkt_converts_hex_geometry():
    data = DataFrame({"dave_name": ["p0"], "geometry": [dumps(Point(1, 2))]})
    result = wkb_to_wkt(data, "EPSG:4326")
    assert isinstance(result, GeoDataFrame)
    assert result.crs.to_string() == "EPSG:4326"
    assert result.geometry.iloc[0].equals(Point(1, 2))


def test_wkb_to_wkt_without_geometry_column_raises():
    data = DataFrame({"value": [1]})
    with pytest.raises(ValueError, match="geometry"):
        wkb_to_wkt(data, "EPSG:4326")


def test_wkt_to_wkb_converts_geometry(geodataframe):
    result = wkt_to_wkb(geodataframe)
    assert isinstance(result, DataFrame)
    assert not isinstance(result, GeoDataFrame)
    assert isinstance(result.geometry.iloc[0], bytes)


def test_wkt_to_wkb_without_geometry_column():
    data = GeoDataFrame({"value": [1]})
    result = wkt_to_wkb(data)
    assert isinstance(result, DataFrame)
    assert "geometry" not in result.columns


def test_wkt_to_wkb_empty_dataframe():
    result = wkt_to_wkb(GeoDataFrame([]))
    assert isinstance(result, DataFrame)
    assert result.empty


def test_wkt_to_wkb_dataset_covers_nested_levels(geodataframe):
    dataset = create_empty_dataset()
    dataset.area = geodataframe.copy()
    dataset.components_power.transformers.mv_lv = geodataframe.copy()

    result = wkt_to_wkb_dataset(dataset)

    assert isinstance(result.area.geometry.iloc[0], bytes)
    assert isinstance(result.components_power.transformers.mv_lv.geometry.iloc[0], bytes)
    # the original dataset must not be modified
    assert not isinstance(dataset.area.geometry.iloc[0], bytes)


@pytest.mark.xfail(
    strict=True,
    reason="wkt_to_wkb_dataset checks the parent davestructure twice instead of the child, "
    "so two-level GeoDataFrames such as road_data.roads are not converted",
)
def test_wkt_to_wkb_dataset_two_level_tables(geodataframe):
    dataset = create_empty_dataset()
    dataset.road_data.roads = geodataframe.copy()
    result = wkt_to_wkb_dataset(dataset)
    assert isinstance(result.road_data.roads.geometry.iloc[0], bytes)


def test_change_empty_gpd_replaces_empty_geodata():
    dataset = create_empty_dataset()
    dataset.area = GeoDataFrame([])
    dataset.road_data.road_junctions = GeoSeries([], crs="EPSG:3035")
    non_empty = GeoDataFrame({"value": [1]}, geometry=[Point(0, 0)], crs="EPSG:3035")
    dataset.road_data.roads = non_empty

    result = change_empty_gpd(dataset)

    assert isinstance(result.area, DataFrame)
    assert not isinstance(result.area, GeoDataFrame)
    assert isinstance(result.road_data.road_junctions, Series)
    assert isinstance(result.road_data.roads, GeoDataFrame)
    assert len(result.road_data.roads) == 1
    # deep copy semantics
    assert isinstance(dataset.area, GeoDataFrame)


def test_change_nan_replaces_nan_values():
    dataset = create_empty_dataset()
    dataset.landuse = GeoDataFrame(
        {"value": Series(["a", np.nan], dtype=object)},
        geometry=[Point(0, 0), Point(1, 1)],
        crs="EPSG:3035",
    )
    dataset.target_input = DataFrame({"data": Series(["a", np.nan], dtype=object)})
    dataset.road_data.road_endings = Series(["a", np.nan], dtype=object)

    result = change_nan(dataset)

    assert result.landuse["value"].iloc[1] is None
    assert result.target_input["data"].iloc[0] == "a"
    assert result.target_input["data"].iloc[1] is None
    assert result.road_data.road_endings.iloc[1] is None


def test_change_crs_reprojects_geodata():
    dataset = create_empty_dataset()
    dataset.area = GeoDataFrame({"name": ["area"]}, geometry=[Point(9.0, 51.0)], crs="EPSG:4326")
    dataset.road_data.roads = GeoDataFrame(
        {"name": ["road"]}, geometry=[LineString([(9.0, 51.0), (9.1, 51.1)])], crs="EPSG:4326"
    )

    result = change_crs(dataset, "EPSG:3035")

    assert result.area.crs.to_string() == "EPSG:3035"
    assert result.road_data.roads.crs.to_string() == "EPSG:3035"
    assert dataset.area.crs.to_string() == "EPSG:4326"


def test_change_crs_keeps_matching_crs():
    dataset = create_empty_dataset()
    dataset.area = GeoDataFrame({"name": ["area"]}, geometry=[Point(0, 0)], crs="EPSG:3035")
    result = change_crs(dataset, "EPSG:3035")
    assert result.area.crs.to_string() == "EPSG:3035"
