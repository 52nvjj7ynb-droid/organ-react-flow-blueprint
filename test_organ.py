"""Tests for organ-react-flow-blueprint (STAGE 1 born-clean).

The organ ports ``transform_recommended_state`` from discovery-engine's
``app/services/react_flow_blueprint.py`` as a pure Blueprint -> BlueprintGraph
decider. Tests cover the faithful transform, fail-safe paths, purity, and the
ports contract.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

import organ

HERE = os.path.dirname(os.path.abspath(__file__))

BLUEPRINT = {
    "primary_users": [{"role": "Shift Planner"}, {"role": "Yard Operative"}],
    "modules": [
        {
            "name": "Berth Scheduler",
            "themes": ["process"],
            "data_sources": ["Tide tables", "Vessel manifest"],
            "integrations": ["Port Authority API"],
        },
        {
            "name": "Cargo Tracker",
            "themes": ["data_location"],
            "data_sources": ["Vessel manifest"],
            "integrations": ["Customs EDI"],
        },
    ],
    "integrations": [{"name": "Port Authority API"}],
}


def _graph(result):
    assert "output" in result
    assert set(result["output"].keys()) == {"graph"}
    return result["output"]["graph"]


# ---------------------------------------------------------------------------
# Envelope + port shape
# ---------------------------------------------------------------------------
def test_envelope_shape():
    result = organ.decide({"blueprint": BLUEPRINT})
    assert set(result.keys()) == {"output", "rationale", "self_metric"}
    assert set(result["self_metric"].keys()) == {"confidence", "decision_path"}


def test_graph_has_nodes_and_edges():
    graph = _graph(organ.decide({"blueprint": BLUEPRINT}))
    assert set(graph.keys()) == {"nodes", "edges"}
    assert isinstance(graph["nodes"], list)
    assert isinstance(graph["edges"], list)


# ---------------------------------------------------------------------------
# Faithful transform behaviour
# ---------------------------------------------------------------------------
def test_users_become_user_nodes():
    graph = _graph(organ.decide({"blueprint": BLUEPRINT}))
    users = [n for n in graph["nodes"] if n["data"]["type"] == "user"]
    assert len(users) == 2
    assert users[0]["id"] == "U0"
    assert "Shift Planner" in users[0]["data"]["label"]


def test_modules_become_module_nodes_with_dominant_theme():
    graph = _graph(organ.decide({"blueprint": BLUEPRINT}))
    modules = [n for n in graph["nodes"] if n["data"]["type"] == "module"]
    assert len(modules) == 2
    assert modules[0]["data"]["label"] == "Berth Scheduler"
    assert modules[0]["data"]["theme"] == "process"
    assert modules[1]["data"]["theme"] == "data_location"


def test_data_sources_deduplicated():
    # "Vessel manifest" appears in both modules -> one data-source node.
    graph = _graph(organ.decide({"blueprint": BLUEPRINT}))
    ds = [n for n in graph["nodes"] if n["data"]["type"] == "data_source"]
    labels = sorted(n["data"]["label"] for n in ds)
    # Tide tables + Vessel manifest, deduped.
    assert len(ds) == 2
    assert any("Vessel manifest" in lbl for lbl in labels)


def test_integrations_collected_from_top_and_modules():
    graph = _graph(organ.decide({"blueprint": BLUEPRINT}))
    integ = [n for n in graph["nodes"] if n["data"]["type"] == "integration"]
    labels = sorted(n["data"]["label"] for n in integ)
    # Port Authority API (top + module, deduped) + Customs EDI.
    assert len(integ) == 2
    assert any("Customs EDI" in lbl for lbl in labels)


def test_user_to_module_edges_exist():
    graph = _graph(organ.decide({"blueprint": BLUEPRINT}))
    um = [e for e in graph["edges"] if e["id"].startswith("U") and "-M" in e["id"]]
    # 2 users x 2 modules = 4 user->module edges.
    assert len(um) == 4


def test_module_to_integration_edge():
    graph = _graph(organ.decide({"blueprint": BLUEPRINT}))
    mi = [
        e
        for e in graph["edges"]
        if e["source"].startswith("M") and e["target"].startswith("I")
    ]
    assert mi  # at least one module->integration edge


def test_unknown_theme_falls_back_to_process_palette():
    bp = {
        "primary_users": [],
        "modules": [{"name": "X", "themes": ["bogus"]}],
        "integrations": [],
    }
    graph = _graph(organ.decide({"blueprint": bp}))
    mod = [n for n in graph["nodes"] if n["data"]["type"] == "module"][0]
    # process palette background
    assert mod["style"]["background"] == "#dbeafe"


# ---------------------------------------------------------------------------
# Fail-safe paths — every path still emits the graph port
# ---------------------------------------------------------------------------
def test_empty_state_emits_empty_graph():
    graph = _graph(organ.decide({}))
    assert graph == {"nodes": [], "edges": []}


def test_no_blueprint_emits_empty_graph():
    graph = _graph(organ.decide({"foo": "bar"}))
    assert graph == {"nodes": [], "edges": []}


def test_blueprint_wrong_type_emits_empty_graph():
    for bad in (None, "x", 5, []):
        graph = _graph(organ.decide({"blueprint": bad}))
        assert graph == {"nodes": [], "edges": []}


def test_malformed_members_do_not_crash():
    bp = {
        "primary_users": ["not-a-dict", {"role": "Ok"}],
        "modules": ["x", {"name": "M"}],
        "integrations": ["y"],
    }
    graph = _graph(organ.decide({"blueprint": bp}))
    assert isinstance(graph["nodes"], list)


def test_none_state_is_safe():
    graph = _graph(organ.decide(None))
    assert graph == {"nodes": [], "edges": []}


# ---------------------------------------------------------------------------
# Purity / determinism
# ---------------------------------------------------------------------------
def test_deterministic():
    a = organ.decide({"blueprint": BLUEPRINT})
    b = organ.decide({"blueprint": BLUEPRINT})
    assert a == b


def test_input_not_mutated():
    import copy

    snapshot = copy.deepcopy(BLUEPRINT)
    organ.decide({"blueprint": BLUEPRINT})
    assert BLUEPRINT == snapshot


def test_context_ignored():
    a = organ.decide({"blueprint": BLUEPRINT})
    b = organ.decide({"blueprint": BLUEPRINT}, {"anything": 1})
    assert a == b


# ---------------------------------------------------------------------------
# Samples load + transform
# ---------------------------------------------------------------------------
def test_samples_round_trip():
    import glob

    for path in glob.glob(os.path.join(HERE, "samples", "*.json")):
        with open(path, encoding="utf-8") as fh:
            payload = json.load(fh)
        graph = _graph(organ.decide(payload.get("state") or {}))
        assert set(graph.keys()) == {"nodes", "edges"}


# ---------------------------------------------------------------------------
# Ports contract (subprocess so a failure surfaces as a test failure too)
# ---------------------------------------------------------------------------
def test_check_ports_passes():
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "check_ports.py")],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"check_ports failed:\n{proc.stdout}\n{proc.stderr}"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def test_cli_stdin_stdout():
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "organ.py")],
        input=json.dumps({"state": {"blueprint": BLUEPRINT}}),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    out = json.loads(proc.stdout)
    assert "graph" in out["output"]
