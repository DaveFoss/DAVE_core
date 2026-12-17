# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from importlib import import_module

import pytest
from geopandas import GeoDataFrame
from pandas import DataFrame
from shapely.geometry import Point

from dave_core.dave_structure import create_empty_dataset

power_plants = import_module("dave_core.components.power_plants")


class _Bar:
    def __init__(self):
        self.updates = []
        self.closed = False

    def update(self, value):
        self.updates.append(value)

    def close(self):
        self.closed = True


def _dataset():
    return create_empty_dataset()


def _seed_nodes_and_transformers(dataset):
    for name, level in [
        ("ehv_data.ehv_nodes", 1),
        ("hv_data.hv_nodes", 3),
        ("mv_data.mv_nodes", 5),
        ("lv_data.lv_nodes", 7),
    ]:
        section, attr = name.split(".")
        setattr(
            getattr(dataset, section),
            attr,
            GeoDataFrame(
                {
                    "dave_name": [f"node_{level}_0"],
                    "voltage_level": [level],
                    "voltage_kv": [110.0],
                },
                geometry=[Point(0, 0)],
                crs="EPSG:3035",
            ),
        )
    for name in ["ehv_ehv", "ehv_hv", "hv_mv", "mv_lv"]:
        setattr(
            dataset.components_power.transformers,
            name,
            GeoDataFrame(
                {"dave_name": [f"{name}_0"], "bus_lv": [f"{name}_bus"]},
                geometry=[Point(0, 0)],
                crs="EPSG:3035",
            ),
        )


def _patch_sjoin(monkeypatch, output):
    monkeypatch.setattr(power_plants, "sjoin", lambda *args, **kwargs: output.copy())
    monkeypatch.setattr(
        power_plants,
        "voronoi",
        lambda nodes: GeoDataFrame({"dave_name": ["x"]}, geometry=[Point(0, 0)]),
    )


def _sjoin_output(plants, voltage_level=None):
    output = plants.copy()
    output["dave_name"] = "trafo_0"
    output["centroid"] = Point(0, 0)
    output["index_right"] = 0
    if voltage_level is not None:
        output["voltage_level"] = voltage_level
    return output


def test_change_voltage_ren():
    assert power_plants.change_voltage_ren(DataFrame({"voltage_level": ["N7"]}).iloc[0]) == 7
    assert (
        power_plants.change_voltage_ren(
            DataFrame({"voltage_level": [None], "electrical_capacity_kw": [25]}).iloc[0]
        )
        == 7
    )
    assert (
        power_plants.change_voltage_ren(
            DataFrame({"voltage_level": [None], "electrical_capacity_kw": [500]}).iloc[0]
        )
        == 5
    )


@pytest.mark.parametrize(
    ("voltage", "expected"),
    [
        (None, "None"),
        ("HS", "110"),
        ("10 und 110", "110"),
        ("110/6", "110"),
        ("MS", "20"),
        ("MSP", "20"),
        ("10kV, 25kV", "20"),
        ("Mai 25", "20"),
        ("220 / 110 / 10", "220"),
        ("30 auf 6", "30"),
        ("6\n20", "Werknetz"),
        ("380", "380"),
    ],
)
def test_change_voltage_con(voltage, expected):
    assert power_plants.change_voltage_con(DataFrame({"voltage": [voltage]}).iloc[0]) == expected


@pytest.mark.parametrize(
    ("voltage", "expected"),
    [
        ("HS", 3),
        ("HS/MS", 4),
        ("MS", 5),
        ("380", 1),
        ("110", 3),
        ("20", 5),
        ("0", 7),
    ],
)
def test_add_voltage_level(voltage, expected):
    assert power_plants.add_voltage_level(DataFrame({"voltage": [voltage]}).iloc[0]) == expected


