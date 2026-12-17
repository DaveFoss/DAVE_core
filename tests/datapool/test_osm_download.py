# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

import os
import time
from importlib import import_module

import pytest

download = import_module("dave_core.datapool.osm_download")


@pytest.fixture(autouse=True)
def _reset_session_state():
    download._SESSION_STATE.update({"resolved": False, "path": None})
    yield
    download._SESSION_STATE.update({"resolved": False, "path": None})


def _touch(path, age_days=0):
    path.write_bytes(b"x")
    if age_days:
        # Use the current time as the reference and keep a safety margin:
        # some file systems round timestamps and would otherwise report one
        # day less than requested.
        timestamp = time.time() - age_days * 24 * 3600 - 3600
        os.utime(path, (timestamp, timestamp))


class _Response:
    def __init__(self, chunks=(), headers=None):
        self._chunks = chunks
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def raise_for_status(self):
        return None

    def iter_content(self, chunk_size):
        yield from self._chunks


def test_default_local_path_uses_home():
    path = download._default_local_path()

    assert path.name == download.LOCAL_FILENAME
    assert path.parent.parent.name == ".dave_core"


def test_resolve_target_path_default(monkeypatch):
    monkeypatch.setitem(download.dave_settings, "osm_pbf_path", "")

    assert download._resolve_target_path() == download._default_local_path()


def test_resolve_target_path_configured(monkeypatch, tmp_path):
    target = tmp_path / "custom.osm.pbf"
    monkeypatch.setitem(download.dave_settings, "osm_pbf_path", str(target))

    assert download._resolve_target_path() == target


def test_file_age_days(tmp_path):
    path = tmp_path / "file"
    _touch(path, age_days=3)

    assert download._file_age_days(path) == 3


def test_clear_stale_cache_without_cache(tmp_path, capsys):
    download._clear_stale_cache(tmp_path / "germany.osm.pbf")

    assert "No existing local OSM cache" in capsys.readouterr().out


def test_clear_stale_cache_deletes_entries(tmp_path, capsys):
    pbf = tmp_path / "germany.osm.pbf"
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "entry").write_text("x")

    download._clear_stale_cache(pbf)

    assert not cache.exists()
    assert "Deleting 1 existing local OSM cache" in capsys.readouterr().out


def test_download_to_writes_file(monkeypatch, tmp_path):
    target = tmp_path / "nested" / "germany.osm.pbf"
    monkeypatch.setattr(
        download.requests,
        "get",
        lambda url, **kwargs: _Response(chunks=[b"abc", b"", b"def"]),
    )

    download._download_to(target, "https://example.org/file")

    assert target.read_bytes() == b"abcdef"
    assert not target.with_name(target.name + ".part").exists()


@pytest.mark.parametrize(
    ("answer", "expected"), [("y", True), ("YES", True), ("n", False), ("No", False)]
)
def test_ask_yes_no(monkeypatch, answer, expected):
    monkeypatch.setattr("builtins.input", lambda question: answer)

    assert download._ask_yes_no("question?") is expected


def test_ask_yes_no_invalid_then_valid(monkeypatch, capsys):
    answers = iter(["maybe", "y"])
    monkeypatch.setattr("builtins.input", lambda question: next(answers))

    assert download._ask_yes_no("question?") is True
    assert "is not a valid answer" in capsys.readouterr().out


def test_ask_yes_no_invalid_twice(monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda question: "maybe")

    assert download._ask_yes_no("question?") is False
    assert "No valid response received" in capsys.readouterr().out


def test_ask_yes_no_without_input(monkeypatch):
    def raising_input(question):
        raise EOFError

    monkeypatch.setattr("builtins.input", raising_input)

    assert download._ask_yes_no("question?") is False


def test_download_basic_data_returns_previous_decision(monkeypatch):
    download._SESSION_STATE.update({"resolved": True, "path": "cached"})

    assert download.download_basic_data() == "cached"


