# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.


from copy import deepcopy
from os import environ
from os import name as osname
from pathlib import Path
from timeit import default_timer
from warnings import catch_warnings
from warnings import simplefilter

from tqdm import tqdm

environ["USE_PYGEOS"] = "0"  # use shapely 2.0 instead of pygeos at geopandas

# imports from dave
from dave_core.archiv_io import from_archiv
from dave_core.archiv_io import to_archiv
from dave_core.components.gas_components import gas_components
from dave_core.components.loads import create_loads
from dave_core.components.power_plants import create_conventional_powerplants
from dave_core.components.power_plants import create_power_plant_lines
from dave_core.components.power_plants import create_renewable_powerplants
from dave_core.components.transformers import create_transformers
from dave_core.converter.create_gaslib import create_gaslib
from dave_core.converter.create_mynts import create_mynts
from dave_core.converter.create_pandapipes import create_pandapipes
from dave_core.converter.create_pandapower import create_pandapower
from dave_core.datapool.osm_download import download_basic_data
from dave_core.dave_structure import create_empty_dataset
from dave_core.geography import target_area
from dave_core.io.convert_format import change_crs
from dave_core.io.convert_format import change_nan
from dave_core.io.file_io import from_json
from dave_core.io.file_io import to_gpkg
from dave_core.io.file_io import to_hdf
from dave_core.io.file_io import to_json
from dave_core.processing.clean_up import clean_up_data
from dave_core.progressbar import create_tqdm
from dave_core.settings import dave_settings
from dave_core.toolbox import create_interim_area
from dave_core.topology.extra_high_voltage import create_ehv_topology
from dave_core.topology.high_pressure import create_hp_topology
from dave_core.topology.high_voltage import create_hv_topology
from dave_core.topology.low_voltage import create_lv_topology
from dave_core.topology.medium_voltage import create_mv_topology


def format_input_levels(power_levels, gas_levels):
    """
    This function formats the power and gas levels to get the right format for the dave processing
    """
    if power_levels is None:
        power_levels = []
    if gas_levels is None:
        gas_levels = []
    # set level inputs to upper strings
    power_levels = list(map(str.lower, power_levels))
    gas_levels = list(map(str.lower, gas_levels))
    # convert input value 'ALL'
    if power_levels == ["all"]:
        power_levels = ["ehv", "hv", "mv", "lv"]
    if gas_levels == ["all"]:
        gas_levels = ["hp", "mp", "lp"]
    # sort level inputs
    order_power = ["ehv", "hv", "mv", "lv"]
    power_sort = sorted(map(order_power.index, power_levels))
    power_levels = [order_power[x] for x in power_sort]
    order_gas = ["hp", "mp", "lp"]
    gas_sort = sorted(map(order_gas.index, gas_levels))
    gas_levels = [order_gas[x] for x in gas_sort]
    return power_levels, gas_levels


def geo_info_needs(power_levels, gas_levels, loads):
    """
    This function decides which geographical informations are necessary for the different grid
    levels
    """
    # check power and gas level and set decision for geographical parameters
    if ("lv" in power_levels) or ("lp" in gas_levels):
        roads, buildings, landuse = True, True, True
    elif ("mv" in power_levels) or ("mp" in gas_levels):
        roads, buildings = True, False
        landuse = bool(loads)  # landuse is needed for load calculation
    else:  # for ehv, hv and hp
        roads, buildings = False, False
        landuse = bool(loads and power_levels)  # landuse is needed for load calculation
    return roads, buildings, landuse


def save_dataset_to_archiv(grid_data):
    """
    This function saves the dave dataset in the own archiv.
    Hint: datasets based on own area definitions will not be saved
    """
    print("Save DaVe dataset to archiv")
    print("----------------------------------")
    # check if archiv folder exists otherwise create one
    archiv_dir = dave_settings["dave_dir"] + "\\datapool\\dave_archiv\\"
    if not Path(archiv_dir).exists():
        Path(archiv_dir).mkdir(parents=True)
    with catch_warnings():
        # filter warnings because of the PerformanceWarning from pytables at the geometry type
        simplefilter("ignore")
        # save dataset to archiv
        to_archiv(grid_data)


