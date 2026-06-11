#!/usr/bin/env python3
"""
React-Flow-Blueprint Organ — extracted transform logic from discovery-engine.

A pure decider that converts blueprint diagram data into React Flow node /
edge structures for the interactive blueprint UI. It takes already-shaped
facts (the system-blueprint ``data`` dict, or a flattened interview) and
returns ``{nodes, edges}`` ready to serialise into the template. It reads
facts and lays out geometry; it never queries the database, calls Claude,
or touches the ORM.

This is the pure core of discovery-engine's
``app/services/react_flow_blueprint.py`` (``transform_recommended_state`` +
``transform_current_state`` + ``transform_sequence_diagram``). The impure
parts are the spine's job:

  * loading the blueprint ``data`` dict (from ``system_blueprint.py``) — the
    organ is *handed* it in ``state``; it never synthesises it,
  * resolving the interviewee participant label from the ORM interview
    (``process_flow._participant_label(job_role, business_function)``) — the
    spine resolves it and hands ``interviewee_label`` in,
  * pulling the interview's questions/answers off the ORM relationship — the
    spine flattens them into a plain ``questions`` list of dicts.

The three concerns map to three operations, selected by ``state.op``:

  op = "recommended_state" -> users + modules + data-sources + integrations
                              flowchart (port of ``transform_recommended_state``)
  op = "current_state"     -> users connect directly to data/integrations,
                              no module layer (port of ``transform_current_state``)
  op = "sequence_diagram"  -> two-participant Q/A sequence diagram
                              (port of ``transform_sequence_diagram``)

Contract (see CONTRACT.md):

  INPUT state (op = "recommended_state" | "current_state"): {
    "op": "...",
    "data": {                       # the system-blueprint data dict
      "primary_users": [{"role": str}, ...],
      "modules": [{"name": str, "themes": [str], "data_sources": [str],
                   "integrations": [str]}, ...],
      "integrations": [{"name": str}, ...]
    }
  }

  INPUT state (op = "sequence_diagram"): {
    "op": "sequence_diagram",
    "interviewee_label": str,       # spine-resolved participant label
    "system_label": str,            # optional; defaults to "Operations"
    "questions": [                  # spine-flattened, sequence order
      {"theme": str, "text": str, "sequence": int,
       "answer": {"text": str, "skipped": bool} | null}, ...
    ]
  }

  INPUT context: not used by any op (organ works with context absent).

  OUTPUT (union over ops, advice only) under "output":
    nodes (array of React Flow node dicts),
    edges (array of React Flow edge dicts)

The organ is pure: all inputs via JSON, no DB/network/clock calls,
deterministic, stdlib-only. Fail-safe on malformed/empty ``state`` or an
unknown ``op`` to an empty ``output`` with low confidence — never a
confident-wrong diagram.
"""
from __future__ import annotations

import json
import os
import sys

# Theme palette — ported verbatim from app/services/react_flow_blueprint.py.
_THEME_COLORS = {
    "process": {"bg": "#dbeafe", "border": "#1e40af", "color": "#1e3a8a"},
    "data_location": {"bg": "#ede9fe", "border": "#5b21b6", "color": "#4c1d95"},
    "pain_point": {"bg": "#fee2e2", "border": "#991b1b", "color": "#7f1d1d"},
    "time_spent": {"bg": "#fef3c7", "border": "#92400e", "color": "#78350f"},
    "business_impact": {"bg": "#dcfce7", "border": "#065f46", "color": "#064e3b"},
    "risk_safety": {"bg": "#fecaca", "border": "#991b1b", "color": "#7f1d1d"},
    "labour_cost": {"bg": "#e0e7ff", "border": "#3730a3", "color": "#312e81"},
}

# Sequence-diagram theme note labels — ported verbatim.
_THEME_LABELS = {
    "process": "Process step",
    "data_location": "Data lookup",
    "pain_point": "Pain point",
    "time_spent": "Time cost",
    "business_impact": "Impact",
    "risk_safety": "Risk / safety",
    "labour_cost": "Labour cost",
}

