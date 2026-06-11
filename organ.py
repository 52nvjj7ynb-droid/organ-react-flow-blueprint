#!/usr/bin/env python3
"""
React-Flow-Blueprint Organ — STAGE 1 / discovery system (born-clean).

A pure decider that converts a **Blueprint** (the recommended system shape
produced upstream by organ-system-blueprint) into a **BlueprintGraph** — the
React Flow-compatible ``{nodes, edges}`` structure the interactive blueprint
UI renders directly.

This is the pure core re-absorbed from discovery-engine's
``app/services/react_flow_blueprint.py`` (``transform_recommended_state`` +
its ``_auto_layout_flowchart`` helper). The monolith wiring is left behind:

  * loading the blueprint dict (from ``system_blueprint.py``) — the organ is
    *handed* it in ``state.blueprint``; it never synthesises it,
  * serialising the result into a Jinja template — the spine's job,
  * any DB / Claude / ORM access — none happens here.

Per the connection standard (CONNECTORS.md) the single port pair is:

  inputs  : [{name: "blueprint", type: "Blueprint"}]
  outputs : [{name: "graph",     type: "BlueprintGraph"}]

INPUT state: {
  "blueprint": {                       # type Blueprint
    "primary_users": [{"role": str}, ...],
    "modules": [{"name": str, "themes": [str], "data_sources": [str],
                 "integrations": [str]}, ...],
    "integrations": [{"name": str}, ...]
  }
}

INPUT context: not used (organ works with context absent).

OUTPUT (under "output"):
  graph (BlueprintGraph): {
    "nodes": [ {id, type, position, data, style}, ... ],
    "edges": [ {id, source, target, type, animated, ...}, ... ]
  }

The organ is pure: all inputs via JSON, no DB/network/clock calls,
deterministic, stdlib-only. Every code path emits a ``graph`` port (an empty
graph on malformed / empty input), so the output port set is stable and the
ports writes-union is an exact match — never a confident-wrong diagram.
"""
from __future__ import annotations

import json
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

_EMPTY_GRAPH = {"nodes": [], "edges": []}


def _envelope(graph, *, confidence, decision_path, rationale):
    """Standard organ envelope. ``output`` always carries the ``graph`` port
    (possibly an empty graph) so the ports writes-union check is an exact
    match on every path."""
    return {
        "output": {"graph": graph},
        "rationale": rationale,
        "self_metric": {
            "confidence": confidence,
            "decision_path": decision_path,
        },
    }


# ---------------------------------------------------------------------------
# Layout helper — pure port of the private ``_auto_layout_flowchart``.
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
            "data": {"label": f"\U0001f464 {u.get('role', 'User')}", "type": "user"},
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
            "data": {"label": f"\U0001f4c4 {key}", "type": "data_source"},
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
            "data": {"label": f"\U0001f50c {key}", "type": "integration"},
            "style": {
                "background": "#f1f5f9",
                "border": "1.5px solid #475569",
                "borderRadius": "4px",
                "padding": "10px",
                "color": "#0f172a",
            },
        })

    return nodes, edges


# ---------------------------------------------------------------------------
# Pure decider — Blueprint -> BlueprintGraph.
# ---------------------------------------------------------------------------
def decide(state: dict, context: dict | None = None) -> dict:
    """Transform a Blueprint into a BlueprintGraph (React Flow nodes/edges).

    Pure port of ``react_flow_blueprint.transform_recommended_state`` — the
    canonical Blueprint -> graph transform (the recommended system shape laid
    out as users -> modules -> data-sources / integrations).

    Pure, deterministic, fail-safe: malformed / empty ``state`` yields an
    empty graph (never a confident-wrong diagram).
    """
    try:
        if not isinstance(state, dict) or not state:
            return _envelope(
                dict(_EMPTY_GRAPH),
                confidence=0.3,
                decision_path="empty_state",
                rationale="No state supplied — emitted empty graph.",
            )

        blueprint = state.get("blueprint")
        if not isinstance(blueprint, dict):
            return _envelope(
                dict(_EMPTY_GRAPH),
                confidence=0.3,
                decision_path="no_blueprint",
                rationale="No blueprint in state — emitted empty graph.",
            )

        users = blueprint.get("primary_users") or []
        modules = blueprint.get("modules") or []

        # Build data-source and integration {key -> node_id} maps.
        data_sources: dict = {}
        for m in modules:
            m = m if isinstance(m, dict) else {}
            for src in m.get("data_sources") or []:
                key = (src or "").strip()
                if key and key not in data_sources:
                    data_sources[key] = f"D{len(data_sources)}"

        integrations: dict = {}
        for integ in blueprint.get("integrations") or []:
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

        nodes, edges = _auto_layout_flowchart(
            users, modules, data_sources, integrations
        )

        # Module -> data-source and module -> integration edges.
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
            decision_path="blueprint_graph",
            rationale=(
                f"Blueprint laid out as graph: {len(nodes)} node(s), "
                f"{len(edges)} edge(s)."
            ),
        )
    except Exception as exc:  # noqa: BLE001 — fail-safe, never raise.
        return _envelope(
            dict(_EMPTY_GRAPH),
            confidence=0.0,
            decision_path="error",
            rationale=f"Transform failed safe to empty graph: {exc!r}",
        )


def _main() -> int:
    """CLI: read {"state": ..., "context": ...} JSON on stdin, print the
    envelope JSON on stdout. Used by the conformance harness."""
    try:
        payload = json.load(sys.stdin)
    except Exception:
        payload = {}
    state = payload.get("state") if isinstance(payload, dict) else None
    context = payload.get("context") if isinstance(payload, dict) else None
    print(json.dumps(decide(state or {}, context), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
