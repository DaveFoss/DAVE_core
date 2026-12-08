# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

"""Shared fixtures for the DAVE_core test-suite.

The suite is designed to be fast and fully offline so that it can run in the
GitLab/GitHub CI pipeline on every push.
"""

import copy
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pytest
from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely.geometry import LineString
from shapely.geometry import Point
from shapely.geometry import Polygon

from dave_core.dave_structure import create_empty_dataset
from dave_core.settings import dave_settings

TEST_DIR = Path(__file__).resolve().parent
DATASET_PATH = TEST_DIR / "dave_dataset.json"


@pytest.fixture(scope="session", autouse=True)
def _restrict_dask_workers():
    """Keep dask from spawning one partition per CPU core during the tests."""
    original = dave_settings.get("cpu_number")
    dave_settings["cpu_number"] = 2
    yield
    if original is not None:
        dave_settings["cpu_number"] = original


@pytest.fixture(autouse=True)
def _close_figures():
    """Make sure plotting tests never leak open matplotlib figures."""
    yield
    plt.close("all")


@pytest.fixture
def empty_dataset():
    """A freshly created, fully empty DAVE dataset."""
    return create_empty_dataset()


@pytest.fixture(scope="session")
def _example_dataset_raw():
    from dave_core.io.file_io import from_json  # noqa: PLC0415

    if not DATASET_PATH.exists():  # pragma: no cover - safety net
        pytest.skip(f"Example dataset {DATASET_PATH} is not available")
    return from_json(DATASET_PATH)


@pytest.fixture
def example_dataset(_example_dataset_raw):
    """A mutable copy of the realistic example dataset shipped with the repo."""
    return copy.deepcopy(_example_dataset_raw)


@pytest.fixture
def small_power_dataset(_example_dataset_raw):
    """A tiny subset of the example dataset for fast converter integration tests."""
    data = copy.deepcopy(_example_dataset_raw)
    for accessor, keys in (
        (data.lv_data, ("lv_nodes", "lv_lines")),
        (data.mv_data, ("mv_nodes", "mv_lines")),
    ):
        for key in keys:
            table = accessor[key]
            if not table.empty:
                accessor[key] = table.iloc[:20].copy()
    return data


# --- synthetic geodata factories -------------------------------------------------


@pytest.fixture
def make_point():
    def _make_point(x=0.0, y=0.0):
        return Point(x, y)

    return _make_point


@pytest.fixture
def make_nodes():
    """Factory for a tiny GeoDataFrame of point nodes (EPSG:3035)."""

    def _make_nodes(n=2, dave_name="node", crs="EPSG:3035", **extra):
        data = {"dave_name": [f"{dave_name}_{i}" for i in range(n)]}
        data.update(extra)
        return GeoDataFrame(
            data,
            geometry=[Point(1000.0 * i, 0.0) for i in range(n)],
            crs=crs,
        )

    return _make_nodes


@pytest.fixture
def make_lines():
    """Factory for a tiny GeoDataFrame of line edges (EPSG:3035)."""

    def _make_lines(n=1, crs="EPSG:3035", **extra):
        data = {
            "from_bus": list(range(n)),
            "to_bus": list(range(1, n + 1)),
        }
        data.update(extra)
        return GeoDataFrame(
            data,
            geometry=[LineString([(1000.0 * i, 0.0), (1000.0 * (i + 1), 0.0)]) for i in range(n)],
            crs=crs,
        )

    return _make_lines


@pytest.fixture
def make_area():
    """Factory for a small square target area GeoDataFrame (EPSG:3035)."""

    def _make_area(size=10_000.0, crs="EPSG:3035", name="area"):
        return GeoDataFrame(
            {"name": [name]},
            geometry=[Polygon([(0, 0), (size, 0), (size, size), (0, size)])],
            crs=crs,
        )

    return _make_area


@pytest.fixture
def make_buildings():
    """Factory for a tiny GeoDataFrame of building footprints (EPSG:3035)."""

    def _make_buildings(n=2, crs="EPSG:3035", **extra):
        data = {"dave_name": [f"building_{i}" for i in range(n)]}
        data.update(extra)
        return GeoDataFrame(
            data,
            geometry=[
                Polygon(
                    [
                        (100.0 * i, 100.0),
                        (100.0 * i + 50, 100.0),
                        (100.0 * i + 50, 150.0),
                        (100.0 * i, 150.0),
                    ]
                )
                for i in range(n)
            ],
            crs=crs,
        )

    return _make_buildings


@pytest.fixture
def make_landuse():
    """Factory for a tiny GeoDataFrame of landuse polygons (EPSG:3035)."""

    def _make_landuse(n=1, crs="EPSG:3035", **extra):
        data = {"landuse": ["residential"] * n}
        data.update(extra)
        return GeoDataFrame(
            data,
            geometry=[
                Polygon(
                    [
                        (500.0 * i, 0),
                        (500.0 * i + 400, 0),
                        (500.0 * i + 400, 400),
                        (500.0 * i, 400),
                    ]
                )
                for i in range(n)
            ],
            crs=crs,
        )

    return _make_landuse


@pytest.fixture
def make_table():
    """Factory for a plain DataFrame with a couple of rows."""

    def _make_table(n=2, **extra):
        data = {"value": list(range(n))}
        data.update(extra)
        return DataFrame(data)

    return _make_table
