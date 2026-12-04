# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module
from pickle import dump

from pandas import DataFrame
from shapely.geometry import MultiLineString
from shapely.geometry import Point
from shapely.wkb import dumps

oep_request = import_module("dave_core.datapool.oep_request")


class _Response:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _meta_payload():
    return {
        "title": "title",
        "description": "description",
        "resources": [
            {
                "spatial": "spatial",
                "sources": [{"name": "source"}],
                "schema": {"fields": [{"name": "field"}]},
            }
        ],
        "metaMetadata": {"metadataLicense": {"name": "license"}, "metadataVersion": "1.0"},
    }


def test_request_to_df_success():
    result = oep_request.request_to_df(_Response(200, [{"a": 1}]))

    assert result.to_dict("list") == {"a": [1]}


def test_request_to_df_invalid_json_returns_empty():
    result = oep_request.request_to_df(_Response(200, ValueError("bad json")))

    assert result.empty


def test_request_to_df_failed_status_returns_empty():
    result = oep_request.request_to_df(_Response(500, [{"a": 1}]))

    assert result.empty


def test_data_request_builds_url_and_returns_responses(monkeypatch):
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        return _Response(200, [])

    monkeypatch.setattr(oep_request, "get", fake_get)

    request, meta_request = oep_request.data_request("schema", "table", "a=1")

    assert "where=a=1" in calls[0]
    assert calls[1].endswith("/meta/")
    assert request.status_code == 200
    assert isinstance(meta_request, _Response)


