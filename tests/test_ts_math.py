# SPDX-License-Identifier: MIT
# Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
"""ts_math.cpp gives the results of the GNU C library to the last digit.

On Windows the engine takes exp, log and their relatives from ``engines/win/tesseract/ts_math.cpp``.
An assembly is the same on both systems only while these agree with the C library of Linux in every
bit, so they are compared with the one of this computer here (the self-test compares the two
programs with each other afterwards, line "math").

The GNU C library itself changes: the same functions were in it from 2.39 to 2.42 (Ubuntu 24.04,
the Linux of the build, has 2.39). For another version only the seven that have been the same since
2.28 are required.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
if str(REPO / "engines") not in sys.path:
    sys.path.insert(0, str(REPO / "engines"))

import buildlib  # noqa: E402

PORT = REPO / "engines" / "win" / "tesseract"
CHECK = REPO / "tests" / "tools" / "check_ts_math.cpp"

FUNCTIONS = ["exp", "exp2", "log", "log2", "log10", "log1p", "expm1", "erfc", "lgamma", "logf", "expf", "pow"]
SAME_SINCE_2_28 = {"exp", "exp2", "log", "log2", "logf", "expf", "pow"}
KNOWN = range(39, 43)                       # 2.39 to 2.42

pytestmark = pytest.mark.skipif(
    os.name == "nt" or platform.machine() != "x86_64" or shutil.which("g++") is None
    or platform.libc_ver()[0] != "glibc", reason="needs g++ and the GNU C library on x86-64")


@pytest.fixture(scope="module")
def check(tmp_path_factory):
    program = tmp_path_factory.mktemp("ts_math") / "check"
    # the options of the engine: -ffp-contract=off among them decides last digits
    flags = buildlib.common_cxxflags(buildlib.Toolchain(target="linux", cxx="g++"))
    assert "-ffp-contract=off" in flags
    subprocess.run(["g++", *flags, "-Werror", "-I" + str(PORT), str(CHECK), str(PORT / "ts_math.cpp"),
                    "-o", str(program)], check=True, timeout=600)
    return program


def answers(program, *args, **more_env):
    env = {k: v for k, v in os.environ.items() if k != "GLIBC_TUNABLES"}
    env.update(more_env)
    done = subprocess.run([str(program), *args], env=env, capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stdout + done.stderr
    lines = [line.split() for line in done.stdout.splitlines()]
    counts = {name: (int(asked), int(different)) for name, asked, different in lines[2:]}
    assert list(counts) == FUNCTIONS
    minor = int(re.match(r"2\.(\d+)", lines[0][1]).group(1))
    required = set(FUNCTIONS) if minor in KNOWN else SAME_SINCE_2_28
    return counts, required, int(lines[1][1]), done.stderr


@pytest.mark.parametrize("variant", ["as this processor has it", "without fused multiply-add"])
def test_the_same_last_digit_as_the_c_library(check, variant):
    if variant == "without fused multiply-add":
        # an older processor: the C library is told not to use the instruction, ts_math gives its plain half
        counts, required, _, said = answers(check, "20000", "plain", GLIBC_TUNABLES="glibc.cpu.hwcaps=-FMA,-AVX2,-FMA4")
    else:
        counts, required, _, said = answers(check, "20000")
    assert all(asked > 100000 for asked, _ in counts.values()), counts
    assert {n: c for n, c in counts.items() if n in required and c[1]} == {}, said


def test_the_two_variants_are_not_the_same(check):
    """Otherwise the test above could pass although the wrong half is used."""
    counts, _, fused, _ = answers(check, "20000", "plain")
    if not fused and "fma" not in Path("/proc/cpuinfo").read_text():
        pytest.skip("this processor has no fused multiply-add")
    assert counts["exp"][1] > 0 and counts["log"][1] > 0 and counts["pow"][1] > 0, counts


def test_the_names_of_the_c_library_are_taken_on_windows_only():
    """On Linux the engine keeps the C library: the port must not change what it calculates there."""
    text = (PORT / "ts_math.cpp").read_text(encoding="utf-8")
    first = text.index('extern "C"')
    assert text.count("#ifdef _WIN32") == 1 and text.index("#ifdef _WIN32") < first
    block = text[first:text.rindex("#endif")]
    for name in FUNCTIONS:
        assert re.search(r"\b(?:double|float) %s\((?:double|float) x" % name, block), name
