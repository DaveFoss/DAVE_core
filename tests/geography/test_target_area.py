# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

import pytest
from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely.geometry import MultiPolygon
from shapely.geometry import Polygon
from shapely.geometry import box

from dave_core.dave_structure import create_empty_dataset

target_area = import_module("dave_core.geography.target_area")


class _Bar:
    def __init__(self):
        self.updates = []
        self.closed = False

    def update(self, value):
        self.updates.append(value)

    def close(self):
        self.closed = True


def _meta(title="postal"):
    return {"Main": DataFrame({"Titel": [title]})}


def _postal():
    return GeoDataFrame(
        {
            "postalcode": ["11111", "22222", "33333"],
            "town": ["Kassel", "Berlin", "Munich"],
        },
        geometry=[box(0, 0, 1, 1), box(1, 1, 2, 2), box(2, 2, 3, 3)],
        crs="EPSG:4326",
    )


def _states():
    return GeoDataFrame(
        {"name": ["Hesse", "Bavaria"]},
        geometry=[box(0, 0, 1, 1), box(1, 1, 2, 2)],
        crs="EPSG:4326",
    )


def _nuts():
    return GeoDataFrame(
        {
            "NUTS_ID": ["DE71", "DE71", "DE92", "DE"],
            "LEVL_CODE": [3, 3, 3, 1],
        },
        geometry=[box(0, 0, 1, 1), box(0, 0, 1, 1), box(1, 1, 2, 2), box(0, 0, 2, 2)],
        crs="EPSG:4326",
    )


@pytest.fixture
def patch_readers(monkeypatch):
    monkeypatch.setattr(target_area, "read_postal", lambda: (_postal(), _meta()))
    monkeypatch.setattr(target_area, "read_federal_states", lambda: (_states(), _meta("states")))
    monkeypatch.setattr(
        target_area, "read_nuts_regions", lambda year=None: (_nuts(), _meta("nuts"))
    )
    monkeypatch.setattr(
        target_area,
        "intersection_with_area",
        lambda postal, target, remove_columns=True: postal[postal.postalcode == "11111"],
    )


def test_target_by_postalcode_specific(patch_readers):
    dataset = create_empty_dataset()

    result = target_area._target_by_postalcode(dataset, ["22222"])

    assert result.postalcode.tolist() == ["22222"]
    assert "postal" in dataset.meta_data.keys()


def test_target_by_postalcode_all(patch_readers):
    dataset = create_empty_dataset()

    result = target_area._target_by_postalcode(dataset, ["all"])

    assert len(result) == 3


def test_target_by_own_area_polygon(patch_readers):
    dataset = create_empty_dataset()
    area = Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])

    target, own_postal = target_area._target_by_own_area(dataset, area)

    assert target.iloc[0]["name"] == "own area"
    assert target.crs.to_string() == target_area.dave_settings["crs_main"]
    assert own_postal == ["11111"]
    assert "postal" in dataset.meta_data.keys()


def test_target_by_own_area_multipolygon(patch_readers):
    dataset = create_empty_dataset()
    area = MultiPolygon(
        [
            Polygon([(0, 0), (1, 0), (1, 1), (0, 1)]),
            Polygon([(2, 2), (3, 2), (3, 3), (2, 3)]),
        ]
    )

    target, own_postal = target_area._target_by_own_area(dataset, area)

    assert target.iloc[0]["name"] == "own area"
    assert own_postal == ["11111"]


def test_target_by_own_area_from_geojson_string(patch_readers, monkeypatch):
    dataset = create_empty_dataset()
    frame = GeoDataFrame(
        {"id": [1], "name": ["own"]},
        geometry=[box(0, 0, 1, 1)],
        crs="EPSG:4326",
    )
    monkeypatch.setattr(target_area, "from_json_string", lambda value: frame.copy())

    target, own_postal = target_area._target_by_own_area(dataset, '{"type": "Feature"}')

    assert "id" not in target.columns
    assert target.crs.to_string() == target_area.dave_settings["crs_main"]
    assert own_postal == ["11111"]


