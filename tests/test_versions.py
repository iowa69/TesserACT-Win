# SPDX-License-Identifier: MIT
# Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
"""One version number: the program has the number of the TesserACT inside it."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

import tesseract_win
from tesseract_win import branding, results, versions

REPO = Path(__file__).resolve().parent.parent

#: From old to new. A correction of the Windows side alone gets ".post1".
IN_ORDER = ["0.1.0", "0.2.0", "1.6.2", "1.9.1a2", "1.9.1b1", "1.9.1b1.post1", "1.9.1b1.post2", "1.9.1b2", "1.9.1rc1",
            "1.9.1", "1.9.1.post1", "1.9.2b1", "1.9.2", "1.10.0"]


def test_the_program_has_the_number_of_its_engine():
    assert re.fullmatch(re.escape(versions.TESSERACT_VERSION) + r"(\.post[1-9]\d*)?", versions.APP_VERSION)
    assert tesseract_win.__version__ == versions.APP_VERSION


def test_both_numbers_are_shown_and_named():
    """They are equal now, so the text must say which is which."""
    everything = " ".join([branding.window_title(), branding.versions_line(), branding.about_text()])
    assert "%s %s" % (branding.APP_NAME, versions.APP_VERSION) in everything
    assert "TesserACT %s" % versions.TESSERACT_VERSION in everything
    assert "scepter %s" % versions.SCEPTER_VERSION in everything


def test_the_citation_file_has_the_same_number():
    text = (REPO / "CITATION.cff").read_text(encoding="utf-8")
    assert re.findall(r"^version: (.+)$", text, re.M) == [versions.APP_VERSION]


def test_versions_are_put_in_the_right_order():
    ranks = [results._version_tuple(v) for v in IN_ORDER]
    assert ranks == sorted(ranks) and len(set(ranks)) == len(ranks)
    assert results._version_tuple("v1.9.1b1") == results._version_tuple("1.9.1b1")
    assert results._version_tuple("") == results._version_tuple("unknown") < ranks[0]
    packaging = pytest.importorskip("packaging.version")            # what pip and pyproject.toml go by
    assert sorted(IN_ORDER, key=packaging.Version) == IN_ORDER


def test_the_numbers_windows_shows():
    path = REPO / "packaging" / "make_build_files.py"
    spec = importlib.util.spec_from_file_location("make_build_files_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.version_tuple("1.9.1") == (1, 9, 1, 0)
    assert module.version_tuple("1.9.1b1") == (1, 9, 1, 1)
    assert module.version_tuple("0.2.0") == (0, 2, 0, 0)


@pytest.mark.parametrize("tag, beta", [("1.9.1b1", True), ("1.9.1b1.post1", True), ("2.0.0rc1", True), ("2.0.0a3", True),
                                       ("1.9.1", False), ("1.9.1.post1", False), ("0.2.0", False)])
def test_the_pipeline_publishes_a_beta_as_a_beta(tag, beta):
    text = (REPO / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
    assert '*[abc]*) pre="--prerelease"' in text
    assert bool(re.search("[abc]", tag)) is beta


def test_the_readme_and_the_release_notes_are_of_this_version():
    """The pipeline puts docs/releases/VERSION.md in front of the release text and stops without it."""
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert "TesserACT-Win %s runs TesserACT\n%s" % (versions.APP_VERSION, versions.TESSERACT_VERSION) in readme
    assert "docs/releases/%s.md" % versions.APP_VERSION in readme
    text = (REPO / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
    assert 'cat "docs/releases/${GITHUB_REF_NAME#v}.md" || exit 1' in text
    notes = (REPO / "docs" / "releases" / (versions.APP_VERSION + ".md")).read_text(encoding="utf-8")
    assert "TesserACT **%s**" % versions.TESSERACT_VERSION in notes
    assert ("beta" in notes.splitlines()[0]) is bool(re.search("[abc]", versions.APP_VERSION))
    assert not re.search(r"/home/|/media/|[A-Z]:\\|@@", notes)
