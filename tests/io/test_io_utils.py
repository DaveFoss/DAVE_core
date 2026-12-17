# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

import json
import types
import zlib
from json import dumps as json_dumps
from json import loads as json_loads

import networkx as nx
import numpy as np
import pytest
from geopandas import GeoDataFrame
from geopandas import GeoSeries
from pandas import DataFrame
from pandas import Index
from pandas import MultiIndex
from pandas import Series
from shapely.geometry import LineString
from shapely.geometry import Point
from shapely.geometry import Polygon
from shapely.geometry import mapping

from dave_core.dave_structure import create_empty_dataset
from dave_core.dave_structure import davestructure
from dave_core.io import io_utils
from dave_core.io.convert_format import change_empty_gpd
from dave_core.io.io_utils import DAVEJSONDecoder
from dave_core.io.io_utils import DAVEJSONEncoder
from dave_core.io.io_utils import JSONSerializableClass
from dave_core.io.io_utils import dave_hook
from dave_core.io.io_utils import decrypt_string
from dave_core.io.io_utils import encrypt_string
from dave_core.io.io_utils import from_json_string
from dave_core.io.io_utils import isinstance_partial
from dave_core.io.io_utils import to_serializable
from dave_core.io.io_utils import with_signature


class DemoSerializable(JSONSerializableClass):
    def __init__(self, value=1, name="demo"):
        self.value = value
        self.name = name


def _roundtrip(obj):
    """Encode with the DAVE encoder and decode with the DAVE decoder."""
    return json_loads(json_dumps(obj, cls=DAVEJSONEncoder), cls=DAVEJSONDecoder)


# --- encryption --------------------------------------------------------------------


def test_encrypt_decrypt_roundtrip():
    pytest.importorskip("cryptography")
    text = "a" * 500
    encrypted = encrypt_string(text, "secret")
    assert encrypted != text
    assert decrypt_string(encrypted, "secret") == text


@pytest.mark.xfail(
    strict=True,
    raises=zlib.error,
    reason="decrypt_string always decompresses, so compress=False is not round-trip safe",
)
def test_encrypt_string_without_compression():
    pytest.importorskip("cryptography")
    encrypted = encrypt_string("hello", "secret", compress=False)
    assert decrypt_string(encrypted, "secret") == "hello"


def test_encrypt_raises_on_missing_package(monkeypatch):
    monkeypatch.setattr(io_utils, "cryptography_INSTALLED", False)
    with pytest.raises(ImportError):
        encrypt_string("text", "secret")


def test_decrypt_raises_on_missing_package(monkeypatch):
    monkeypatch.setattr(io_utils, "hashlib_INSTALLED", False)
    with pytest.raises(ImportError):
        decrypt_string("text", "secret")


# --- helpers -----------------------------------------------------------------------


def test_isinstance_partial_ignores_davestructure():
    assert isinstance_partial(create_empty_dataset(), dict) is False
    assert isinstance_partial({"a": 1}, dict) is True


def test_with_signature_includes_dtype_for_numpy():
    signature = with_signature(np.array([1, 2]), [1, 2], obj_module="numpy", obj_class="array")
    assert signature["_module"] == "numpy"
    assert signature["_class"] == "array"
    assert signature["_object"] == [1, 2]
    assert signature["dtype"] == "int64"


def test_with_signature_defaults_to_object_module_and_class():
    signature = with_signature(Point(0, 0), mapping(Point(0, 0)))
    assert signature["_module"] == "shapely.geometry.point"
    assert signature["_class"] == "Point"


# --- JSONSerializableClass ---------------------------------------------------------


def test_json_serializable_class_roundtrip():
    obj = DemoSerializable(value=42, name="roundtrip")
    restored = DemoSerializable.from_json(obj.to_json())
    assert restored.value == 42
    assert restored.name == "roundtrip"
    assert restored == obj


def test_json_serializable_class_to_dict_handles_functions():
    obj = DemoSerializable()
    obj.callback = lambda: None
    d = obj.to_dict()
    assert d["callback"]["_class"] == "function"
    assert d["callback"]["_object"] == "<lambda>"


def test_json_serializable_class_to_dict_handles_bound_methods():
    obj = DemoSerializable()
    obj.method = types.MethodType(DemoSerializable.to_dict, obj)
    d = obj.to_dict()
    assert d["method"]["_class"] == "method"


def test_json_serializable_class_equality_and_hash():
    first = DemoSerializable(1)
    second = DemoSerializable(1)
    third = DemoSerializable(2)
    assert first == second
    assert first != third
    assert DemoSerializable() != 5
    assert hash(first) == hash(id(first))


def test_json_serializable_class_equals_is_deprecated():
    first = DemoSerializable(1)
    second = DemoSerializable(1)
    with pytest.warns(DeprecationWarning, match="equals"):
        assert first.equals(second) is True


