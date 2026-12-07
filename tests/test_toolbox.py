# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from pathlib import Path

import pytest
from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely.geometry import LineString
from shapely.geometry import MultiLineString
from shapely.geometry import Point
from shapely.geometry import Polygon

from dave_core.toolbox import add_dave_name
from dave_core.toolbox import adress_to_coords
from dave_core.toolbox import check_types
from dave_core.toolbox import create_interim_area
from dave_core.toolbox import get_data_path
from dave_core.toolbox import intersect_with_composition
from dave_core.toolbox import intersection_with_area
from dave_core.toolbox import multiline_coords
from dave_core.toolbox import related_sub
from dave_core.toolbox import voronoi


def test_multiline_coords():
    # define multilinestring
    lines = [[(0, 0), (1, 1), (2, 0)], [(2, 1), (3, 1), (4, 2)], [(0, 2), (1, 3), (2, 2)]]
    multi_line = MultiLineString(lines)
    # extract coordinates from multilinestring
    coords = multiline_coords(multi_line)
    # check coordinates
    assert isinstance(coords, list)
    assert len(coords) == 9


def test_multiline_coords_single_line():
    coords = multiline_coords(MultiLineString([[(0, 0), (1, 1)]]))
    assert coords == [(0, 0), (1, 1)]


def test_add_dave_name_inserts_and_replaces_column():
    data = DataFrame({"dave_name": ["old"], "value": [1]}, index=[5, 6])
    result = add_dave_name(data, "bus")
    assert result.dave_name.to_list() == ["bus_0", "bus_1"]
    assert "value" in result.columns


def test_create_interim_area_with_isolated_areas():
    areas = GeoDataFrame(
        {"name": ["a", "b"]},
        geometry=[
            Polygon([(0, 0), (1, 0), (1, 1), (0, 1)]),
            Polygon([(5, 0), (6, 0), (6, 1), (5, 1)]),
        ],
        crs="EPSG:3035",
    )

    result = create_interim_area(areas)

    assert len(result) == 4
    assert result.name.to_list()[:2] == ["a", "b"]
    assert result.name.to_list()[2:] == ["interim area", "interim area"]


def test_create_interim_area_with_adjacent_areas():
    areas = GeoDataFrame(
        {"name": ["a", "b"]},
        geometry=[
            Polygon([(0, 0), (1, 0), (1, 1), (0, 1)]),
            Polygon([(1, 0), (2, 0), (2, 1), (1, 1)]),
        ],
        crs="EPSG:3035",
    )

    result = create_interim_area(areas)

    assert len(result) == 2


def test_create_interim_area_single_area_untouched():
    areas = GeoDataFrame(
        {"name": ["a"]},
        geometry=[Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])],
        crs="EPSG:3035",
    )

    assert len(create_interim_area(areas)) == 1


def test_voronoi_without_centroid_parameters(make_nodes):
    points = make_nodes(n=4)

    polygons = voronoi(points, polygon_param=False)

    assert len(polygons) > 0
    assert "dave_name" not in polygons.columns


def test_voronoi_with_centroid_parameters(make_nodes):
    points = make_nodes(n=4, dave_name="bus")

    polygons = voronoi(points)

    assert "dave_name" in polygons.columns
    assert set(polygons.dave_name.unique()) <= {"bus_0", "bus_1", "bus_2", "bus_3", "fail"}


def test_voronoi_fields_are_named_after_the_nearest_point(make_nodes):
    points = make_nodes(n=1, dave_name="bus")

    polygons = voronoi(points)

    assert polygons.dave_name.iloc[0] == "bus_0"


class _FakeLocation:
    longitude = 9.5
    latitude = 51.3


class _FakeGeolocator:
    def __init__(self, results):
        self.results = list(results)
        self.calls = 0

    def geocode(self, adress):
        self.calls += 1
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def test_adress_to_coords_returns_coordinates():
    geolocator = _FakeGeolocator([_FakeLocation()])
    assert adress_to_coords("some address", geolocator=geolocator) == (9.5, 51.3)


def test_adress_to_coords_without_address_returns_none():
    assert adress_to_coords("", geolocator=_FakeGeolocator([])) == (None, None)


def test_adress_to_coords_unknown_address_returns_none():
    assert adress_to_coords("unknown", geolocator=_FakeGeolocator([None])) == (None, None)


def test_adress_to_coords_falls_back_to_nominatim(monkeypatch):
    from geopy.exc import GeocoderUnavailable  # noqa: PLC0415

    from dave_core import toolbox  # noqa: PLC0415

    errors = [GeocoderUnavailable(), GeocoderUnavailable(), GeocoderUnavailable()]
    primary = _FakeGeolocator(errors)
    fallback = _FakeGeolocator([_FakeLocation()])
    monkeypatch.setattr(toolbox, "sleep", lambda seconds: None)
    monkeypatch.setattr(toolbox, "Nominatim", lambda **kwargs: fallback)

    assert adress_to_coords("address", geolocator=primary) == (9.5, 51.3)
    assert fallback.calls == 1


def test_get_data_path_with_filename():
    result = get_data_path("inventory.csv", "dave_archiv")
    assert Path(result).parts[-3:] == ("datapool", "dave_archiv", "inventory.csv")


def test_get_data_path_without_filename():
    result = get_data_path(None, "dave_archiv")
    assert Path(result).parts[-2:] == ("datapool", "dave_archiv")