# Spine constant from process_flow._DEFAULT_SYSTEM_LABEL — baked in so the
# sequence op's label fallback stays faithful and self-contained.
_DEFAULT_SYSTEM_LABEL = "Operations"


def _envelope(output, *, confidence, decision_path, rationale):
    """Standard organ envelope. ``output`` is always a dict (possibly empty
    on the skip / unknown-op paths) so the ports writes-union check holds."""
    return {
        "output": output,
        "rationale": rationale,
        "self_metric": {
            "confidence": confidence,
            "decision_path": decision_path,
        },
    }


# ---------------------------------------------------------------------------
# Layout helpers — pure ports of the private layout functions.
# ---------------------------------------------------------------------------
def _auto_layout_flowchart(users, modules, data_sources, integrations):
    """Auto-layout a flowchart as React Flow nodes and edges (port of
    ``_auto_layout_flowchart``). ``data_sources`` / ``integrations`` are
    {key -> node_id} maps."""
    nodes = []
    edges = []

    user_spacing = 300
    user_start_x = 100
    for i, u in enumerate(users):
        u = u if isinstance(u, dict) else {}
        nodes.append({
            "id": f"U{i}",
            "type": "default",
            "position": {"x": user_start_x + (i * user_spacing), "y": 0},
            "data": {"label": f"👤 {u.get('role', 'User')}", "type": "user"},
            "style": {
                "background": "#e0e7ff",
                "border": "2px solid #3730a3",
                "borderRadius": "20px",
                "padding": "10px",
                "color": "#1e1b4b",
            },
        })

    module_spacing = 250
    module_start_x = 100
    for i, m in enumerate(modules):
        m = m if isinstance(m, dict) else {}
        themes = m.get("themes") or ["process"]
        dominant = themes[0] if themes else "process"
        colors = _THEME_COLORS.get(dominant, _THEME_COLORS["process"])
        nodes.append({
            "id": f"M{i}",
            "type": "default",
            "position": {"x": module_start_x + (i * module_spacing), "y": 200},
            "data": {
                "label": m.get("name", f"Module {i}"),
                "type": "module",
                "theme": dominant,
            },
            "style": {
                "background": colors["bg"],
                "border": f"2px solid {colors['border']}",
                "borderRadius": "8px",
                "padding": "10px",
                "color": colors["color"],
            },
        })
        for j in range(len(users)):
            edges.append({
                "id": f"U{j}-M{i}",
                "source": f"U{j}",
                "target": f"M{i}",
                "type": "smoothstep",
                "animated": False,
            })

    data_y = 400
    data_spacing = 100
    for idx, (key, node_id) in enumerate(data_sources.items()):
        nodes.append({
            "id": node_id,
            "type": "default",
            "position": {"x": 0, "y": data_y + (idx * data_spacing)},
            "data": {"label": f"📄 {key}", "type": "data_source"},
            "style": {
                "background": "#ede9fe",
                "border": "1.5px solid #5b21b6",
                "borderRadius": "50%",
                "padding": "10px",
                "color": "#2e1065",
                "minWidth": "120px",
                "textAlign": "center",
            },
        })

    integ_y = 400
    integ_spacing = 100
    for idx, (key, node_id) in enumerate(integrations.items()):
        nodes.append({
            "id": node_id,
            "type": "default",
            "position": {"x": 800, "y": integ_y + (idx * integ_spacing)},
            "data": {"label": f"🔌 {key}", "type": "integration"},
            "style": {
                "background": "#f1f5f9",
                "border": "1.5px solid #475569",
                "borderRadius": "4px",
                "padding": "10px",
                "color": "#0f172a",
            },
        })

    return nodes, edges