def test_add_to_net_creates_and_updates_entries():
    net = {}
    obj = DemoSerializable()
    index = obj.add_to_net(net, "controller", column="object")
    assert index == 0
    assert net["controller"].at[index, "object"] is obj

    other = DemoSerializable(2)
    other.add_to_net(net, "controller", index=index, column="object", overwrite=True)
    assert net["controller"].at[index, "object"] is other


def test_add_to_net_raises_for_existing_index_without_overwrite():
    net = {}
    obj = DemoSerializable()
    index = obj.add_to_net(net, "controller", column="object")
    with pytest.raises(UserWarning):
        DemoSerializable().add_to_net(net, "controller", index=index, column="object")


def test_add_to_net_with_fill_dict_and_preserved_dtypes():
    net = {}
    obj = DemoSerializable()
    index = obj.add_to_net(
        net,
        "controller",
        column="object",
        fill_dict={"name": "filled", "value": 3},
        preserve_dtypes=True,
    )
    assert net["controller"].at[index, "name"] == "filled"
    assert net["controller"].at[index, "value"] == 3


# --- dave_hook ---------------------------------------------------------------------


def test_dave_hook_returns_plain_dict_unchanged():
    payload = {"a": 1, "b": [2, 3]}
    assert dave_hook(payload) == {"a": 1, "b": [2, 3]}


def test_dave_hook_legacy_state_backwards_compatibility():
    payload = {"_module": "some.module", "_class": "SomeClass", "_state": {"_init": {}, "value": 1}}
    assert dave_hook(payload) == {"value": 1}


def test_dave_hook_does_not_deserialize_pandas_when_disabled():
    payload = {"_module": "pandas.core.frame", "_class": "DataFrame", "_object": "{}"}
    result = dave_hook(payload, deserialize_pandas=False)
    assert isinstance(result, str)
    assert "pandas.core.frame" in result


def test_dave_hook_returns_plain_dict_on_type_error():
    class BrokenRegistry:
        def __init__(self, *args, **kwargs):
            pass

        def from_serializable(self):
            raise TypeError("broken")

    payload = {"_module": "m", "_class": "c", "_object": 1}
    assert dave_hook(payload, registry_class=BrokenRegistry) is payload


def test_dave_hook_reconstructs_tuple():
    payload = with_signature((1, 2), [1, 2], obj_module="builtins", obj_class="tuple")
    assert dave_hook(payload) == (1, 2)


# --- to_serializable ---------------------------------------------------------------


def test_to_serializable_scalar_types():
    assert to_serializable(np.int64(5))["_object"] == 5
    assert to_serializable(np.float64(1.5))["_object"] == 1.5
    assert to_serializable(np.float64("nan"))["_object"] == "nan"
    assert to_serializable(np.bool_(True))["_object"] == "true"
    assert to_serializable(True) == "true"
    assert to_serializable(False) == "false"
    plain = object()
    assert to_serializable(plain) == str(plain)


@pytest.mark.xfail(
    raises=KeyError,
    reason="json_complex unconditionally pops a 'dtype' key that is not present",
)
def test_to_serializable_complex():
    assert to_serializable(complex(1, 2))["_object"] == "(1+2j)"


def test_to_serializable_container_types():
    assert to_serializable(np.array([1, 2]))["_class"] == "array"
    assert to_serializable((1, 2))["_class"] == "tuple"
    assert to_serializable({1, 2})["_class"] == "set"
    assert to_serializable(frozenset({1, 2}))["_class"] == "frozenset"


def test_to_serializable_davestructure():
    signature = to_serializable(create_empty_dataset())
    assert signature["_module"] == "dave_core.dave_structure"
    assert signature["_class"] == "davestructure"
    assert "coordinate_system" in signature["_object"]


def test_to_serializable_serializable_class():
    signature = to_serializable(DemoSerializable(value=7))
    assert signature["_class"] == "DemoSerializable"
    assert isinstance(signature["_object"], str)
    assert "7" in signature["_object"]


def test_to_serializable_json_index():
    signature = to_serializable(Index([1, 2, 3], name="idx"))
    assert signature["_object"] == [1, 2, 3]
    assert signature["_module"] == "pandas"


# --- encoder / decoder roundtrips --------------------------------------------------


def test_roundtrip_series():
    series = Series([1.0, 2.0], index=["a", "b"], name="values")
    restored = _roundtrip(series)
    assert isinstance(restored, Series)
    assert restored.tolist() == [1.0, 2.0]
    assert restored.name == "values"


def test_roundtrip_series_with_multiindex():
    index = MultiIndex.from_tuples([(0, "a"), (1, "b")], names=["first", "second"])
    series = Series([1.0, 2.0], index=index, name="values")
    restored = _roundtrip(series)
    assert isinstance(restored.index, MultiIndex)
    assert restored.index.names == ["first", "second"]


