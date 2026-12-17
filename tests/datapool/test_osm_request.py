# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module
from urllib.error import HTTPError

import pytest
from pandas import DataFrame
from shapely.geometry import Point
from shapely.geometry import Polygon

osm_request = import_module("dave_core.datapool.osm_request")

OSM_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6">
  <node id="1" lat="51.0" lon="9.0" timestamp="2024-01-01T00:00:00Z">
    <tag k="highway" v="crossing"/>
    <tag k="source" v="survey"/>
  </node>
  <node id="2" lat="51.01" lon="9.01">
    <tag k="name" v="node two"/>
  </node>
  <node id="3" lat="51.02" lon="9.02"/>
  <way id="10">
    <nd ref="1"/>
    <nd ref="2"/>
    <tag k="highway" v="residential"/>
    <tag k="created_by" v="JOSM"/>
  </way>
  <way id="11">
    <nd ref="2"/>
    <nd ref="1"/>
    <tag k="landuse" v="residential"/>
  </way>
  <relation id="20">
    <member type="way" ref="10" role="outer"/>
    <tag k="landuse" v="forest"/>
  </relation>
</osm>
"""


class _UrlOpen:
    def __init__(self, content=OSM_XML, code=200):
        self.content = content
        self.code = code

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.content

    def getcode(self):
        return self.code


def test_ping_server_success(monkeypatch):
    monkeypatch.setattr(osm_request.requests, "post", lambda *a, **k: None)

    assert osm_request.ping_server("https://example.org") >= 0


def test_ping_server_failure(monkeypatch):
    def raising_post(*args, **kwargs):
        raise OSError("no network")

    monkeypatch.setattr(osm_request.requests, "post", raising_post)

    assert osm_request.ping_server("https://example.org") == float("inf")


def test_sort_servers_by_latency(monkeypatch):
    latencies = {"slow": 5.0, "fast": 1.0, "unreachable": float("inf")}
    monkeypatch.setattr(osm_request, "ping_server", lambda server: latencies[server])
    monkeypatch.setitem(osm_request.dave_settings, "osm_server", list(latencies))

    assert osm_request.sort_servers_by_latency() == ["fast", "slow"]


def test_build_url_with_bbox_and_tags():
    area = Polygon([(9.0, 51.0), (9.1, 51.0), (9.1, 51.1), (9.0, 51.1)])

    url = osm_request._build_url(
        "https://server", "way", bbox=area, recurse="down", tags=["highway", "name"]
    )

    assert url.startswith("https://server?")
    assert "way" in url
    assert "highway" in url


def test_build_url_defaults():
    url = osm_request._build_url("https://server", "node")

    assert url.startswith("https://server?")
    assert "meta" not in url


def test_build_url_meta_and_single_tag():
    url = osm_request._build_url("https://server", "node", tags="highway", meta=True)

    assert "meta" in url


def test_build_url_invalid_recurse_raises():
    with pytest.raises(ValueError, match="Unrecognized recurse"):
        osm_request._build_url("https://server", "node", recurse="sideways")


def test_read_osm_rendered():
    data = osm_request.read_osm(OSM_XML)

    assert "geometry" in data.columns
    assert data.crs.to_string() == osm_request.dave_settings["crs_degree"]
    ways = data[data.geom_type == "LineString"]
    assert len(ways) == 2
    way_10 = ways[ways.id == "10"].iloc[0]
    assert way_10.landuse == "forest"
    way_11 = ways[ways.id == "11"].iloc[0]
    assert way_11.landuse == "residential"


def test_read_osm_raw_returns_namedtuple():
    data = osm_request.read_osm(OSM_XML, render=False)

    assert data.nodes.shape[0] == 3
    assert "source" not in data.nodes.columns
    assert data.waynodes.shape[0] == 4
    assert data.relmembers.shape[0] == 1


def test_read_nodes_timestamp_conversion():
    doc = osm_request.fromstring(OSM_XML)

    nodes = osm_request.read_nodes(doc)

    assert nodes.timestamp.dtype.kind == "M"
    assert nodes.loc[nodes.id == "1", "highway"].iloc[0] == "crossing"
    assert "source" not in nodes.columns


def test_read_ways_and_relations():
    doc = osm_request.fromstring(OSM_XML)

    waynodes, waytags = osm_request.read_ways(doc)
    relmembers, reltags = osm_request.read_relations(doc)

    assert set(waytags.id) == {"10", "11"}
    assert set(waynodes.id) == {"10", "11"}
    assert relmembers.iloc[0]["ref"] == "10"
    assert reltags.iloc[0]["landuse"] == "forest"


def test_render_nodes_drop_untagged():
    doc = osm_request.fromstring(OSM_XML)
    nodes = osm_request.read_nodes(doc)

    rendered = osm_request.render_nodes(nodes, drop_untagged=True)

    assert len(rendered) == 2
    assert rendered.geometry.iloc[0].geom_type == "Point"


def test_render_nodes_keep_untagged():
    doc = osm_request.fromstring(OSM_XML)
    nodes = osm_request.read_nodes(doc)

    rendered = osm_request.render_nodes(nodes, drop_untagged=False)

    assert len(rendered) == 3


def test_render_ways_without_waynodes_returns_none():
    assert osm_request.render_ways(DataFrame(), None, DataFrame()) is None


def test_render_to_gdf_without_ways_returns_nodes():
    data = osm_request.read_osm(
        b'<osm><node id="1" lat="1" lon="2"><tag k="name" v="n"/></node></osm>',
        render=False,
    )

    result = osm_request.render_to_gdf(data)

    assert len(result) == 1
    assert result.geometry.iloc[0] == Point(2.0, 1.0)


def test_query_osm_raw(monkeypatch):
    monkeypatch.setattr(osm_request, "urlopen", lambda url: _UrlOpen())
    monkeypatch.setattr(osm_request, "get_data_path", lambda *a, **k: __file__)
    monkeypatch.setattr(osm_request, "read_excel", lambda *a, **k: {"Main": DataFrame()})

    content, meta = osm_request.query_osm("way", raw=True)

    assert content == OSM_XML
    assert "Main" in meta


def test_query_osm_renders(monkeypatch):
    monkeypatch.setattr(osm_request, "urlopen", lambda url: _UrlOpen())
    monkeypatch.setattr(osm_request, "get_data_path", lambda *a, **k: __file__)
    monkeypatch.setattr(osm_request, "read_excel", lambda *a, **k: {})
    monkeypatch.setattr(osm_request, "read_osm", lambda content, **kwargs: "rendered")

    assert osm_request.query_osm("way") == ("rendered", {})


def test_query_osm_retries_failed_servers(monkeypatch):
    responses = iter(
        [
            HTTPError("url", 500, "error", {}, None),
            HTTPError("url", 500, "error", {}, None),
            _UrlOpen(),
        ]
    )

    def fake_urlopen(url):
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setitem(osm_request.dave_settings, "osm_server", ["https://a", "https://b"])
    monkeypatch.setattr(osm_request, "urlopen", fake_urlopen)
    monkeypatch.setattr(osm_request, "sleep", lambda seconds: None)
    monkeypatch.setattr(osm_request, "get_data_path", lambda *a, **k: __file__)
    monkeypatch.setattr(osm_request, "read_excel", lambda *a, **k: {})
    monkeypatch.setattr(osm_request, "read_osm", lambda content, **kwargs: "rendered")

    assert osm_request.query_osm("way") == ("rendered", {})


def test_osm_request_uses_local_data(monkeypatch):
    local = DataFrame({"a": [1]})
    monkeypatch.setattr(osm_request, "get_local_osm_data", lambda data_type, area: (local, "local"))
    monkeypatch.setattr(osm_request, "get_local_osm_meta_data", lambda: {"Main": local})

    data, meta = osm_request.osm_request("building", Polygon())

    assert data.equals(local)
    assert "Main" in meta


def test_osm_request_falls_back_to_overpass(monkeypatch, capsys):
    calls = []

    def fake_get_local(data_type, area):
        return None, "missing"

    def fake_query(osm_type, area, recurse, tags):
        calls.append((osm_type, recurse, tags))
        return DataFrame({"id": [osm_type]}), {"Main": DataFrame()}

    monkeypatch.setattr(osm_request, "get_local_osm_data", fake_get_local)
    monkeypatch.setattr(osm_request, "query_osm", fake_query)

    data, _meta = osm_request.osm_request("road", Polygon())

    assert calls == [("way", "down", "highway")]
    assert len(data) == 1
    assert "OSM data locally not found" in capsys.readouterr().out


def test_osm_request_disabled_message(monkeypatch, capsys):
    monkeypatch.setattr(
        osm_request, "get_local_osm_data", lambda data_type, area: (None, "disabled")
    )
    monkeypatch.setattr(
        osm_request, "query_osm", lambda *a, **k: (DataFrame({"a": [1]}), {"Main": DataFrame()})
    )

    osm_request.osm_request("building", Polygon())

    assert "disabled via settings" in capsys.readouterr().out


def test_osm_request_without_osm_types_raises(monkeypatch):
    monkeypatch.setattr(
        osm_request, "get_local_osm_data", lambda data_type, area: (None, "missing")
    )
    monkeypatch.setitem(
        osm_request.dave_settings["osm_tags"], "empty_category", ("x", True, [], ["id"])
    )

    with pytest.raises(RuntimeError, match="did not query any osm_type"):
        osm_request.osm_request("empty_category", Polygon())


def test_osm_request_non_list_tags_branch(monkeypatch):
    calls = []

    def fake_query(osm_type, area, recurse, tags):
        calls.append(tags)
        return DataFrame({"id": [1]}), {"Main": DataFrame()}

    monkeypatch.setattr(
        osm_request, "get_local_osm_data", lambda data_type, area: (None, "missing")
    )
    monkeypatch.setattr(osm_request, "query_osm", fake_query)
    monkeypatch.setitem(
        osm_request.dave_settings["osm_tags"], "single_tag", ("custom", True, ["node"], ["id"])
    )

    osm_request.osm_request("single_tag", Polygon())

    assert calls == ["custom"]