def save_dataset_to_user_folder(grid_data, output_format, output_folder, filename, save_data):
    """
    This function saves the DAVE dataset to an output folder.

    Input:
        **grid_data** (attrdict) - dave attrdict with empty tables
        **output_format** (string, default 'json') - this parameter defines the output format. \
            Available formats are currently: 'json', 'hdf' and 'gpkg' \n
        **output_folder** (string, default user desktop) - absolute path to the folder where the \
            generated data should be saved. if for this path no folder exists, dave will be \
                create one \n
        **save_data** (boolean, default True) - if true, the resulting data will stored in a \
            local folder
    OUTPUT:
        **grid_data** (attrdict) - grid_data as a attrdict in dave structure \n
    """
    if save_data:
        # change crs to user definition
        if grid_data["coordinate_system"] != dave_settings["crs_main"]:
            # change crs to the user specific ohne
            grid_data = change_crs(grid_data, target_crs=grid_data["coordinate_system"])
        # change nan values
        grid_data = change_nan(grid_data)
        with catch_warnings():
            # filter warnings because of the PerformanceWarning from pytables at the geometry type
            simplefilter("ignore")
            # check operating system
            if osname == "nt":
                output_folder = f"{output_folder}\\"
            elif osname == "posix":
                output_folder = f"{output_folder}/"

            if output_format == "json":
                to_json(
                    grid_data,
                    file_path=f"{output_folder}{filename}.json",
                )
            elif output_format == "hdf":
                to_hdf(
                    grid_data,
                    file_path=f"{output_folder}{filename}.h5",
                )
            elif output_format == "gpkg":
                to_gpkg(
                    grid_data,
                    file_path=f"{output_folder}{filename}.gpkg",
                )


