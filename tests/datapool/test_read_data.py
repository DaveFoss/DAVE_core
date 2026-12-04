# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

import pytest
from pandas import DataFrame
from shapely.geometry import Point
from shapely.wkb import dumps

read_data = import_module("dave_core.datapool.read_data")


class _FakeHDFStore:
    def __init__(self, mapping):
        self.mapping = mapping
        self.closed = False

    def get(self, key):
        return self.mapping[key]

    def close(self):
        self.closed = True


def _patch_file_lookup(monkeypatch):
    """Pretend every datapool file already exists locally."""
    monkeypatch.setattr(read_data, "get_data_path", lambda *args, **kwargs: __file__)
    monkeypatch.setattr(read_data, "download_data", lambda filename: pytest.fail("download"))


def _wkb_geometry():
    return dumps(Point(9.0, 51.0), hex=False)


def test_download_data_success(monkeypatch, tmp_path):
    class _Response:
        ok = True
        status_code = 200

        def iter_content(self, chunk_size):
            yield b"abcd"
            yield b""
            yield b"efgh"

    monkeypatch.setattr(read_data, "get_data_path", lambda *args, **kwargs: str(tmp_path))
    monkeypatch.setattr(read_data.requests, "get", lambda *args, **kwargs: _Response())

    read_data.download_data("some_file.h5")

    assert (tmp_path / "some_file.h5").read_bytes() == b"abcdefgh"


def test_download_data_failure(monkeypatch, tmp_path, capsys):
    class _Response:
        ok = False
        status_code = 404
        text = "not found"

    monkeypatch.setattr(read_data, "get_data_path", lambda *args, **kwargs: str(tmp_path))
    monkeypatch.setattr(read_data.requests, "get", lambda *args, **kwargs: _Response())

    read_data.download_data("some_file.h5")

    assert not (tmp_path / "some_file.h5").exists()
    assert "Download failed" in capsys.readouterr().out


def test_read_postal(monkeypatch):
    _patch_file_lookup(monkeypatch)
    raw = DataFrame({"name": ["city"], "geometry": [_wkb_geometry()]})
    monkeypatch.setattr(read_data, "read_hdf", lambda path: raw.copy())
    monkeypatch.setattr(read_data, "read_excel", lambda *a, **k: {"Main": DataFrame()})

    postal, meta = read_data.read_postal()

    assert postal.crs == read_data.dave_settings["crs_main"]
    assert len(postal) == 1
    assert "Main" in meta


def test_read_federal_states(monkeypatch):
    _patch_file_lookup(monkeypatch)
    raw = DataFrame({"name": ["state"], "geometry": [_wkb_geometry()]})
    monkeypatch.setattr(read_data, "read_hdf", lambda path: raw.copy())
    monkeypatch.setattr(read_data, "read_excel", lambda *a, **k: {"Main": DataFrame()})

    states, meta = read_data.read_federal_states()

    assert states.crs == read_data.dave_settings["crs_main"]
    assert "Main" in meta


@pytest.mark.parametrize("year", ["2013", "2016", "2021"])
def test_read_nuts_regions_years(monkeypatch, year):
    _patch_file_lookup(monkeypatch)
    keys = []

    def fake_read_hdf(path, key=None):
        keys.append(key)
        return DataFrame({"name": ["nuts"], "geometry": [_wkb_geometry()]})

    monkeypatch.setattr(read_data, "read_hdf", fake_read_hdf)
    monkeypatch.setattr(read_data, "read_excel", lambda *a, **k: {"Main": DataFrame()})

    nuts, _ = read_data.read_nuts_regions(year)

    assert keys == [f"/nuts_{year}"]
    assert nuts.crs == read_data.dave_settings["crs_main"]


def test_read_household_consumption(monkeypatch):
    _patch_file_lookup(monkeypatch)
    store = _FakeHDFStore(
        {
            "/household_consumptions": DataFrame({"a": [1]}),
            "/household_sizes": DataFrame({"b": [2]}),
        }
    )
    monkeypatch.setattr(read_data, "HDFStore", lambda path: store)
    monkeypatch.setattr(read_data, "read_excel", lambda *a, **k: {"Main": DataFrame()})

    consumption, meta = read_data.read_household_consumption()

    assert set(consumption) == {"household_consumptions", "household_sizes"}
    assert store.closed
    assert "Main" in meta


def test_read_scigridgas_iggielgn(monkeypatch):
    _patch_file_lookup(monkeypatch)
    point_frame = DataFrame({"long": [9.0], "lat": [51.0]})
    pipe_segments = DataFrame({"long": ["[9.0, 9.1]"], "lat": ["[51.0, 51.1]"]})
    store = _FakeHDFStore(
        {
            "/scigridgas_iggielgn_border_points": point_frame,
            "/scigridgas_iggielgn_compressors": point_frame,
            "/scigridgas_iggielgn_consumers": point_frame,
            "/scigridgas_iggielgn_lngs": point_frame,
            "/scigridgas_iggielgn_nodes": point_frame,
            "/scigridgas_iggielgn_pipe_segments": pipe_segments,
            "/scigridgas_iggielgn_productions": point_frame,
            "/scigridgas_iggielgn_storages": point_frame,
        }
    )
    monkeypatch.setattr(read_data, "HDFStore", lambda path: store)
    monkeypatch.setattr(read_data, "read_excel", lambda *a, **k: {"Main": DataFrame()})

    data, meta = read_data.read_scigridgas_iggielgn()

    assert set(data) == {
        "border_points",
        "compressors",
        "consumers",
        "lngs",
        "nodes",
        "pipe_segments",
        "productions",
        "storages",
    }
    assert data["nodes"].crs == read_data.dave_settings["crs_main"]
    assert data["pipe_segments"].geometry.iloc[0].geom_type == "LineString"
    assert store.closed
    assert "Main" in meta


def test_read_gaslib_real_data():
    data, meta = read_data.read_gaslib()

    assert "nodes" in data
    assert "connections" in data
    assert meta is not None