def _auto_layout_sequence(interviewee_label, system_label, questions):
    """Auto-layout a sequence diagram as React Flow nodes and edges (port of
    ``_auto_layout_sequence``). ``questions`` is a list of plain dicts."""
    nodes = []
    edges = []

    for node_id, label in (("I", interviewee_label), ("S", system_label)):
        nodes.append({
            "id": node_id,
            "type": "default",
            "position": {"x": 0 if node_id == "I" else 400, "y": 0},
            "data": {"label": label, "type": "participant"},
            "style": {
                "background": "#e0e7ff",
                "border": "2px solid #3730a3",
                "borderRadius": "8px",
                "padding": "10px",
                "color": "#1e1b4b",
                "fontWeight": "bold",
            },
        })

    y_offset = 100
    step_height = 80

    for idx, q in enumerate(questions):
        q = q if isinstance(q, dict) else {}
        q_id = f"Q{idx}"
        a_id = f"A{idx}"

        theme = (q.get("theme") or "").strip()
        if theme in _THEME_LABELS:
            note_id = f"N{idx}"
            nodes.append({
                "id": note_id,
                "type": "default",
                "position": {"x": 150, "y": y_offset},
                "data": {"label": _THEME_LABELS[theme], "type": "note"},
                "style": {
                    "background": "#fef3c7",
                    "border": "1px solid #92400e",
                    "borderRadius": "4px",
                    "padding": "5px",
                    "fontSize": "0.85em",
                    "color": "#78350f",
                },
            })
            y_offset += 40

        q_text = q.get("text") or ""
        if len(q_text) > 70:
            q_text = q_text[:67] + "..."
        edges.append({
            "id": f"S-{q_id}",
            "source": "S",
            "target": "I",
            "label": q_text,
            "type": "smoothstep",
            "animated": False,
            "style": {"stroke": "#3730a3"},
        })
        y_offset += step_height

        ans = q.get("answer")
        if ans is None:
            a_text = "(no answer yet)"
        elif isinstance(ans, dict) and ans.get("skipped"):
            a_text = "(skipped)"
        else:
            a_text = (ans.get("text") if isinstance(ans, dict) else "") or "(no text)"
            if len(a_text) > 80:
                a_text = a_text[:77] + "..."
        edges.append({
            "id": f"I-{a_id}",
            "source": "I",
            "target": "S",
            "label": a_text,
            "type": "smoothstep",
            "animated": False,
            "style": {"stroke": "#6366f1", "strokeDasharray": "5,5"},
        })
        y_offset += step_height

    return nodes, edges


# ---------------------------------------------------------------------------
# Op deciders — pure ports of the public transform functions.
# ---------------------------------------------------------------------------
def _decide_recommended_state(state: dict) -> dict:
    """Port of ``transform_recommended_state``."""
    data = state.get("data")
    data = data if isinstance(data, dict) else {}
    users = data.get("primary_users") or []
    modules = data.get("modules") or []

    data_sources: dict = {}
    for m in modules:
        m = m if isinstance(m, dict) else {}
        for src in m.get("data_sources") or []:
            key = (src or "").strip()
            if key and key not in data_sources:
                data_sources[key] = f"D{len(data_sources)}"

    integrations: dict = {}
    for integ in data.get("integrations") or []:
        key = (integ.get("name") if isinstance(integ, dict) else "") or ""
        key = key.strip()
        if key and key not in integrations:
            integrations[key] = f"I{len(integrations)}"
    for m in modules:
        m = m if isinstance(m, dict) else {}
        for integ in m.get("integrations") or []:
            key = (integ or "").strip()
            if key and key not in integrations:
                integrations[key] = f"I{len(integrations)}"

    nodes, edges = _auto_layout_flowchart(users, modules, data_sources, integrations)

    for i, m in enumerate(modules):
        m = m if isinstance(m, dict) else {}
        for src in m.get("data_sources") or []:
            src = (src or "").strip()
            if src in data_sources:
                edges.append({
                    "id": f"{data_sources[src]}-M{i}",
                    "source": data_sources[src],
                    "target": f"M{i}",
                    "type": "smoothstep",
                    "animated": False,
                })
        for integ in m.get("integrations") or []:
            integ = (integ or "").strip()
            if integ in integrations:
                edges.append({
                    "id": f"M{i}-{integrations[integ]}",
                    "source": f"M{i}",
                    "target": integrations[integ],
                    "type": "smoothstep",
                    "animated": False,
                })

    return _envelope(
        {"nodes": nodes, "edges": edges},
        confidence=1.0,
        decision_path="recommended_state",
        rationale=(
            f"Recommended-state flowchart laid out: {len(nodes)} node(s), "
            f"{len(edges)} edge(s)."
        ),
    )