def test_intersection_with_area_point_data(make_nodes, make_area):
    points = make_nodes(n=3)
    area = make_area(size=500)

    result = intersection_with_area(points, area)

    assert len(result) == 1
    assert result.dave_name.iloc[0] == "node_0"
    assert "name" not in result.columns


def test_intersection_with_area_keeps_area_columns(make_nodes, make_area):
    result = intersection_with_area(make_nodes(n=3), make_area(size=500), remove_columns=False)
    assert "name" in result.columns


def test_intersection_with_area_multiple_area_polygons(make_nodes):
    area = GeoDataFrame(
        {"name": ["a", "b"]},
        geometry=[
            Polygon([(0, 0), (500, 0), (500, 500), (0, 500)]),
            Polygon([(500, 0), (2000, 0), (2000, 2000), (500, 2000)]),
        ],
        crs="EPSG:3035",
    )

    result = intersection_with_area(make_nodes(n=3), area)

    assert len(result) == 3


def test_intersection_with_area_mixed_gdf_geometries(make_area):
    mixed = GeoDataFrame(
        {"label": ["p", "l"]},
        geometry=[Point(10, 10), LineString([(0, 0), (100, 100)])],
        crs="EPSG:3035",
    )

    result = intersection_with_area(mixed, make_area(size=500))

    assert len(result) == 2


def test_intersection_with_area_mixed_area_geometries(make_nodes):
    area = GeoDataFrame(
        {"name": ["poly", "line"]},
        geometry=[
            Polygon([(0, 0), (1000, 0), (1000, 1000), (0, 1000)]),
            LineString([(0, 0), (1000, 1000)]),
        ],
        crs="EPSG:3035",
    )

    result = intersection_with_area(make_nodes(n=2), area)

    assert len(result) >= 1


def test_intersect_with_composition_polygon_to_polygon():
    gdf1 = GeoDataFrame(
        {"name": ["area"]},
        geometry=[Polygon([(0, 0), (2, 0), (2, 2), (0, 2)])],
        crs="EPSG:3035",
    )
    gdf2 = GeoDataFrame(
        {"name": ["left", "right"]},
        geometry=[
            Polygon([(0, 0), (1, 0), (1, 2), (0, 2)]),
            Polygon([(1, 0), (2, 0), (2, 2), (1, 2)]),
        ],
        crs="EPSG:3035",
    )

    result = intersect_with_composition(gdf1, gdf2, gdf1_name="name")

    assert len(result) == 2
    assert set(result.area_percentage.round(3)) == {0.5}


def test_intersect_with_composition_point_voronoi(make_nodes):
    gdf1 = GeoDataFrame(
        {"name": ["area"]},
        geometry=[Polygon([(0, 0), (2000, 0), (2000, 2000), (0, 2000)])],
        crs="EPSG:3035",
    )

    result = intersect_with_composition(gdf1, make_nodes(n=4))

    assert not result.empty
    assert "area_percentage" in result.columns


def test_intersect_with_composition_uses_first_column_as_name():
    gdf1 = GeoDataFrame(
        {"label": ["area"]},
        geometry=[Polygon([(0, 0), (2, 0), (2, 2), (0, 2)])],
        crs="EPSG:3035",
    )
    gdf2 = GeoDataFrame(
        {"name": ["all"]},
        geometry=[Polygon([(0, 0), (2, 0), (2, 2), (0, 2)])],
        crs="EPSG:3035",
    )

    result = intersect_with_composition(gdf1, gdf2)

    assert result.area_percentage.round(3).iloc[0] == 1.0


def test_related_sub_matches_within_and_near():
    substations = GeoDataFrame(
        {
            "dave_name": ["subst_0", "subst_1", "subst_2"],
            "ego_subst_id": [10, 20, 30],
            "subst_name": ["a", "b", "c"],
        },
        geometry=[Point(0, 0), Point(100, 0), Point(1000, 0)],
        crs="EPSG:3035",
    )

    ids, names, subst_names = related_sub(Point(0, 0), substations)

    assert 10 in ids
    assert "subst_0" in names
    assert "a" in subst_names


def test_related_sub_without_subst_name_column():
    substations = GeoDataFrame(
        {"dave_name": ["subst_0"], "ego_subst_id": [10]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )

    ids, names, subst_names = related_sub(Point(0, 0), substations)

    assert ids == [10]
    assert names == ["subst_0"]
    assert subst_names == "nan"


def test_related_sub_without_match():
    substations = GeoDataFrame(
        {"dave_name": ["subst_0"], "ego_subst_id": [10]},
        geometry=[Point(1000, 0)],
        crs="EPSG:3035",
    )

    ids, names, subst_names = related_sub(Point(0, 0), substations)

    assert ids == []
    assert names == []
    assert subst_names == "nan"


def test_check_types_returns_all_levels():
    from dave_core.dave_structure import create_empty_dataset  # noqa: PLC0415

    types = check_types(create_empty_dataset())

    assert types["area"] is GeoDataFrame
    assert "commercial" in types
    assert "ehv_ehv" in types


@pytest.mark.local
@pytest.mark.network
def test_adress_to_coords():
    # define example adress
    adress = "Joseph-Beuys-Straße 8 34117 Kassel"
    # request coordinates
    coords = adress_to_coords(adress, geolocator=None)
    # check coordinates
    assert coords == (9.487695307232, 51.319827694129)
