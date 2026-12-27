# SPDX-License-Identifier: MIT
# Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
"""Files dropped on the window.

``tkinterdnd2`` gives its methods to every widget, but not to a window made with ``tk.Tk()``, which is
what this program makes. These tests need neither a display nor the package; the one with the real package
and the real window is in test_gui_pages.py.
"""

from __future__ import annotations

import sys
import types

import pytest

tk = pytest.importorskip("tkinter")

from tesseract_win.gui import page_samples  # noqa: E402


class StandInWrapper:
    """The two methods of ``tkinterdnd2.TkinterDnD.DnDWrapper`` that the program uses."""

    def drop_target_register(self, *kinds):
        self.calls.append(("register", kinds))

    def dnd_bind(self, what, function):
        self.calls.append(("bind", what))
        self.dropped = function


def _package(monkeypatch, wrapper=StandInWrapper, loads=True):
    def require(root):
        if not loads:
            raise RuntimeError("Unable to load tkdnd library.")
        return "2.9.4"
    package = types.ModuleType("tkinterdnd2")
    package.DND_FILES = "DND_Files"
    package.TkinterDnD = types.SimpleNamespace(DnDWrapper=wrapper, _require=require)
    monkeypatch.setitem(sys.modules, "tkinterdnd2", package)


def _page(root, **more):
    """As much of the Samples page as a drop needs. The list is cut up by a Tcl without a window."""
    page = types.SimpleNamespace(
        state=types.SimpleNamespace(demo=False, running=False), winfo_toplevel=lambda: root, winfo_ismapped=lambda: True,
        tk=tk.Tcl(), taken=[], **more)
    page.drop = page.taken.extend
    page._dropped = types.MethodType(page_samples.SamplesPage._dropped, page)
    return page


def _window_object():
    """What ``tk.Tk()`` makes, without opening it: the class is what matters here."""
    root = tk.Tk.__new__(tk.Tk)
    root.calls = []
    return root


def test_the_window_takes_dropped_files(monkeypatch):
    _package(monkeypatch)
    root = _window_object()
    assert not hasattr(tk.Tk, "drop_target_register")            # why the methods have to be added
    page = _page(root)
    assert page_samples.SamplesPage._enable_drop(page) is True
    assert root.calls == [("register", ("DND_Files",)), ("bind", "<<Drop>>")]
    assert isinstance(root, tk.Tk) and isinstance(root, StandInWrapper)
    kind = type(root)
    assert page_samples.SamplesPage._enable_drop(page) is True and type(root) is kind      # a second time changes nothing

    dropped = types.SimpleNamespace(action="move", data=r"{C:/My reads/KP 1_R1.fastq.gz} C:/reads/KP2_R1.fastq.gz")
    assert root.dropped(dropped) == "copy"                       # "move" would let the other program delete its files
    assert page.taken == ["C:/My reads/KP 1_R1.fastq.gz", "C:/reads/KP2_R1.fastq.gz"]
    page.state.running = True
    assert root.dropped(dropped) == "refuse_drop" and len(page.taken) == 2


@pytest.mark.parametrize("why", ["not installed", "does not load", "changed"])
def test_without_the_package_the_buttons_remain(monkeypatch, caplog, why):
    if why == "not installed":
        monkeypatch.setitem(sys.modules, "tkinterdnd2", None)
    else:
        _package(monkeypatch, loads=why != "does not load", wrapper=type("Other", (), {}) if why == "changed" else StandInWrapper)
    with caplog.at_level("INFO"):
        assert page_samples.SamplesPage._enable_drop(_page(_window_object())) is False
    assert "drag and drop is not available" in caplog.text and "Error" in caplog.text      # the log names the reason