def _decide_current_state(state: dict) -> dict:
    """Port of ``transform_current_state`` — no module layer; users connect
    directly to themed data-sources and integrations."""
    data = state.get("data")
    data = data if isinstance(data, dict) else {}
    users = data.get("primary_users") or []
    modules = data.get("modules") or []
    top_integrations = data.get("integrations") or []

    data_source_theme: dict = {}
    for m in modules:
        m = m if isinstance(m, dict) else {}
        themes = m.get("themes") or ["process"]
        dominant = themes[0] if themes else "process"
        for src in m.get("data_sources") or []:
            key = (src or "").strip()
            if key and key not in data_source_theme:
                data_source_theme[key] = dominant

    data_sources: dict = {}
    for key in data_source_theme.keys():
        data_sources[key] = f"D{len(data_sources)}"

    integrations: dict = {}
    for integ in top_integrations:
        if not isinstance(integ, dict):
            continue
        key = (integ.get("name") or "").strip()
        if key and key not in integrations:
            integrations[key] = f"I{len(integrations)}"
    for m in modules:
        m = m if isinstance(m, dict) else {}
        for integ in m.get("integrations") or []:
            key = (integ or "").strip()
            if key and key not in integrations:
                integrations[key] = f"I{len(integrations)}"

    nodes = []
    edges = []

    user_spacing = 300
    user_start_x = 200
    for i, u in enumerate(users):
        u = u if isinstance(u, dict) else {}
        nodes.append({
            "id": f"U{i}",
            "type": "default",
            "position": {"x": user_start_x + (i * user_spacing), "y": 0},
            "data": {"label": f"👤 {u.get('role', 'User')}", "type": "user"},
            "style": {
                "background": "#e0e7ff",
                "border": "2px solid #3730a3",
                "borderRadius": "20px",
                "padding": "10px",
                "color": "#1e1b4b",
            },
        })

    data_y = 200
    data_spacing = 100
    for idx, (key, node_id) in enumerate(data_sources.items()):
        theme = data_source_theme.get(key, "process")
        colors = _THEME_COLORS.get(theme, _THEME_COLORS["process"])
        nodes.append({
            "id": node_id,
            "type": "default",
            "position": {"x": 0, "y": data_y + (idx * data_spacing)},
            "data": {"label": f"📄 {key}", "type": "data_source"},
            "style": {
                "background": colors["bg"],
                "border": f"2px solid {colors['border']}",
                "borderRadius": "50%",
                "padding": "10px",
                "color": colors["color"],
                "minWidth": "120px",
                "textAlign": "center",
            },
        })

    integ_y = 200
    integ_spacing = 100
    for idx, (key, node_id) in enumerate(integrations.items()):
        nodes.append({
            "id": node_id,
            "type": "default",
            "position": {"x": 800, "y": integ_y + (idx * integ_spacing)},
            "data": {"label": f"🔌 {key}", "type": "integration"},
            "style": {
                "background": "#f1f5f9",
                "border": "1.5px solid #475569",
                "borderRadius": "4px",
                "padding": "10px",
                "color": "#0f172a",
            },
        })

    for i in range(len(users)):
        for node_id in data_sources.values():
            edges.append({
                "id": f"U{i}-{node_id}",
                "source": f"U{i}",
                "target": node_id,
                "type": "smoothstep",
                "animated": False,
            })
        for node_id in integrations.values():
            edges.append({
                "id": f"U{i}-{node_id}",
                "source": f"U{i}",
                "target": node_id,
                "type": "smoothstep",
                "animated": False,
            })

    return _envelope(
        {"nodes": nodes, "edges": edges},
        confidence=1.0,
        decision_path="current_state",
        rationale=(
            f"Current-state flowchart laid out: {len(nodes)} node(s), "
            f"{len(edges)} edge(s)."
        ),
    )