def test_roundtrip_empty_series_with_multiindex_falls_back(caplog):
    index = MultiIndex.from_tuples([], names=["first", "second"])
    series = Series([], index=index, dtype="float64")
    restored = _roundtrip(series)
    assert len(restored) == 0
    assert "Converting index to multiindex failed" in caplog.text


def test_roundtrip_dataframe():
    df = DataFrame({"a": [1, 2], "b": [1.5, 2.5]}, index=[10, 20])
    restored = _roundtrip(df)
    assert isinstance(restored, DataFrame)
    assert restored.index.tolist() == [10, 20]
    assert restored["a"].tolist() == [1, 2]


def test_roundtrip_dataframe_with_named_index_and_columns():
    df = DataFrame({"a": [1]}, index=Index([5], name="row"))
    df.columns.name = "col"
    restored = _roundtrip(df)
    assert restored.index.name == "row"
    assert restored.columns.name == "col"


def test_roundtrip_empty_dataframe_with_multiindex():
    index = MultiIndex.from_tuples([], names=["first", "second"])
    df = DataFrame(columns=["a", "b"], index=index)
    restored = _roundtrip(df)
    assert isinstance(restored.index, MultiIndex)
    assert restored.index.names == ["first", "second"]


def test_roundtrip_dataframe_with_multicolumn():
    columns = MultiIndex.from_tuples([("x", 1), ("y", 2)], names=["c0", "c1"])
    df = DataFrame([[1.0, 2.0]], columns=columns)
    restored = _roundtrip(df)
    assert isinstance(restored.columns, MultiIndex)
    assert restored.columns.names == ["c0", "c1"]


def test_roundtrip_empty_dataframe_with_multicolumn():
    columns = MultiIndex.from_tuples([], names=["c0", "c1"])
    df = DataFrame(columns=columns)
    restored = _roundtrip(df)
    assert isinstance(restored.columns, MultiIndex)
    assert restored.columns.names == ["c0", "c1"]


def test_roundtrip_geodataframe_with_coords_column():
    gdf = GeoDataFrame(
        {
            "name": ["a", "b"],
            "coords": [json.dumps([1, 2]), json.dumps([3, 4])],
            "geometry": [Point(1, 2), Point(3, 4)],
        },
        crs="EPSG:4326",
    )
    restored = _roundtrip(gdf)
    assert isinstance(restored, GeoDataFrame)
    assert restored.crs.to_string() == "EPSG:4326"
    assert restored.geometry.iloc[0].equals(Point(1, 2))
    assert restored["coords"].iloc[0] == [1, 2]


def test_roundtrip_geoseries():
    geoseries = GeoSeries([Point(1, 2), Point(3, 4)], crs="EPSG:4326")
    restored = _roundtrip(geoseries)
    assert isinstance(restored, GeoSeries)
    assert restored.crs.to_string() == "EPSG:4326"
    assert restored.iloc[1].equals(Point(3, 4))


def test_roundtrip_multigraph():
    graph = nx.MultiGraph()
    graph.add_edge(1, 2, key="edge", weight=3.5)
    restored = _roundtrip(graph)
    assert isinstance(restored, nx.MultiGraph)
    assert restored.has_edge(1, 2)
    assert restored.get_edge_data(1, 2)["edge"]["weight"] == 3.5


def test_roundtrip_shapely_geometries():
    for geometry in (Point(1, 2), LineString([(0, 0), (1, 1)]), Polygon([(0, 0), (1, 0), (1, 1)])):
        restored = _roundtrip(geometry)
        assert restored.equals(geometry)


def test_roundtrip_index():
    restored_index = _roundtrip(Index([1, 2, 3]))
    assert restored_index.tolist() == [1, 2, 3]


def test_roundtrip_dataset():
    dataset = change_empty_gpd(create_empty_dataset())
    restored = from_json_string(json_dumps(dataset, cls=DAVEJSONEncoder))
    assert isinstance(restored, davestructure)
    assert restored.dave_version == dataset.dave_version


def test_davestructure_string_backwards_compatibility():
    dataset = change_empty_gpd(create_empty_dataset())
    encoded = json_dumps(dataset, cls=DAVEJSONEncoder)
    payload = json_loads(encoded)
    # old files stored the whole dataset as a string payload
    payload["_object"] = encoded
    restored = dave_hook(payload)
    assert isinstance(restored, davestructure)


def test_function_deserialization():
    payload = {"_module": "dave_core.toolbox", "_class": "function", "_object": "add_dave_name"}
    from dave_core.toolbox import add_dave_name  # noqa: PLC0415

    assert dave_hook(payload) is add_dave_name


def test_function_deserialization_unknown_name_raises():
    payload = {
        "_module": "dave_core.toolbox",
        "_class": "function",
        "_object": "does_not_exist",
    }
    with pytest.raises(UserWarning):
        dave_hook(payload)


def test_method_deserialization_returns_payload(caplog):
    payload = {"_module": "m", "_class": "method", "_object": "some_method"}
    assert dave_hook(payload) == "some_method"
