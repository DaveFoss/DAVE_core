# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

import sys
import types
from importlib import import_module

import pytest
from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely.geometry import LineString
from shapely.geometry import Point
from shapely.geometry import Polygon
from shapely.wkb import dumps

local = import_module("dave_core.datapool.local_osm_source")


class _Way:
    def __init__(self, way_id, coords, tags):
        self.id = way_id
        self.coords = coords
        self.tags = tags


class _Member:
    def __init__(self, ref, member_type):
        self.ref = ref
        self.type = member_type

    def __getitem__(self, key):
        return {"ref": self.ref, "type": self.type}[key]


class _Relation:
    def __init__(self, rel_id, tags, members):
        self.id = rel_id
        self.tags = tags
        self.members = members


def _fake_osmium_module():
    module = types.ModuleType("osmium")

    class InvalidLocationError(Exception):
        pass

    class SimpleHandler:
        def __init__(self):
            pass

        def apply_file(self, path, locations=True, idx=None):
            # valid way matching a way category
            self.way(_Way(1, [(9.0, 51.0), (9.01, 51.01)], {"highway": "residential"}))
            # valid way matching a tag category
            self.way(_Way(2, [(9.0, 51.0), (9.02, 51.02)], {"building": "yes"}))
            # way without tags, but member of a landuse relation
            self.way(_Way(3, [(9.0, 51.0), (9.03, 51.03)], {}))
            # way outside of the requested area
            self.way(_Way(4, [(0.0, 0.0), (0.01, 0.01)], {"building": "yes"}))
            # way with invalid location
            self.way(_Way(5, [(9.0, 51.0)], {"building": "yes"}))
            self.relation(
                _Relation(
                    10,
                    {"landuse": "forest"},
                    [_Member(3, "w"), _Member(2, "n")],
                )
            )

    class _Factory:
        def create_linestring(self, way):
            if len(way.coords) < 2:
                raise InvalidLocationError("invalid")
            return dumps(LineString(way.coords), hex=True)

    module.SimpleHandler = SimpleHandler
    module.InvalidLocationError = InvalidLocationError
    module.geom = types.SimpleNamespace(WKBFactory=_Factory)
    return module


def _area():
    return Polygon([(8.9, 50.9), (9.1, 50.9), (9.1, 51.1), (8.9, 51.1)])


@pytest.fixture(autouse=True)
def _clear_scan_cache():
    local._SCAN_CACHE.clear()
    yield
    local._SCAN_CACHE.clear()


@pytest.fixture
def fake_osmium(monkeypatch):
    """Pretend that pyosmium is installed; these tests patch scan/cache themselves."""
    monkeypatch.setitem(sys.modules, "osmium", types.ModuleType("osmium"))


def test_status_falls_back_to_print(monkeypatch, capsys):
    def raising_write(message):
        raise OSError("closed")

    monkeypatch.setattr(local.tqdm, "write", raising_write)

    local._status("hello")

    assert "hello" in capsys.readouterr().out


def test_category_filter_matches():
    filt = local._CategoryFilter("highway", ["residential"], ["way"], ["id"])

    assert not filt.matches({})
    assert not filt.matches({"highway": "motorway"})
    assert filt.matches({"highway": "residential"})

    always = local._CategoryFilter("building", True, ["way"], ["id"])
    assert always.matches({"building": "yes"})
    assert not always.matches({"highway": "yes"})


def test_area_cache_key_uses_wkb():
    area = _area()

    assert local._area_cache_key(area) == area.wkb


def test_disk_cache_dir_default_and_configured(monkeypatch, tmp_path):
    pbf = tmp_path / "germany.osm.pbf"
    pbf.write_bytes(b"x")

    monkeypatch.setitem(local.dave_settings, "osm_pbf_cache_dir", "")
    default_dir = local._disk_cache_dir(pbf, _area())
    assert default_dir.parent == tmp_path / "cache"

    custom = tmp_path / "custom"
    monkeypatch.setitem(local.dave_settings, "osm_pbf_cache_dir", str(custom))
    assert local._disk_cache_dir(pbf, _area()).parent == custom


def test_load_disk_cache_missing_dir(tmp_path):
    assert local._load_disk_cache(tmp_path / "nope", ["building"]) is None


