# SPDX-License-Identifier: MIT
# Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
"""What every test file shares."""

from __future__ import annotations

import gc

import pytest


@pytest.fixture(scope="module", autouse=True)
def no_window_left_for_the_next_file():
    """Throw away the windows and pictures of a test file at its end, on the main thread.

    A Tk picture asks its window to delete it when Python collects it. Left to chance, that
    happens in the middle of a later file, on whichever thread is running: on a worker thread it
    waits for the event loop of the main thread, which no test is running then. One file with
    windows before one with threads was enough to make the whole run stand still.
    """
    yield
    gc.collect()
