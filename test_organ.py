"""Tests for the react-flow-blueprint organ + its ports-conformance check."""
import json
import os
import subprocess
import sys

import organ

HERE = os.path.dirname(os.path.abspath(__file__))

RECOMMENDED = {
    "op": "recommended_state",
    "data": {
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
    },
}

CURRENT = {
    "op": "current_state",
    "data": {
        "primary_users": [{"role": "Shift Planner"}],
        "modules": [
            {
                "name": "Berth Scheduler",
                "themes": ["pain_point"],
                "data_sources": ["Whiteboard", "Spreadsheet"],
                "integrations": ["Email"],
            }
        ],
        "integrations": [{"name": "Email"}],
    },
}

SEQUENCE = {
    "op": "sequence_diagram",
    "interviewee_label": "Shift Planner (Operations)",
    "system_label": "Operations",
    "questions": [
        {"sequence": 1, "theme": "process", "text": "How do you plan?",
         "answer": {"text": "I check the tide tables.", "skipped": False}},
        {"sequence": 2, "theme": "pain_point", "text": "Where does it break?",
         "answer": None},
        {"sequence": 3, "theme": "time_spent", "text": "How long?",
         "answer": {"text": "", "skipped": True}},
    ],
}


# --- envelope shape ---------------------------------------------------

def _assert_envelope(result):
    assert set(result) == {"output", "rationale", "self_metric"}
    assert isinstance(result["output"], dict)
    assert isinstance(result["rationale"], str) and result["rationale"]
    sm = result["self_metric"]
    assert 0.0 <= sm["confidence"] <= 1.0
    assert isinstance(sm["decision_path"], str)


def test_envelope_on_every_path():
    for state in (None, {}, {"op": "nope"}, RECOMMENDED, CURRENT, SEQUENCE,
                  {"op": "sequence_diagram", "questions": []}):
        _assert_envelope(organ.decide(state))


# --- recommended_state op ---------------------------------------------

def test_recommended_state_outputs_nodes_and_edges():
    out = organ.decide(RECOMMENDED)["output"]
    assert set(out) == {"nodes", "edges"}
    assert isinstance(out["nodes"], list) and isinstance(out["edges"], list)
    # 2 users + 2 modules + 2 data sources (Vessel manifest dedup'd) +
    # 2 integrations = 8 nodes
    ids = {n["id"] for n in out["nodes"]}
    assert {"U0", "U1", "M0", "M1"} <= ids
    # module/integration edges present
    assert any(e["source"] == "M0" for e in out["edges"])


def test_recommended_state_dedups_shared_data_source():
    out = organ.decide(RECOMMENDED)["output"]
    data_labels = [n["data"]["label"] for n in out["nodes"]
                   if n["data"].get("type") == "data_source"]
    # "Vessel manifest" appears in two modules but is a single node
    assert data_labels.count("📄 Vessel manifest") == 1


def test_recommended_state_theme_color_applied():
    out = organ.decide(RECOMMENDED)["output"]
    m0 = next(n for n in out["nodes"] if n["id"] == "M0")
    assert m0["data"]["theme"] == "process"
    assert "#1e40af" in m0["style"]["border"]


# --- current_state op -------------------------------------------------

def test_current_state_has_no_module_nodes():
    out = organ.decide(CURRENT)["output"]
    assert set(out) == {"nodes", "edges"}
    assert all(not n["id"].startswith("M") for n in out["nodes"])
    # user connects directly to data sources + integration
    assert any(e["source"] == "U0" for e in out["edges"])


def test_current_state_data_source_theme_color():
    out = organ.decide(CURRENT)["output"]
    ds = [n for n in out["nodes"] if n["data"].get("type") == "data_source"]
    # pain_point theme -> red palette border
    assert all("#991b1b" in n["style"]["border"] for n in ds)


# --- sequence_diagram op ----------------------------------------------