def test_target_by_own_area_from_shapefile(patch_readers, monkeypatch):
    dataset = create_empty_dataset()
    frame = GeoDataFrame(geometry=[box(0, 0, 1, 1)], crs="EPSG:4326")
    monkeypatch.setattr(target_area, "read_file", lambda path: frame.copy())

    target, own_postal = target_area._target_by_own_area(dataset, "area.shp")

    assert len(target) == 1
    assert own_postal == ["11111"]


def test_target_by_own_area_unknown_format(patch_readers, capsys):
    dataset = create_empty_dataset()

    # set an own area that is neither a string, Polygon nor MultiPolygon
    with pytest.raises(UnboundLocalError):
        target_area._target_by_own_area(dataset, 42)
    assert "The given format is unknown" in capsys.readouterr().out


def test_target_by_town_name_specific(patch_readers):
    dataset = create_empty_dataset()

    result, town_name = target_area._target_by_town_name(dataset, ["kassel"])

    assert result.town.tolist() == ["Kassel"]
    assert town_name == ["kassel"]


def test_target_by_town_name_all(patch_readers):
    dataset = create_empty_dataset()

    result, town_name = target_area._target_by_town_name(dataset, ["all"])

    assert len(result) == 3
    assert town_name == ["all"]


def test_target_by_town_name_unknown_raises(patch_readers):
    dataset = create_empty_dataset()

    with pytest.raises(ValueError, match="town name wasn`t found"):
        target_area._target_by_town_name(dataset, ["unknown"])


def test_target_by_federal_state_specific(patch_readers):
    dataset = create_empty_dataset()

    target, states, postal = target_area._target_by_federal_state(dataset, ["hessE"])

    assert target.name.tolist() == ["Hesse"]
    assert states == ["Hesse"]
    assert postal == ["11111"]
    assert "states" in dataset.meta_data.keys()


def test_target_by_federal_state_all(patch_readers):
    dataset = create_empty_dataset()

    target, states, postal = target_area._target_by_federal_state(dataset, ["all"])

    assert len(target) == 2
    assert states == ["all"]
    assert postal == ["11111"]


def test_target_by_federal_state_unknown_raises(patch_readers):
    dataset = create_empty_dataset()

    with pytest.raises(ValueError, match="federal state name wasn`t found"):
        target_area._target_by_federal_state(dataset, ["unknown"])


def test_target_by_nuts_region_specific(patch_readers):
    dataset = create_empty_dataset()

    target, postal = target_area._target_by_nuts_region(dataset, ["de71"])

    assert target.NUTS_ID.tolist() == ["DE71"]
    assert postal == ["11111"]


def test_target_by_nuts_region_year_tuple(patch_readers, monkeypatch):
    dataset = create_empty_dataset()
    years = []
    monkeypatch.setattr(
        target_area,
        "read_nuts_regions",
        lambda year=None: years.append(year) or (_nuts(), _meta("nuts")),
    )

    target_area._target_by_nuts_region(dataset, (["all"], "2021"))

    assert years == ["2021"]


def test_target_by_nuts_region_all(patch_readers):
    dataset = create_empty_dataset()

    target, _postal = target_area._target_by_nuts_region(dataset, ["all"])

    assert len(target) == 2


def test_target_by_nuts_region_unknown_raises(patch_readers):
    dataset = create_empty_dataset()

    with pytest.raises(ValueError, match="nuts region name wasn`t found"):
        target_area._target_by_nuts_region(dataset, ["XX99"])


def test_target_data_postalcode(patch_readers):
    dataset = create_empty_dataset()

    result = target_area.target_data(dataset, ["11111"], None, None, None, None, [], [])

    assert result.postalcode.tolist() == ["11111"]
    assert dataset.target_input.iloc[0].typ == "postalcode"