def _decide_sequence_diagram(state: dict) -> dict:
    """Port of ``transform_sequence_diagram`` — two-participant Q/A flow.
    The interviewee label is spine-resolved and handed in; questions are a
    spine-flattened list of dicts."""
    label = state.get("interviewee_label")
    label = label if isinstance(label, str) and label.strip() else "Interviewee"
    sys_label = state.get("system_label")
    sys_label = (sys_label or _DEFAULT_SYSTEM_LABEL).strip() or _DEFAULT_SYSTEM_LABEL

    questions = list(state.get("questions") or [])
    questions.sort(key=lambda q: (q.get("sequence", 0) if isinstance(q, dict) else 0) or 0)

    if not questions:
        output = {
            "nodes": [
                {
                    "id": "placeholder",
                    "type": "default",
                    "position": {"x": 200, "y": 100},
                    "data": {"label": "No questions answered yet", "type": "note"},
                    "style": {
                        "background": "#fef3c7",
                        "border": "1px solid #92400e",
                        "padding": "10px",
                        "color": "#78350f",
                    },
                }
            ],
            "edges": [],
        }
        return _envelope(
            output,
            confidence=1.0,
            decision_path="sequence_diagram_empty",
            rationale="No questions yet — emitted placeholder sequence diagram.",
        )

    nodes, edges = _auto_layout_sequence(label, sys_label, questions)
    return _envelope(
        {"nodes": nodes, "edges": edges},
        confidence=1.0,
        decision_path="sequence_diagram",
        rationale=(
            f"Sequence diagram laid out for {len(questions)} question(s): "
            f"{len(nodes)} node(s), {len(edges)} edge(s)."
        ),
    )


def decide(state: dict, context: dict | None = None) -> dict:
    """Route a react-flow-blueprint transform on ``state.op``. Pure,
    deterministic, fail-safe to an empty ``output`` (never a
    confident-wrong diagram)."""
    try:
        if not isinstance(state, dict) or not state:
            return _envelope(
                {},
                confidence=0.3,
                decision_path="empty_state",
                rationale="No state supplied — nothing to lay out.",
            )
        op = state.get("op")
        if op == "recommended_state":
            return _decide_recommended_state(state)
        if op == "current_state":
            return _decide_current_state(state)
        if op == "sequence_diagram":
            return _decide_sequence_diagram(state)
        return _envelope(
            {},
            confidence=0.2,
            decision_path="unknown_op",
            rationale=(
                f"Unknown op {op!r} — expected one of recommended_state / "
                "current_state / sequence_diagram. No diagram produced."
            ),
        )
    except Exception as e:  # noqa: BLE001 — fail-safe to no-decision
        return _envelope(
            {},
            confidence=0.0,
            decision_path="decision_error",
            rationale=f"Organ error ({e}) — failing safe to no diagram.",
        )


def main() -> int:
    path = os.environ.get("ORGAN_INPUT")
    raw = open(path).read() if path else sys.stdin.read()
    try:
        payload = json.loads(raw)
        state = payload["state"]
    except Exception as e:
        print(json.dumps({"error": f"invalid input: {e}"}), file=sys.stderr)
        return 1
    print(json.dumps(decide(state, payload.get("context")), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