def test_aggregate_plants_ren():
    dataset = _dataset()
    _seed_nodes_and_transformers(dataset)
    plants = GeoDataFrame(
        {
            "connection_trafo_dave_name": ["mv_lv_0", "mv_lv_0", "mv_lv_0"],
            "generation_type": ["wind", "wind", "solar"],
            "electrical_capacity_kw": [100.0, 200.0, 50.0],
            "voltage_level": [6, 6, 6],
            "source": ["a", "a", "b"],
            "connection_node": [Point(0, 0), Point(0, 0), Point(0, 0)],
        },
        geometry=[Point(0, 0), Point(0, 0), Point(0, 0)],
        crs="EPSG:3035",
    )

    power_plants.aggregate_plants_ren(dataset, plants, aggregate_name="level 6 plants")

    result = dataset.components_power.renewable_powerplants
    assert len(result) == 2
    assert set(result.generation_type) == {"wind", "solar"}
    assert result[result.generation_type == "wind"].iloc[0].electrical_capacity_kw == 300.0
    assert set(result.bus) == {"mv_lv_bus"}


def test_aggregate_plants_con():
    dataset = _dataset()
    _seed_nodes_and_transformers(dataset)
    plants = GeoDataFrame(
        {
            "connection_trafo_dave_name": ["hv_mv_0", "hv_mv_0"],
            "fuel": ["gas", "gas"],
            "capacity_mw": [1.0, 2.0],
            "voltage_level": [4, 4],
            "connection_node": [Point(0, 0), Point(0, 0)],
        },
        geometry=[Point(0, 0), Point(0, 0)],
        crs="EPSG:3035",
    )

    power_plants.aggregate_plants_con(dataset, plants, aggregate_name="level 4 plants")

    result = dataset.components_power.conventional_powerplants
    assert len(result) == 1
    assert result.iloc[0].electrical_capacity_kw == 3000
    assert result.iloc[0].fuel == "gas"
    assert result.iloc[0].bus == "hv_mv_bus"


