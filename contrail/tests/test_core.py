"""Unit tests: tags, versions, dependency parsing, search."""

from contrail.deps import parse_dependency_files
from contrail.releases import analyse_diffs, bump_kind, previous_release_tag, render_notes
from contrail.search import SearchIndex
from contrail.taxonomy import Taxonomy


def test_taxonomy_normalises_synonyms_and_rejects_unknown():
    tax = Taxonomy.load()
    clean, rejected = tax.normalize({"discipline": ["Aero", "CFD", "underwater basket weaving"],
                                     "type": ["Tool"], "maturity": "prototype", "topics": "plots"})
    assert clean["discipline"] == ["aerodynamics", "cfd"]
    assert clean["type"] == "tool"
    assert clean["maturity"] == "experimental"
    assert clean["topics"] == ["visualization"]
    assert rejected == ["discipline:underwater-basket-weaving"]


def test_previous_release_tag_skips_prereleases_and_junk():
    tags = ["v1.0.0", "v1.1.0", "v1.2.0-rc1", "v1.2.0", "test-build", "v2.0.0-beta", "v0.9"]
    assert previous_release_tag(tags, "v1.2.0") == "v1.1.0"
    assert previous_release_tag(tags, "v2.0.0") == "v1.2.0"
    assert previous_release_tag(tags, "v1.2.0-rc1") == "v1.1.0"
    assert previous_release_tag(tags, "v0.9") is None
    assert previous_release_tag(["1.0", "1.1"], "1.2") == "1.1"  # no "v" prefix


def test_bump_kind():
    assert bump_kind("v1.4.2", "v2.0.0") == "major"
    assert bump_kind("v1.4.2", "v1.5.0") == "minor"
    assert bump_kind("v1.4.2", "v1.4.3") == "patch"
    assert bump_kind(None, "v1.0.0") == "first release"


def test_unit_and_frame_changes_are_spotted():
    diffs = [
        {"new_path": "src/loads.py", "diff": "-    return m * IN_LB\n+    return m  # N-m now\n+def to_body_frame(v):\n"},
        {"new_path": "README.md", "diff": "+typo fix\n"},
        {"new_path": "include/api.h", "diff": "+int compute(double x);\n"},
    ]
    info = analyse_diffs(diffs)
    assert len(info["unit_lines"]) >= 2
    assert "include/api.h" in info["interface_files"]


def test_render_notes_flags_units_and_marks_generated():
    md = render_notes({"headline": "H", "risk": "high", "units_or_frames_changed": True,
                       "breaking_changes": [{"change": "deg to rad", "who_is_affected": "everyone", "action": "convert"}]},
                      project="g/p", tag="v2.0.0", prev="v1.0.0", compare_url="https://x")
    assert "Units or coordinate frames changed" in md
    assert "deg to rad" in md
    assert "generated-by: contrail" in md


def test_dependency_parsing():
    found = parse_dependency_files({
        "requirements.txt": "aero_loads>=3\n# comment\nnumpy==1.26\n-e git+https://x/y.git#egg=wt-convert\n",
        "package.json": '{"dependencies": {"@team/plots": "^1"}}',
        "pyproject.toml": '[project]\ndependencies = ["scipy>=1", "Mesh-QC"]\n',
        ".gitmodules": '[submodule "x"]\n  path = ext/x\n  url = https://gitlab.test/loads/aero-loads-lib.git\n',
    })
    assert {"aero-loads", "numpy", "wt-convert", "@team/plots", "scipy", "mesh-qc"} <= found["packages"]
    assert "loads/aero-loads-lib" in found["submodules"]


def test_search_ranks_name_matches_and_filters():
    entries = [
        {"id": "a", "name": "Wind tunnel converter", "summary": "csv to hdf5", "tags": {"discipline": ["wind-tunnel"], "type": "tool"}},
        {"id": "b", "name": "Mesh checker", "summary": "cfd mesh quality", "tags": {"discipline": ["cfd"], "type": "script"}},
        {"id": "c", "name": "Loads lib", "summary": "integrate tunnel pressures", "tags": {"discipline": ["loads"], "type": "library"}},
    ]
    idx = SearchIndex(entries)
    _, hits = idx.search("wind tunnel")
    assert hits[0][1]["id"] == "a"
    total, hits = idx.search("", filters={"type": "script"})
    assert total == 1 and hits[0][1]["id"] == "b"