def test_target_data_town_name(patch_readers):
    dataset = create_empty_dataset()

    target_area.target_data(dataset, None, ["Kassel"], None, None, None, ["mv"], [])

    assert dataset.target_input.iloc[0].typ == "town name"


def test_target_data_federal_state(patch_readers):
    dataset = create_empty_dataset()

    target_area.target_data(dataset, None, None, ["Hesse"], None, None, [], [])

    assert dataset.target_input.iloc[0].typ == "federal state"
    assert dataset.target_input.iloc[0].federal_states == ["Hesse"]


def test_target_data_nuts_region(patch_readers):
    dataset = create_empty_dataset()

    target_area.target_data(dataset, None, None, None, ["DE71"], None, [], [])

    assert dataset.target_input.iloc[0].typ == "nuts region"


def test_target_data_own_area(patch_readers):
    dataset = create_empty_dataset()
    area = Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])

    target_area.target_data(dataset, None, None, None, None, area, [], [])

    assert dataset.target_input.iloc[0].typ == "own area"


def test_target_data_without_input_raises():
    dataset = create_empty_dataset()

    with pytest.raises(SyntaxError, match="target area wasn`t defined"):
        target_area.target_data(dataset, None, None, None, None, None, [], [])


def test_target_area_postalcode_loads_osm(patch_readers, monkeypatch):
    dataset = create_empty_dataset()
    bar = _Bar()
    calls = []
    monkeypatch.setattr(target_area, "create_tqdm", lambda **kwargs: bar)
    monkeypatch.setattr(
        target_area, "archiv_inventory", lambda grid_data, read_only: (False, "none")
    )
    monkeypatch.setattr(
        target_area,
        "from_osm",
        lambda grid_data, pbar, *args, **kwargs: calls.append(kwargs["target_geom"]),
    )

    file_exists, file_name = target_area.target_area(dataset, ["mv"], [], postalcode=["11111"])

    assert file_exists is False
    assert file_name == "none"
    assert len(calls) == 1
    assert bar.closed
    assert bar.updates[-1] == 9.99


def test_target_area_town_name_loads_osm(patch_readers, monkeypatch):
    dataset = create_empty_dataset()
    bar = _Bar()
    calls = []
    monkeypatch.setattr(target_area, "create_tqdm", lambda **kwargs: bar)
    monkeypatch.setattr(
        target_area, "archiv_inventory", lambda grid_data, read_only: (False, "none")
    )
    monkeypatch.setattr(
        target_area,
        "from_osm",
        lambda grid_data, pbar, *args, **kwargs: calls.append(kwargs["target_geom"]),
    )

    target_area.target_area(dataset, [], [], town_name=["Kassel"])

    assert len(calls) == 1


def test_target_area_existing_archive(patch_readers, monkeypatch):
    dataset = create_empty_dataset()
    dataset.area = _postal()
    dataset.target_input = DataFrame({"typ": ["postalcode"]})
    bar = _Bar()
    monkeypatch.setattr(target_area, "create_tqdm", lambda **kwargs: bar)
    monkeypatch.setattr(
        target_area, "archiv_inventory", lambda grid_data, read_only: (True, "model")
    )
    monkeypatch.setattr(
        target_area,
        "from_osm",
        lambda *args, **kwargs: pytest.fail("OSM should not be queried"),
    )

    file_exists, file_name = target_area.target_area(dataset, [], [], postalcode=["11111"])

    assert file_exists is True
    assert file_name == "model"
    assert bar.closed


def test_target_area_uses_existing_area(patch_readers, monkeypatch):
    dataset = create_empty_dataset()
    dataset.area = _postal()
    dataset.target_input = DataFrame({"typ": ["postalcode"]})
    bar = _Bar()
    monkeypatch.setattr(target_area, "create_tqdm", lambda **kwargs: bar)
    monkeypatch.setattr(target_area, "archiv_inventory", lambda grid_data, read_only: (True, "x"))

    target_area.target_area(dataset, [], [], postalcode=["11111"])

    assert len(dataset.area) == 3
