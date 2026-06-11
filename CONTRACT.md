# organ-react-flow-blueprint — Contract

STAGE 1 / discovery system, born-clean. Pure `Blueprint -> BlueprintGraph`
transform re-absorbed from discovery-engine's
`app/services/react_flow_blueprint.py::transform_recommended_state`.

## Ports

```json
{
  "inputs":  [{ "name": "blueprint", "type": "Blueprint",      "required": true }],
  "outputs": [{ "name": "graph",     "type": "BlueprintGraph" }]
}
```

## Input — `state.blueprint` (type `Blueprint`)

```jsonc
{
  "blueprint": {
    "primary_users": [{ "role": "Shift Planner" }],
    "modules": [
      {
        "name": "Berth Scheduler",
        "themes": ["process"],            // dominant theme = themes[0]
        "data_sources": ["Tide tables"],
        "integrations": ["Port Authority API"]
      }
    ],
    "integrations": [{ "name": "Port Authority API" }]
  }
}
```

`context` is **not** read by this organ — it works with `context` absent.

## Output — `output.graph` (type `BlueprintGraph`)

```jsonc
{
  "output": {
    "graph": {
      "nodes": [ { "id": "U0", "type": "default", "position": {"x":100,"y":0},
                   "data": {...}, "style": {...} }, ... ],
      "edges": [ { "id": "U0-M0", "source": "U0", "target": "M0",
                   "type": "smoothstep", "animated": false }, ... ]
    }
  },
  "rationale": "Blueprint laid out as graph: N node(s), M edge(s).",
  "self_metric": { "confidence": 1.0, "decision_path": "blueprint_graph" }
}
```

Node `data.type` ∈ `{user, module, data_source, integration}`. Module nodes
carry `data.theme` and are coloured from the (verbatim-ported) theme palette;
an unknown theme falls back to the `process` palette.

## Guarantees

- **Pure** — deterministic, stdlib-only, no DB / network / clock / Claude.
- **Input never mutated.**
- **Fail-safe** — empty / non-dict `state`, missing or non-dict `blueprint`,
  or any internal error yields an empty graph `{"nodes": [], "edges": []}`
  with low confidence. Never raises, never emits a confident-wrong diagram.
- **Stable output port set** — every path emits exactly the `graph` port, so
  the ports writes-union is an exact match (`check_ports.py`).

## What stays on the spine (left behind from the monolith)

- Building the blueprint dict from `system_blueprint.py`.
- Loading the interview / questions off the ORM.
- Serialising the graph into the Jinja template.
- The `current_state` and `sequence_diagram` views — those consume different
  inputs (a current-state layout of the same data; an interview's Q/A flow)
  and are **not** `Blueprint -> graph`. They belong in sibling organs if
  promoted to the discovery system.