def create_grid(
    postalcode=None,
    town_name=None,
    federal_state=None,
    nuts_region=None,
    own_area=None,
    # optional
    dave_data=None,
    geodata=None,
    ensure_local_osm_data=True,
    power_levels=None,
    gas_levels=None,
    convert_power=None,
    convert_gas=None,
    opt_model=False,
    combine_areas=None,
    transformers=True,
    renewable_powerplants=True,
    conventional_powerplants=True,
    loads=True,
    compressors=True,
    sinks=True,
    sources=True,
    storages_gas=True,
    valves=True,
    output_folder=dave_settings["dave_output_dir"],
    filename="dave_dataset",
    output_format="json",
    save_data=True,
    crs="EPSG:3035",
):
    """
    This is the main function of dave. This function generates automatically grid models for power
    and gas networks in the defined target area

    INPUT:
        One of these parameters must be set: \n
        **postalcode** (List of strings) - numbers of the target postalcode areas. it could also \
            be choose ['ALL'] for all postalcode areas in germany \n
        **town_name** (List of strings) - names of the target towns it could also be choose \
            ['ALL'] for all citys in germany \n
        **federal_state** (List of strings) - names of the target federal states it could also be \
            choose ['ALL'] for all federal states in germany \n
        **nuts_region** (tuple(List of strings, string)) - this tuple includes first a list of the \
            target nuts regions codes (independent from nuts level). It could also be choose ['ALL'] \
            for all nuts regions in europe. The second tuple parameter defines the nuts \
            year as string. The year options are 2013, 2016 and 2021. \n
        **own_area** (string / Polygon) - First Option for this parameter is to hand over a string \
            which could be the absolute path to a geographical file (.shp or .geojson) which \
            includes own target area (e.g. "C:/Users/name/test/test.shp") or a JSON string with \
            the area information. The second option is to hand over a shapely Polygon which defines \
            the area \n

    OPTIONAL:
        **dave_data** (string, default None) - Path for hand over an existing \
            dave dataset to use previously generated data as a basis and skip \
            the process of creating it again
        **geodata** (list, default None) - this parameter defines which geodata should be considered.\
            options: 'roads','buildings','landuse', 'railways', 'waterways', []. \
                there could be choose: one/multiple geoobjects or 'ALL' \n
        **ensure_local_osm_data** (boolean, default True) - if true and any geodata is \
            needed for this call, checks whether a local Germany-wide .osm.pbf file is \
            present and not older than ~6 months, downloading/refreshing it automatically \
            if needed, before any OSM data is requested. If the check or download fails \
            for any reason, DAVE_core logs a warning and continues - individual OSM \
            requests still fall back to the Overpass server as before. \n
        **power_levels** (list, default None) - this parameter defines which power levels should be \
            considered. options: 'ehv','hv','mv','lv', []. there could be choose: one/multiple \
                level(s) or 'ALL' \n
        **gas_levels** (list, default None) - this parameter defines which gas levels should be \
            considered. options: 'hp' and []. there could be choose: one/multiple level(s) \
            or 'ALL' \n
        **convert_power** (list, default None) - this parameter defines in witch formats the power \
            grid data should be converted. Available formats are currently: 'pandapower' \n
        **convert_gas** (list, default None) - this parameter defines in witch formats the gas \
            grid data should be converted. Available formats are currently: 'pandapipes', 'gaslib', \
            'mynts' \n
        **opt_model** (boolean, default True) - if this value is true dave will be use the optimal \
            power flow calculation to get no boundary violations. Currently a experimental feature \
                and only available for pandapower \n
        **combine_areas** (list, default None) - this parameter defines on which power levels not \
            connected areas should combined. options: 'EHV','HV','MV','LV', [] \n
        **transformers** (boolean, default True) - if true, transformers are added to the grid \
            model \n
        **renewable_powerplants** (boolean, default True) - if true, renewable powerplans are \
            added to the grid model \n
        **conventional_powerplants** (boolean, default True) - if true, conventional powerplans \
            are added to the grid model \n
        **loads** (boolean, default True) - if true, loads are added to the grid model \n
        **compressors** (boolean, default True) - if true, compressors are added to the grid \
            model \n
        **sinks** (boolean, default True) - if true, gas sinks are added to the grid model \n
        **sources** (boolean, default True) - if true, gas sources are added to the grid model \n
        **output_folder** (string, default user desktop) - absolute path to the folder where the \
            generated data should be saved. if for this path no folder exists, dave will be \
                create one \n
        **output_format** (string, default 'json') - this parameter defines the output format. \
            Available formats are currently: 'json', 'hdf' and 'gpkg' \n
        **filename** (string, default 'dave_dataset') - this parameter defines the name of the \
            output file
        **save_data** (boolean, default True) - if true, the resulting data will stored in a \
            local folder
        **crs** (str, 'EPSG:3035') - this parameter defines the coordinate reference system of the \
            data output. DAVE internally calculates in the meter based crs 'EPSG:3035'

    OUTPUT:
        **grid_data** (attrdict) - grid_data as a attrdict in dave structure \n
        **net_power** \n
        **net_pipes** \n

    EXAMPLE:
        from dave.create import create_grid

        grid_data  = create_grid(town_name=['Kassel', 'Baunatal'], power_levels=['hv', 'mv'],
                                 gas_levels=['HP'], plot=False, convert = False)

    """
    # start runtime
    _start_time = default_timer()

    # create dave output folder for DaVe dataset, plotting and converted model
    if save_data:
        if not Path(output_folder).exists():
            Path(output_folder).mkdir(parents=True)

    # create empty datastructure
    if dave_data:
        # set progress bar
        pbar = create_tqdm(desc="read existing dave dataset")
        grid_data = from_json(dave_data)  # TODO: should also work with other format like .gpkg
        grid_data = change_crs(grid_data, dave_settings["crs_main"])
        # Check if target input from request is suitable to the existing file
        if grid_data.target_input.typ.iloc[0] == "postalcode":
            assert postalcode == grid_data.target_input.iloc[0].data, (
                "The area of interest specified in the query does not match the area in the existing dataset provided by dave_data."
            )
        elif grid_data.target_input.typ.iloc[0] == "town name":
            assert town_name == grid_data.target_input.iloc[0].data, (
                "The area of interest specified in the query does not match the area in the existing dataset provided by dave_data."
            )
        elif grid_data.target_input.typ.iloc[0] == "federal_state":
            assert federal_state == grid_data.target_input.iloc[0].data, (
                "The area of interest specified in the query does not match the area in the existing dataset provided by dave_data."
            )
        elif grid_data.target_input.typ.iloc[0] == "nuts_region":
            assert nuts_region == grid_data.target_input.iloc[0].data, (
                "The area of interest specified in the query does not match the area in the existing dataset provided by dave_data."
            )
        elif grid_data.target_input.typ.iloc[0] == "own area":
            assert own_area == grid_data.target_input.iloc[0].data, (
                "The area of interest specified in the query does not match the area in the existing dataset provided by dave_data."
            )  # TODO bei own Area funktioniert das assert so nicht
        else:
            print(f"unknown target input typ: '{grid_data.target_input.typ.iloc[0]}' ")
        # copy grid data to keep the original state of the basis dave grid model
        grid_data_origin = deepcopy(grid_data)
        # update progress
        pbar.update(100)
        # close progress bar
        pbar.close()
    else:
        grid_data = create_empty_dataset()
        grid_data["coordinate_system"] = crs
        grid_data_origin = create_empty_dataset()

    # format level inputs
    power_levels, gas_levels = format_input_levels(power_levels, gas_levels)

    # combine areas
    if combine_areas is None:
        combine_areas = []
    else:
        combine_areas = list(map(str.lower, combine_areas))

    # create geographical informations
    if geodata is None:
        geodata = []
    else:
        geodata = list(map(str.lower, geodata))
    roads_l, buildings_l, landuse_l = geo_info_needs(power_levels, gas_levels, loads)

    # determine which geodata categories are actually needed for this call
    need_roads = (
        bool("roads" in geodata or "ALL" in geodata or roads_l)
        if grid_data.road_data.roads.empty
        else False
    )
    need_buildings = (
        bool("buildings" in geodata or "ALL" in geodata or buildings_l)
        if grid_data.buildings.residential.empty and grid_data.buildings.commercial.empty
        else False
    )
    need_landuse = (
        bool("landuse" in geodata or "ALL" in geodata or landuse_l)
        if grid_data.landuse.empty
        else False
    )
    need_railways = (
        bool("railways" in geodata or "ALL" in geodata) if grid_data.railways.empty else False
    )
    need_waterways = (
        bool("waterways" in geodata or "ALL" in geodata) if grid_data.waterways.empty else False
    )

    # make sure a usable, reasonably fresh local OSM file is available before
    # any OSM data is requested - but only if this call actually needs OSM
    # data, and never let a failed check/download crash the whole run (the
    # existing Overpass fallback in osm_request() remains the safety net)
    if ensure_local_osm_data and any(
        [need_roads, need_buildings, need_landuse, need_railways, need_waterways]
    ):
        try:
            download_basic_data()
        except Exception as exception:
            tqdm.write(
                f"Could not ensure local OSM data is up to date ({exception}); "
                f"continuing - OSM requests will fall back to the Overpass "
                f"server as needed."
            )

    # collect target area information and geodata
    file_exists, file_name = target_area(
        grid_data,
        power_levels=power_levels,
        gas_levels=gas_levels,
        postalcode=postalcode,
        town_name=town_name,
        federal_state=federal_state,
        nuts_region=nuts_region,
        own_area=own_area,
        buffer=0,
        roads=need_roads,
        buildings=need_buildings,
        landuse=need_landuse,
        railways=need_railways,
        waterways=need_waterways,
    )
    # save interim status of the informations in user folder
    save_dataset_to_user_folder(grid_data, output_format, output_folder, filename, save_data)

    # --- collect data for the requested dataset
    if not file_exists:
        # create extended grid area to combine not connected areas
        if combine_areas:
            # save origin area
            origin_area = grid_data.area
            # hier dann die erstellung über funktion
            combined_area = create_interim_area(grid_data.area)
        # create mvlv transformers (before topology to use them in generating of lv topology)
        if transformers and "lv" in power_levels:
            # add mvlv transformers
            create_transformers(grid_data)
            # save interim status of the informations in user folder
            save_dataset_to_user_folder(
                grid_data, output_format, output_folder, filename, save_data
            )
        # --- create desired power grid levels
        for level in power_levels:
            # temporary extend grid area to combine not connected areas
            if level in combine_areas:
                # temporary use of extended grid area
                grid_data.area = combined_area
            if level in ["ehv", "hv", "mv", "lv"]:
                if (
                    level == "ehv"
                    and grid_data_origin.ehvv_data.ehvv_nodes.empty
                    and grid_data_origin.ehv_data.ehv_lines.empty
                ):
                    create_ehv_topology(grid_data)
                elif (
                    level == "hv"
                    and grid_data_origin.hv_data.hv_nodes.empty
                    and grid_data_origin.hv_data.hv_lines.empty
                ):
                    create_hv_topology(grid_data)
                elif (
                    level == "mv"
                    and grid_data_origin.mv_data.mv_nodes.empty
                    and grid_data_origin.mv_data.mv_lines.empty
                ):
                    create_mv_topology(grid_data)
                elif (
                    level == "lv"
                    and grid_data_origin.lv_data.lv_nodes.empty
                    and grid_data_origin.lv_data.lv_lines.empty
                ):
                    create_lv_topology(grid_data)
                # save interim status of the informations in user folder
                save_dataset_to_user_folder(
                    grid_data,
                    output_format,
                    output_folder,
                    filename,
                    save_data,
                )
            else:
                print("no voltage level was choosen or their is a failure in the input value.")
                print(f"the input for the power levels was: {power_levels}")
                print("---------------------------------------------------")
            # replace grid area with the origin one for further steps
            if level in combine_areas:
                grid_data.area = origin_area
        # --- create power grid components
        if power_levels:
            # add transformers
            if transformers and any(x in power_levels for x in ["ehv", "hv", "mv"]):
                create_transformers(grid_data)
                # save interim status of the informations in user folder
                save_dataset_to_user_folder(
                    grid_data,
                    output_format,
                    output_folder,
                    filename,
                    save_data,
                )
            # add renewable powerplants
            powerplant_lines = False  # default
            if (
                renewable_powerplants
                and grid_data_origin.components_power.renewable_powerplants.empty
            ):
                create_renewable_powerplants(grid_data)
                # save interim status of the informations in user folder
                save_dataset_to_user_folder(
                    grid_data,
                    output_format,
                    output_folder,
                    filename,
                    save_data,
                )
                if not grid_data_origin.components_power.renewable_powerplants.empty:
                    powerplant_lines = True
            # add conventional powerplants
            if (
                conventional_powerplants
                and grid_data_origin.components_power.conventional_powerplants.empty
            ):
                create_conventional_powerplants(grid_data)
                # save interim status of the informations in user folder
                save_dataset_to_user_folder(
                    grid_data,
                    output_format,
                    output_folder,
                    filename,
                    save_data,
                )
                if not grid_data.components_power.conventional_powerplants.empty:
                    powerplant_lines = True
            # create lines for power plants with a grid node far away
            if powerplant_lines:
                create_power_plant_lines(grid_data)
                # save interim status of the informations in user folder
                save_dataset_to_user_folder(
                    grid_data,
                    output_format,
                    output_folder,
                    filename,
                    save_data,
                )
            # add loads
            if loads:
                create_loads(grid_data)  # TODO: Kernel stribt
                # save interim status of the informations in user folder
                save_dataset_to_user_folder(
                    grid_data,
                    output_format,
                    output_folder,
                    filename,
                    save_data,
                )
        # --- create desired gas grid levels
        for level in gas_levels:
            # temporary extend grid area to combine not connected areas
            if level in combine_areas:
                # temporary use of extended grid area
                grid_data.area = combined_area
            if level == "hp":
                create_hp_topology(grid_data)
                # save interim status of the informations in user folder
                save_dataset_to_user_folder(
                    grid_data,
                    output_format,
                    output_folder,
                    filename,
                    save_data,
                )
            else:
                print("no gas level was choosen or their is a failure in the input value.")
                print(f"the input for the gas levels was: {gas_levels}")
                print("-----------------------------------------------")
            # replace grid area with the origin one for further steps
            if level in combine_areas:
                grid_data.area = origin_area
        # create gas grid components
        if gas_levels:
            gas_components(grid_data, compressors, sinks, sources, storages_gas, valves)
            # save interim status of the informations in user folder
            save_dataset_to_user_folder(
                grid_data, output_format, output_folder, filename, save_data
            )

        # clean up power and gas grid data
        clean_up_data(grid_data)
    else:
        # read dataset from archiv
        grid_data = from_archiv(f"{file_name}.h5")

    # save DaVe dataset to archiv
    if not grid_data.target_input.iloc[0].typ == "own area":
        # this function is temporary taken out for development
        # save_dataset_to_archiv(grid_data)
        pass

    # save informations in user folder
    save_dataset_to_user_folder(grid_data, output_format, output_folder, filename, save_data)

    # convert power model
    net_power = None
    if convert_power:
        if "pandapower" in convert_power:
            net_power = create_pandapower(
                grid_data,
                opt_model=opt_model,
                output_folder=output_folder,
                save_data=save_data,
            )

    # convert gas model
    net_gas = None
    if convert_gas:
        if "pandapipes" in convert_gas:
            net_gas = create_pandapipes(
                grid_data,
                output_folder=output_folder,
                save_data=save_data,
            )
        if "gaslib" in convert_gas:
            create_gaslib(
                grid_data,
                output_folder=output_folder,
                save_data=save_data,
            )  # !!! how to handle net_gas at multiple conversions
        if "mynts" in convert_gas:
            create_mynts(
                grid_data,
                basefilepath=output_folder,
            )

    # show general informations from the generating process
    if save_data:
        # print output folder
        print(f"\nSave DaVe output data at the following path: {output_folder}")
    # return runtime
    _stop_time = default_timer()
    print("runtime = " + str(round((_stop_time - _start_time) / 60, 2)) + " min")

    # return data
    if net_power and net_gas:
        return grid_data, net_power, net_gas
    elif net_power:
        return grid_data, net_power
    elif net_gas:
        return grid_data, net_gas
    else:
        return grid_data