def test_load_disk_cache_incomplete(tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()

    assert local._load_disk_cache(cache_dir, ["building"]) is None


def test_load_disk_cache_read_error(monkeypatch, tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    (cache_dir / "building.parquet").write_text("x")

    def raising_read(path):
        raise ValueError("broken")

    monkeypatch.setattr(local, "read_parquet", raising_read)

    assert local._load_disk_cache(cache_dir, ["building"]) is None


def test_load_disk_cache_success(monkeypatch, tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    (cache_dir / "building.parquet").write_text("x")
    monkeypatch.setattr(local, "read_parquet", lambda path: DataFrame({"a": [1]}))

    result = local._load_disk_cache(cache_dir, ["building"])

    assert result["building"].to_dict("list") == {"a": [1]}


def test_save_disk_cache_writes_all_frames(tmp_path):
    cache_dir = tmp_path / "cache"

    class _Frame:
        def __init__(self, name):
            self.name = name

        def to_parquet(self, path):
            path.write_text(self.name)

    local._save_disk_cache(cache_dir, {"building": _Frame("b"), "road": _Frame("r")})

    assert (cache_dir / "building.parquet").read_text() == "b"
    assert (cache_dir / "road.parquet").read_text() == "r"
    assert not (tmp_path / "cache.tmp").exists()


def test_build_row_skips_geometry_and_missing_tags():
    row = local._build_row(
        1, Point(0, 0), {"name": "x", "building": "yes"}, ["id", "name", "landuse"]
    )

    assert row["id"] == "1"
    assert row["name"] == "x"
    assert "landuse" not in row


def test_get_local_osm_data_disabled(monkeypatch):
    monkeypatch.setitem(local.dave_settings, "osm_use_local_pbf", False)

    assert local.get_local_osm_data("building", _area()) == (None, "disabled")


def test_get_local_osm_data_missing_path(monkeypatch):
    monkeypatch.setitem(local.dave_settings, "osm_use_local_pbf", True)
    monkeypatch.setitem(local.dave_settings, "osm_pbf_path", "")

    assert local.get_local_osm_data("building", _area()) == (None, "missing")


def test_get_local_osm_data_path_is_not_a_file(monkeypatch, tmp_path):
    monkeypatch.setitem(local.dave_settings, "osm_use_local_pbf", True)
    monkeypatch.setitem(local.dave_settings, "osm_pbf_path", str(tmp_path / "missing.pbf"))

    assert local.get_local_osm_data("building", _area()) == (None, "missing")


def test_get_local_osm_data_without_reader(monkeypatch, tmp_path, capsys):
    pbf = tmp_path / "germany.osm.pbf"
    pbf.write_bytes(b"x")
    monkeypatch.setitem(local.dave_settings, "osm_use_local_pbf", True)
    monkeypatch.setitem(local.dave_settings, "osm_pbf_path", str(pbf))
    monkeypatch.setitem(sys.modules, "osmium", None)
    monkeypatch.setattr(local, "_WARNED_NO_READER", False)

    assert local.get_local_osm_data("building", _area()) == (None, "no_reader")
    assert "optional 'osmium' package is not installed" in capsys.readouterr().out


def test_get_local_osm_data_from_memory_cache(monkeypatch, tmp_path, fake_osmium):
    pbf = tmp_path / "germany.osm.pbf"
    pbf.write_bytes(b"x")
    monkeypatch.setitem(local.dave_settings, "osm_pbf_path", str(pbf))
    area = _area()
    frame = GeoDataFrame({"id": ["1"]}, geometry=[Point(0, 0)], crs="EPSG:4326")
    monkeypatch.setitem(local._SCAN_CACHE, local._area_cache_key(area), {"building": frame})

    data, status = local.get_local_osm_data("building", area)

    assert status == "cache"
    assert data.equals(frame)


def test_get_local_osm_data_from_disk_cache(monkeypatch, tmp_path, fake_osmium):
    pbf = tmp_path / "germany.osm.pbf"
    pbf.write_bytes(b"x")
    monkeypatch.setitem(local.dave_settings, "osm_pbf_path", str(pbf))
    area = _area()
    frame = GeoDataFrame({"id": ["1"]}, geometry=[Point(0, 0)], crs="EPSG:4326")
    monkeypatch.setattr(
        local, "_load_disk_cache", lambda cache_dir, categories: {"building": frame}
    )
    monkeypatch.setattr(local, "_status", lambda message: None)

    data, status = local.get_local_osm_data("building", area)

    assert status == "disk_cache"
    assert data.equals(frame)


def test_get_local_osm_data_scans_and_saves(monkeypatch, tmp_path, fake_osmium):
    pbf = tmp_path / "germany.osm.pbf"
    pbf.write_bytes(b"x")
    monkeypatch.setitem(local.dave_settings, "osm_pbf_path", str(pbf))
    area = _area()
    frame = GeoDataFrame({"id": ["1"]}, geometry=[Point(0, 0)], crs="EPSG:4326")
    saved = {}
    monkeypatch.setattr(local, "_load_disk_cache", lambda cache_dir, categories: None)
    monkeypatch.setattr(local, "_scan_pbf", lambda path, area: {"building": frame})
    monkeypatch.setattr(local, "_save_disk_cache", lambda cache_dir, result: saved.update(result))
    monkeypatch.setattr(local, "_status", lambda message: None)

    data, status = local.get_local_osm_data("building", area)

    assert status == "local"
    assert data.equals(frame)
    assert saved == {"building": frame}


def test_get_local_osm_data_missing_category_returns_empty(monkeypatch, tmp_path, fake_osmium):
    pbf = tmp_path / "germany.osm.pbf"
    pbf.write_bytes(b"x")
    monkeypatch.setitem(local.dave_settings, "osm_pbf_path", str(pbf))
    area = _area()
    monkeypatch.setattr(local, "_load_disk_cache", lambda cache_dir, categories: None)
    monkeypatch.setattr(local, "_scan_pbf", lambda path, area: {})
    monkeypatch.setattr(local, "_save_disk_cache", lambda cache_dir, result: None)
    monkeypatch.setattr(local, "_status", lambda message: None)

    data, status = local.get_local_osm_data("building", area)

    assert status == "local"
    assert data.empty


def test_get_local_osm_data_unreadable(monkeypatch, tmp_path, capsys, fake_osmium):
    pbf = tmp_path / "germany.osm.pbf"
    pbf.write_bytes(b"x")
    monkeypatch.setitem(local.dave_settings, "osm_pbf_path", str(pbf))
    area = _area()
    monkeypatch.setattr(local, "_load_disk_cache", lambda cache_dir, categories: None)
    monkeypatch.setattr(local, "_status", lambda message: None)

    def raising_scan(path, area):
        raise RuntimeError("broken pbf")

    monkeypatch.setattr(local, "_scan_pbf", raising_scan)

    assert local.get_local_osm_data("building", area) == (None, "unreadable")
    assert "could not be read" in capsys.readouterr().out


def test_get_local_osm_data_cache_write_failure(monkeypatch, tmp_path, capsys, fake_osmium):
    pbf = tmp_path / "germany.osm.pbf"
    pbf.write_bytes(b"x")
    monkeypatch.setitem(local.dave_settings, "osm_pbf_path", str(pbf))
    area = _area()
    frame = GeoDataFrame({"id": ["1"]}, geometry=[Point(0, 0)], crs="EPSG:4326")
    monkeypatch.setattr(local, "_load_disk_cache", lambda cache_dir, categories: None)
    monkeypatch.setattr(local, "_scan_pbf", lambda path, area: {"building": frame})
    monkeypatch.setattr(local, "_status", lambda message: capsys.readouterr())
    monkeypatch.setattr(
        local, "_save_disk_cache", lambda cache_dir, result: (_ for _ in ()).throw(OSError("x"))
    )

    data, status = local.get_local_osm_data("building", area)

    assert status == "local"
    assert not data.empty


def test_scan_pbf_with_fake_osmium(monkeypatch):
    monkeypatch.setitem(sys.modules, "osmium", _fake_osmium_module())

    result = local._scan_pbf("dummy.osm.pbf", _area())

    assert set(result["building"].id) == {"2"}
    assert set(result["road"].id) == {"1"}
    # way 3 is added through the relation, way 2 is a node member and ignored
    assert set(result["landuse"].id) == {"3"}
    assert result["landuse"].landuse.iloc[0] == "forest"
    assert result["building"].crs.to_string() == local.dave_settings["crs_degree"]


def test_get_local_osm_meta_data(monkeypatch):
    monkeypatch.setattr(local, "get_data_path", lambda *a, **k: __file__)
    monkeypatch.setattr(local, "read_excel", lambda *a, **k: {"Main": DataFrame()})

    assert "Main" in local.get_local_osm_meta_data()