def _dataset_for_plant_lines():
    dataset = _dataset()
    dataset.target_input = DataFrame({"power_levels": [["ehv", "hv", "mv", "lv"]]})
    dataset.ehv_data.ehv_nodes = GeoDataFrame(
        {
            "dave_name": ["node_1_0"],
            "voltage_level": [1],
            "voltage_kv": [380.0],
        },
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    dataset.ehv_data.ehv_lines = GeoDataFrame(
        {
            "dave_name": ["line_1_0"],
            "from_bus": ["node_1_0"],
            "to_bus": ["node_1_1"],
            "x_ohm_per_km": [0.1],
            "r_ohm_per_km": [0.2],
            "c_nf_per_km": [0.3],
            "s_nom_mva": [100.0],
            "voltage_kv": [380.0],
            "max_i_ka": [1.0],
            "parallel": [1],
        },
        geometry=[Point(0, 0).buffer(1)],
        crs="EPSG:3035",
    )
    dataset.mv_data.mv_nodes = GeoDataFrame(
        {"dave_name": ["node_5_0"], "voltage_level": [5], "voltage_kv": [20.0]},
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    dataset.mv_data.mv_lines = GeoDataFrame(
        {
            "dave_name": ["line_5_0"],
            "from_bus": ["node_5_0"],
            "to_bus": ["node_5_1"],
            "voltage_kv": [20.0],
        },
        geometry=[Point(0, 0).buffer(1)],
        crs="EPSG:3035",
    )
    return dataset


def test_create_power_plant_lines_ehv_and_mv(monkeypatch):
    dataset = _dataset_for_plant_lines()
    bar = _Bar()
    monkeypatch.setattr(power_plants, "create_tqdm", lambda **kwargs: bar)
    renewables = GeoDataFrame(
        {
            "dave_name": ["ren_powerplant_1_0"],
            "bus": ["node_1_0"],
            "aggregated": [None],
            "name": ["ren"],
        },
        geometry=[Point(100, 0)],
    )
    conventionals = GeoDataFrame(
        {
            "dave_name": ["con_powerplant_5_0"],
            "bus": ["node_5_0"],
            "aggregated": [None],
            "name": ["con"],
        },
        geometry=[Point(5000, 0)],
    )
    dataset.components_power.renewable_powerplants = renewables
    dataset.components_power.conventional_powerplants = conventionals

    power_plants.create_power_plant_lines(dataset)

    assert "node_1_1" in dataset.ehv_data.ehv_nodes.dave_name.tolist()
    assert "line_1_1" in dataset.ehv_data.ehv_lines.dave_name.tolist()
    assert dataset.components_power.renewable_powerplants.iloc[0].bus == "node_1_1"
    assert "node_5_1" in dataset.mv_data.mv_nodes.dave_name.tolist()
    assert "line_5_1" in dataset.mv_data.mv_lines.dave_name.tolist()
    assert dataset.components_power.conventional_powerplants.iloc[0].bus == "node_5_1"
    assert bar.closed


def test_create_power_plant_lines_skips_close_and_aggregated(monkeypatch):
    dataset = _dataset_for_plant_lines()
    bar = _Bar()
    monkeypatch.setattr(power_plants, "create_tqdm", lambda **kwargs: bar)
    dataset.components_power.renewable_powerplants = GeoDataFrame(
        {
            "dave_name": ["ren_powerplant_1_0"],
            "bus": ["node_1_0"],
            "aggregated": [None],
            "name": ["ren"],
        },
        geometry=[Point(10, 0)],
    )
    dataset.components_power.conventional_powerplants = GeoDataFrame(
        {
            "dave_name": ["con_powerplant_1_0"],
            "bus": ["node_1_0"],
            "aggregated": ["level 3 plants"],
            "name": ["con"],
        },
        geometry=[Point(5000, 0)],
    )

    power_plants.create_power_plant_lines(dataset)

    assert dataset.ehv_data.ehv_nodes.dave_name.tolist() == ["node_1_0"]
    assert bar.closed


def test_create_power_plant_lines_without_nodes(monkeypatch):
    dataset = _dataset_for_plant_lines()
    dataset.ehv_data.ehv_nodes = GeoDataFrame()
    dataset.mv_data.mv_nodes = GeoDataFrame()
    bar = _Bar()
    monkeypatch.setattr(power_plants, "create_tqdm", lambda **kwargs: bar)

    power_plants.create_power_plant_lines(dataset)

    assert bar.updates == [100]
    assert bar.closed


def test_create_power_plant_lines_without_plants(monkeypatch):
    dataset = _dataset_for_plant_lines()
    bar = _Bar()
    monkeypatch.setattr(power_plants, "create_tqdm", lambda **kwargs: bar)

    power_plants.create_power_plant_lines(dataset)

    assert bar.updates == [10, 90]
    assert bar.closed


def _renewable_raw():
    return GeoDataFrame(
        {
            "id": [1, 2, 3],
            "gps_accuracy": [1, 1, 1],
            "geom": ["x", "x", "x"],
            "lon": ["10.0", "10.1", "10.2"],
            "lat": ["51.0", "51.1", "51.2"],
            "electrical_capacity": [100.0, 200.0, 300.0],
            "thermal_capacity": [0.0, 0.0, 0.0],
            "voltage_level": ["N7", "N6", "N5"],
            "address": ["a", "b", "c"],
            "postcode": ["1", "2", "3"],
            "city": ["x", "y", "z"],
            "generation_type": ["wind", "solar", "biomass"],
            "source": [["a"], ["b"], ["c"]],
            "name": ["p1", "p2", "p3"],
        },
        geometry=[Point(0, 0), Point(1, 1), Point(2, 2)],
        crs="EPSG:4326",
    )


def test_create_renewable_powerplants_postalcode(monkeypatch):
    dataset = _dataset()
    dataset.target_input = DataFrame(
        {
            "typ": ["postalcode"],
            "data": [["11111", "22222"]],
            "power_levels": [["mv"]],
        }
    )
    bar = _Bar()
    calls = []
    monkeypatch.setattr(power_plants, "create_tqdm", lambda **kwargs: bar)
    monkeypatch.setattr(
        power_plants,
        "oep_request",
        lambda table, where=None: (_renewable_raw(), {"Main": DataFrame({"Titel": ["oep"]})}),
    )
    monkeypatch.setattr(power_plants, "adress_to_coords", lambda adress: (10.0, 51.0))
    for name in [
        "renewables_lv_distribution",
        "renewables_mv_lv_distribution",
        "renewables_mv_distribution",
    ]:

        def fake_distribution(grid_data, power_levels, plants, _name=name):
            calls.append(_name)
            grid_data.components_power.renewable_powerplants = GeoDataFrame(
                {"name": ["p"], "voltage_level": [5]},
                geometry=[Point(0, 0)],
            )

        monkeypatch.setattr(power_plants, name, fake_distribution)

    power_plants.create_renewable_powerplants(dataset)

    assert calls == [
        "renewables_lv_distribution",
        "renewables_mv_lv_distribution",
        "renewables_mv_distribution",
    ]
    result = dataset.components_power.renewable_powerplants
    assert result.dave_name.str.startswith("ren_powerplant_5_").all()
    assert "oep" in dataset.meta_data.keys()
    assert bar.closed


def test_create_renewable_powerplants_town_name_empty(monkeypatch):
    dataset = _dataset()
    dataset.target_input = DataFrame(
        {"typ": ["town name"], "data": [["Kassel"]], "power_levels": [["lv"]]}
    )
    bar = _Bar()
    monkeypatch.setattr(power_plants, "create_tqdm", lambda **kwargs: bar)
    monkeypatch.setattr(power_plants, "oep_request", lambda table, where=None: (DataFrame(), {}))

    power_plants.create_renewable_powerplants(dataset)

    assert dataset.components_power.renewable_powerplants.empty
    assert bar.updates == [10, 89.98]
    assert bar.closed


def test_create_renewable_powerplants_unknown_type(monkeypatch):
    dataset = _dataset()
    dataset.target_input = DataFrame(
        {"typ": ["unknown"], "data": [["x"]], "power_levels": [["lv"]]}
    )
    bar = _Bar()
    monkeypatch.setattr(power_plants, "create_tqdm", lambda **kwargs: bar)

    power_plants.create_renewable_powerplants(dataset)

    assert dataset.components_power.renewable_powerplants.empty


def _conventional_raw():
    return GeoDataFrame(
        {
            "gid": [1, 2, 3, 4, 5, 6, 7],
            "geom": ["x"] * 7,
            "capacity": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0],
            "chp_capacity_uba": [1.0] * 7,
            "voltage": ["0", "20", "HS/MS", "110", "380", "None", "6\n20"],
            "status": ["active"] * 6 + ["shutdown"],
            "lon": [10.0] * 7,
            "lat": [51.0] * 7,
            "fuel": ["gas"] * 7,
            "name": [f"p{i}" for i in range(7)],
        },
        geometry=[Point(0, 0)] * 7,
        crs="EPSG:4326",
    )


def test_create_conventional_powerplants_postalcode(monkeypatch):
    dataset = _dataset()
    dataset.target_input = DataFrame(
        {
            "typ": ["postalcode"],
            "data": [["11111", "22222"]],
            "power_levels": [["ehv", "hv", "mv", "lv"]],
        }
    )
    bar = _Bar()
    _seed_nodes_and_transformers(dataset)
    monkeypatch.setattr(power_plants, "create_tqdm", lambda **kwargs: bar)
    monkeypatch.setattr(
        power_plants,
        "oep_request",
        lambda table, where=None: (_conventional_raw(), {"Main": DataFrame({"Titel": ["con"]})}),
    )
    monkeypatch.setattr(
        power_plants,
        "voronoi",
        lambda nodes: GeoDataFrame({"dave_name": ["x"]}, geometry=[Point(0, 0)]),
    )

    def fake_sjoin(plants, polygons, how="inner"):
        output = plants.copy()
        output["dave_name"] = "hv_mv_0"
        output["centroid"] = Point(0, 0)
        output["index_right"] = 0
        return output.set_crs(None, allow_override=True)

    monkeypatch.setattr(power_plants, "sjoin", fake_sjoin)
    aggregated = []
    monkeypatch.setattr(
        power_plants,
        "aggregate_plants_con",
        lambda grid_data, frame, aggregate_name=None: aggregated.append(aggregate_name),
    )

    power_plants.create_conventional_powerplants(dataset)

    assert "level 7 plants" in aggregated
    result = dataset.components_power.conventional_powerplants
    assert result.dave_name.str.startswith("con_powerplant_").all()
    assert "con" in dataset.meta_data.keys()
    assert bar.closed


def test_create_conventional_powerplants_town_name(monkeypatch):
    dataset = _dataset()
    dataset.target_input = DataFrame(
        {"typ": ["town name"], "data": [["Kassel", "Berlin"]], "power_levels": [["hv"]]}
    )
    bar = _Bar()
    _seed_nodes_and_transformers(dataset)
    monkeypatch.setattr(power_plants, "create_tqdm", lambda **kwargs: bar)
    monkeypatch.setattr(
        power_plants,
        "oep_request",
        lambda table, where=None: (_conventional_raw(), {}),
    )
    monkeypatch.setattr(
        power_plants,
        "voronoi",
        lambda nodes: GeoDataFrame({"dave_name": ["x"]}, geometry=[Point(0, 0)]),
    )

    def fake_sjoin(plants, polygons, how="inner"):
        output = plants.copy()
        output["dave_name"] = "hv_mv_0"
        output["centroid"] = Point(0, 0)
        output["index_right"] = 0
        return output.set_crs(None, allow_override=True)

    monkeypatch.setattr(power_plants, "sjoin", fake_sjoin)
    monkeypatch.setattr(power_plants, "aggregate_plants_con", lambda *args, **kwargs: None)

    power_plants.create_conventional_powerplants(dataset)

    assert not dataset.components_power.conventional_powerplants.empty


def test_create_conventional_powerplants_empty(monkeypatch):
    dataset = _dataset()
    dataset.target_input = DataFrame(
        {"typ": ["postalcode"], "data": [["11111"]], "power_levels": [["hv"]]}
    )
    bar = _Bar()
    monkeypatch.setattr(power_plants, "create_tqdm", lambda **kwargs: bar)
    monkeypatch.setattr(power_plants, "oep_request", lambda table, where=None: (DataFrame(), {}))

    power_plants.create_conventional_powerplants(dataset)

    assert dataset.components_power.conventional_powerplants.empty
    assert bar.updates == [20, 90]


def test_renewables_lv_distribution_lv_direct(monkeypatch):
    dataset = _dataset()
    _seed_nodes_and_transformers(dataset)
    plants = GeoDataFrame(
        {
            "electrical_capacity_kw": [1.0],
            "generation_type": ["wind"],
            "voltage_level": [7],
            "source": [["x"]],
            "name": ["p"],
        },
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    _patch_sjoin(monkeypatch, _sjoin_output(plants))

    power_plants.renewables_lv_distribution(dataset, ["lv"], plants)

    result = dataset.components_power.renewable_powerplants
    assert result.iloc[0].bus == "trafo_0"


def test_renewables_lv_distribution_aggregates(monkeypatch):
    dataset = _dataset()
    _seed_nodes_and_transformers(dataset)
    plants = GeoDataFrame(
        {
            "electrical_capacity_kw": [1.0],
            "generation_type": ["wind"],
            "voltage_level": [7],
            "source": [["x"]],
        },
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    _patch_sjoin(monkeypatch, _sjoin_output(plants))
    captured = []
    monkeypatch.setattr(
        power_plants,
        "aggregate_plants_ren",
        lambda grid_data, frame, aggregate_name=None: captured.append(frame),
    )

    power_plants.renewables_lv_distribution(dataset, ["mv"], plants)

    assert captured[0].iloc[0].voltage_level == 6
    assert captured[0].iloc[0].connection_trafo_dave_name == "trafo_0"


def test_renewables_mv_lv_distribution_direct(monkeypatch):
    dataset = _dataset()
    _seed_nodes_and_transformers(dataset)
    plants = GeoDataFrame(
        {
            "electrical_capacity_kw": [1.0],
            "generation_type": ["wind"],
            "voltage_level": [6],
            "source": [["x"]],
        },
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    output = _sjoin_output(plants)
    output["dave_name"] = "mv_lv_0"
    _patch_sjoin(monkeypatch, output)

    power_plants.renewables_mv_lv_distribution(dataset, ["mv"], plants)

    result = dataset.components_power.renewable_powerplants
    assert result.iloc[0].bus == "mv_lv_bus"


def test_renewables_mv_distribution_aggregates(monkeypatch):
    dataset = _dataset()
    _seed_nodes_and_transformers(dataset)
    plants = GeoDataFrame(
        {
            "electrical_capacity_kw": [1.0],
            "generation_type": ["wind"],
            "voltage_level": [5],
            "source": [["x"]],
        },
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    _patch_sjoin(monkeypatch, _sjoin_output(plants))
    captured = []
    monkeypatch.setattr(
        power_plants,
        "aggregate_plants_ren",
        lambda grid_data, frame, aggregate_name=None: captured.append(aggregate_name),
    )

    power_plants.renewables_mv_distribution(dataset, ["hv"], plants)

    assert captured == ["level 5 plants"]


def test_renewables_hv_mv_distribution_direct(monkeypatch):
    dataset = _dataset()
    _seed_nodes_and_transformers(dataset)
    plants = GeoDataFrame(
        {
            "electrical_capacity_kw": [1.0],
            "generation_type": ["wind"],
            "voltage_level": [4],
            "source": [["x"]],
        },
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    output = _sjoin_output(plants)
    output["dave_name"] = "hv_mv_0"
    _patch_sjoin(monkeypatch, output)

    power_plants.renewables_hv_mv_distribution(dataset, ["hv"], plants)

    result = dataset.components_power.renewable_powerplants
    assert result.iloc[0].bus == "hv_mv_bus"


def test_renewables_hv_distribution_aggregates(monkeypatch):
    dataset = _dataset()
    _seed_nodes_and_transformers(dataset)
    plants = GeoDataFrame(
        {
            "electrical_capacity_kw": [1.0],
            "generation_type": ["wind"],
            "voltage_level": [3],
            "source": [["x"]],
        },
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    _patch_sjoin(monkeypatch, _sjoin_output(plants))
    captured = []
    monkeypatch.setattr(
        power_plants,
        "aggregate_plants_ren",
        lambda grid_data, frame, aggregate_name=None: captured.append(aggregate_name),
    )

    power_plants.renewables_hv_distribution(dataset, ["ehv"], plants)

    assert captured == ["level 3 plants"]


def test_renewables_ehv_hv_distribution_direct(monkeypatch):
    dataset = _dataset()
    _seed_nodes_and_transformers(dataset)
    plants = GeoDataFrame(
        {
            "electrical_capacity_kw": [1.0],
            "generation_type": ["wind"],
            "voltage_level": [2],
            "source": [["x"]],
        },
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    output = _sjoin_output(plants)
    output["dave_name"] = "ehv_hv_0"
    _patch_sjoin(monkeypatch, output)

    power_plants.renewables_ehv_hv_distribution(dataset, ["ehv"], plants)

    result = dataset.components_power.renewable_powerplants
    assert result.iloc[0].bus == "ehv_hv_bus"


def test_renewables_ehv_distribution_direct(monkeypatch):
    dataset = _dataset()
    _seed_nodes_and_transformers(dataset)
    plants = GeoDataFrame(
        {
            "electrical_capacity_kw": [1.0],
            "generation_type": ["wind"],
            "voltage_level": [1],
            "source": [["x"]],
        },
        geometry=[Point(0, 0)],
        crs="EPSG:3035",
    )
    _patch_sjoin(monkeypatch, _sjoin_output(plants))

    power_plants.renewables_ehv_distribution(dataset, ["ehv"], plants)

    result = dataset.components_power.renewable_powerplants
    assert result.iloc[0].bus == "trafo_0"