def test_data_request_retries_after_request_exception(monkeypatch):
    calls = []
    responses = [_Response(200, [])]

    def fake_get(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            raise oep_request.RequestException("boom")
        return responses[0]

    slept = []
    monkeypatch.setattr(oep_request, "get", fake_get)
    monkeypatch.setattr(oep_request, "sleep", lambda seconds: slept.append(seconds))

    oep_request.data_request("schema", "table", None)

    assert slept == [oep_request.dave_settings["osm_time_delay"]]
    assert len(calls) == 3


def test_data_request_without_where(monkeypatch):
    urls = []

    def fake_get(url, **kwargs):
        urls.append(url)
        return _Response(200, [])

    monkeypatch.setattr(oep_request, "get", fake_get)

    oep_request.data_request("schema", "table", None)

    assert urls[0].endswith("/rows/")
    assert "where=" not in urls[0]


def test_oep_request_uses_cached_geojson(monkeypatch, tmp_path):
    (tmp_path / "table.geojson").write_text("{}")
    with (tmp_path / "table_meta.pkl").open("wb") as file:
        dump({"Main": DataFrame()}, file)
    monkeypatch.setattr(oep_request, "get_data_path", lambda *a, **k: str(tmp_path / a[0]))
    monkeypatch.setattr(oep_request, "read_file", lambda path: DataFrame({"a": [1]}))

    data, meta = oep_request.oep_request("table")

    assert len(data) == 1
    assert "Main" in meta


def test_oep_request_uses_cached_json_for_renewables(monkeypatch, tmp_path):
    (tmp_path / "ego_renewable_powerplant.json").write_text("[]")
    with (tmp_path / "ego_renewable_powerplant_meta.pkl").open("wb") as file:
        dump({}, file)
    monkeypatch.setattr(oep_request, "get_data_path", lambda *a, **k: str(tmp_path / a[0]))
    monkeypatch.setattr(oep_request, "read_json", lambda path: DataFrame({"a": [1]}))

    data, meta = oep_request.oep_request("ego_renewable_powerplant")

    assert len(data) == 1
    assert meta == {}


def _fake_data_request(geometry_hex, table):
    def fake_data_request(schema, table_arg, where):
        payload = {"geom": [geometry_hex], "value": [1]}
        return _Response(200, payload), _Response(200, _meta_payload())

    return fake_data_request


def test_oep_request_downloads_geodataframe_and_saves(monkeypatch, tmp_path):
    point_hex = dumps(Point(9.0, 51.0), hex=True)
    monkeypatch.setattr(oep_request, "get_data_path", lambda *a, **k: str(tmp_path / a[0]))
    monkeypatch.setattr(oep_request, "data_request", _fake_data_request(point_hex, "ego_pf_hv_bus"))

    data, meta = oep_request.oep_request("ego_pf_hv_bus")

    assert data.crs.to_string() == oep_request.dave_settings["crs_main"]
    assert (tmp_path / "ego_pf_hv_bus.geojson").is_file()
    assert (tmp_path / "ego_pf_hv_bus_meta.pkl").is_file()
    assert "Main" in meta


def test_oep_request_transformer_geometry_is_reduced_to_point(monkeypatch, tmp_path):
    multi_line = MultiLineString([[(9.0, 51.0), (9.1, 51.1)]])
    geometry_hex = dumps(multi_line, hex=True)
    monkeypatch.setattr(oep_request, "get_data_path", lambda *a, **k: str(tmp_path / a[0]))
    monkeypatch.setattr(
        oep_request,
        "data_request",
        _fake_data_request(geometry_hex, "ego_pf_hv_transformer"),
    )

    data, _ = oep_request.oep_request("ego_pf_hv_transformer")

    assert data.geometry.iloc[0].geom_type == "Point"


def test_oep_request_mvlv_substation_uses_main_crs(monkeypatch, tmp_path):
    point_hex = dumps(Point(4500000.0, 3200000.0), hex=True)
    monkeypatch.setattr(oep_request, "get_data_path", lambda *a, **k: str(tmp_path / a[0]))
    monkeypatch.setattr(
        oep_request,
        "data_request",
        _fake_data_request(point_hex, "ego_dp_mvlv_substation"),
    )

    data, _ = oep_request.oep_request("ego_dp_mvlv_substation")

    assert data.crs.to_string() == oep_request.dave_settings["crs_main"]


def test_oep_request_saves_plain_dataframe(monkeypatch, tmp_path):
    def fake_data_request(schema, table, where):
        return _Response(200, {"value": [1]}), _Response(500, {})

    monkeypatch.setattr(oep_request, "get_data_path", lambda *a, **k: str(tmp_path / a[0]))
    monkeypatch.setattr(oep_request, "data_request", fake_data_request)

    data, meta = oep_request.oep_request("ego_renewable_powerplant")

    assert isinstance(data, DataFrame)
    assert not data.empty
    assert (tmp_path / "ego_renewable_powerplant.json").is_file()
    assert meta == {}


def test_oep_request_does_not_cache_filtered_requests(monkeypatch, tmp_path):
    point_hex = dumps(Point(9.0, 51.0), hex=True)
    monkeypatch.setattr(oep_request, "get_data_path", lambda *a, **k: str(tmp_path / a[0]))
    monkeypatch.setattr(oep_request, "data_request", _fake_data_request(point_hex, "ego_pf_hv_bus"))

    oep_request.oep_request("ego_pf_hv_bus", where="version=v1")

    assert not (tmp_path / "ego_pf_hv_bus.geojson").exists()


def test_oep_request_schema_and_geometry_defaults(monkeypatch, tmp_path):
    captured = {}

    def fake_data_request(schema, table, where):
        captured["schema"] = schema
        captured["where"] = where
        return _Response(200, {"polygon": [dumps(Point(9.0, 51.0), hex=True)]}), _Response(
            200, _meta_payload()
        )

    monkeypatch.setattr(oep_request, "get_data_path", lambda *a, **k: str(tmp_path / a[0]))
    monkeypatch.setattr(oep_request, "data_request", fake_data_request)

    oep_request.oep_request("ego_dp_hvmv_substation")

    assert captured["schema"] == "grid"
    assert captured["where"] == "version=v0.4.5"
