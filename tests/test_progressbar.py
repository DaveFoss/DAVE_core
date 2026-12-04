# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

from tqdm.dask import TqdmCallback

from dave_core.progressbar import create_tqdm
from dave_core.progressbar import create_tqdm_dask


def test_create_tqdm_main_bar():
    bar = create_tqdm("main task", bar_type="main_bar")
    try:
        assert bar.total == 100
        assert bar.desc.startswith("main task:")
    finally:
        bar.close()


def test_create_tqdm_sub_bar():
    bar = create_tqdm("sub task", bar_type="sub_bar")
    try:
        assert bar.total == 100
    finally:
        bar.close()


def test_create_tqdm_truncates_description():
    bar = create_tqdm("x" * 50)
    try:
        assert len(bar.desc.strip().rstrip(":")) <= 35
    finally:
        bar.close()


def test_create_tqdm_dask_main_bar():
    bar = create_tqdm_dask("main task", bar_type="main_bar")
    assert isinstance(bar, TqdmCallback)


def test_create_tqdm_dask_sub_bar():
    bar = create_tqdm_dask("sub task", bar_type="sub_bar")
    assert isinstance(bar, TqdmCallback)