def test_download_basic_data_force_without_file(monkeypatch, tmp_path, capsys):
    target = tmp_path / "germany.osm.pbf"
    monkeypatch.setitem(download.dave_settings, "osm_pbf_path", str(target))
    downloaded = []
    monkeypatch.setattr(download, "_download_to", lambda path, url: downloaded.append(path))

    result = download.download_basic_data(force=True)

    assert result == str(target)
    assert downloaded == [target]
    assert "downloading now" in capsys.readouterr().out


def test_download_basic_data_force_replaces_file(monkeypatch, tmp_path):
    target = tmp_path / "germany.osm.pbf"
    _touch(target)
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setitem(download.dave_settings, "osm_pbf_path", str(target))
    monkeypatch.setattr(download, "_download_to", lambda path, url: None)

    result = download.download_basic_data(force=True)

    assert result == str(target)
    assert not cache.exists()


def test_download_basic_data_uses_fresh_file(monkeypatch, tmp_path, capsys):
    target = tmp_path / "germany.osm.pbf"
    _touch(target)
    monkeypatch.setitem(download.dave_settings, "osm_pbf_path", str(target))
    monkeypatch.setattr(download, "_download_to", lambda path, url: pytest.fail("download"))

    result = download.download_basic_data()

    assert result == str(target)
    assert "no download needed" in capsys.readouterr().out


def test_download_basic_data_stale_file_user_agrees(monkeypatch, tmp_path):
    target = tmp_path / "germany.osm.pbf"
    _touch(target, age_days=400)
    monkeypatch.setitem(download.dave_settings, "osm_pbf_path", str(target))
    monkeypatch.setattr(download, "_ask_yes_no", lambda question: True)
    downloaded = []
    monkeypatch.setattr(download, "_download_to", lambda path, url: downloaded.append(path))

    result = download.download_basic_data(max_age_days=10)

    assert result == str(target)
    assert downloaded == [target]


def test_download_basic_data_stale_file_user_declines(monkeypatch, tmp_path, capsys):
    target = tmp_path / "germany.osm.pbf"
    _touch(target, age_days=400)
    monkeypatch.setitem(download.dave_settings, "osm_pbf_path", str(target))
    monkeypatch.setattr(download, "_ask_yes_no", lambda question: False)

    result = download.download_basic_data(max_age_days=10)

    assert result == str(target)
    assert "Permission to download was not given" in capsys.readouterr().out


def test_download_basic_data_missing_file_user_agrees(monkeypatch, tmp_path, capsys):
    target = tmp_path / "germany.osm.pbf"
    monkeypatch.setitem(download.dave_settings, "osm_pbf_path", str(target))
    monkeypatch.setattr(download, "_ask_yes_no", lambda question: True)
    monkeypatch.setattr(download, "_download_to", lambda path, url: path.write_bytes(b"x"))

    result = download.download_basic_data()

    assert result == str(target)
    assert target.is_file()
    assert "the file is being downloaded now" in capsys.readouterr().out


def test_download_basic_data_missing_file_user_declines(monkeypatch, tmp_path, capsys):
    target = tmp_path / "germany.osm.pbf"
    monkeypatch.setitem(download.dave_settings, "osm_pbf_path", str(target))
    monkeypatch.setitem(download.dave_settings, "osm_use_local_pbf", True)
    monkeypatch.setattr(download, "_ask_yes_no", lambda question: False)

    result = download.download_basic_data()

    assert result is None
    assert download.dave_settings["osm_use_local_pbf"] is False
    assert "will fall back to the OSM server" in capsys.readouterr().out


def test_download_basic_data_prints_default_location(monkeypatch, tmp_path, capsys):
    monkeypatch.setitem(download.dave_settings, "osm_pbf_path", "")
    monkeypatch.setattr(download, "_resolve_target_path", lambda: tmp_path / "germany.osm.pbf")
    monkeypatch.setattr(download, "_ask_yes_no", lambda question: False)

    download.download_basic_data()

    assert "No DAVE_OSM_PBF_PATH configured" in capsys.readouterr().out