def test_sequence_diagram_participants_and_arrows():
    out = organ.decide(SEQUENCE)["output"]
    assert set(out) == {"nodes", "edges"}
    ids = {n["id"] for n in out["nodes"]}
    assert {"I", "S"} <= ids
    # 3 questions -> 3 question arrows + 3 answer arrows
    assert len([e for e in out["edges"] if e["source"] == "S"]) == 3
    assert len([e for e in out["edges"] if e["source"] == "I"]) == 3


def test_sequence_diagram_answer_states():
    out = organ.decide(SEQUENCE)["output"]
    answer_labels = [e["label"] for e in out["edges"] if e["source"] == "I"]
    assert "(no answer yet)" in answer_labels   # answer is None
    assert "(skipped)" in answer_labels          # skipped=True


def test_sequence_diagram_sorts_by_sequence():
    shuffled = {
        "op": "sequence_diagram",
        "interviewee_label": "X",
        "questions": [
            {"sequence": 2, "text": "second", "answer": None},
            {"sequence": 1, "text": "first", "answer": None},
        ],
    }
    out = organ.decide(shuffled)["output"]
    q_labels = [e["label"] for e in out["edges"] if e["source"] == "S"]
    assert q_labels == ["first", "second"]


def test_sequence_diagram_empty_placeholder():
    out = organ.decide({"op": "sequence_diagram", "questions": []})["output"]
    assert out["edges"] == []
    assert out["nodes"][0]["id"] == "placeholder"


def test_sequence_diagram_default_system_label():
    out = organ.decide({"op": "sequence_diagram", "interviewee_label": "X",
                        "questions": [{"sequence": 1, "text": "q", "answer": None}]})["output"]
    s_node = next(n for n in out["nodes"] if n["id"] == "S")
    assert s_node["data"]["label"] == "Operations"


def test_sequence_diagram_missing_interviewee_label():
    out = organ.decide({"op": "sequence_diagram",
                        "questions": [{"sequence": 1, "text": "q", "answer": None}]})["output"]
    i_node = next(n for n in out["nodes"] if n["id"] == "I")
    assert i_node["data"]["label"] == "Interviewee"


def test_sequence_diagram_long_text_truncated():
    long_q = "x" * 200
    out = organ.decide({"op": "sequence_diagram", "interviewee_label": "X",
                        "questions": [{"sequence": 1, "text": long_q, "answer": None}]})["output"]
    q_edge = next(e for e in out["edges"] if e["source"] == "S")
    assert q_edge["label"].endswith("...") and len(q_edge["label"]) == 70


# --- fail-safe --------------------------------------------------------

def test_unknown_op_makes_no_diagram():
    r = organ.decide({"op": "bogus"})
    assert r["output"] == {}
    assert r["self_metric"]["confidence"] < 0.5


def test_empty_state_is_safe():
    r = organ.decide({})
    assert r["output"] == {}
    assert r["self_metric"]["decision_path"] == "empty_state"


def test_none_state_is_safe():
    assert organ.decide(None)["output"] == {}


def test_deterministic():
    assert organ.decide(RECOMMENDED) == organ.decide(RECOMMENDED)


# --- ports conformance -------------------------------------------------

def test_check_ports_passes():
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "check_ports.py")],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_ports_json_inputs_are_all_read():
    with open(os.path.join(HERE, "ports.json")) as f:
        ports = json.load(f)
    with open(os.path.join(HERE, "organ.py")) as f:
        src = f.read()
    for spec in ports["inputs"]:
        assert f'state.get("{spec["name"]}"' in src, spec["name"]


def test_ports_outputs_match_observed_union():
    with open(os.path.join(HERE, "ports.json")) as f:
        ports = json.load(f)
    declared = {s["name"] for s in ports["outputs"]}
    observed = set()
    for state in (RECOMMENDED, CURRENT, SEQUENCE):
        observed |= set(organ.decide(state)["output"].keys())
    assert observed == declared


def test_cli_roundtrip():
    payload = json.dumps({"state": RECOMMENDED})
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "organ.py")],
        input=payload,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert "nodes" in out["output"] and "edges" in out["output"]
