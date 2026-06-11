# organ-react-flow-blueprint

**STAGE 1 / discovery system (born-clean).**

A pure decider that turns a **Blueprint** — the recommended system shape
produced upstream by `organ-system-blueprint` — into a **BlueprintGraph**: the
React Flow-compatible `{nodes, edges}` structure the interactive blueprint UI
renders directly.

This organ re-absorbs the proven transform logic from discovery-engine's
`app/services/react_flow_blueprint.py` (`transform_recommended_state` + its
`_auto_layout_flowchart` helper) and leaves the monolith wiring behind — no
DB, no Claude, no ORM, no template serialisation. Those are the spine's job.

## Port (connection standard)

| direction | name | type |
|-----------|------|------|
| input | `blueprint` | `Blueprint` |
| output | `graph` | `BlueprintGraph` |

`Blueprint` and `BlueprintGraph` are **proposed** types (see `types.json`) —
the canonical orchestrator vocabulary was unreachable at port time, so they
are vendored here for promotion.

## decide()

```python
from organ import decide

result = decide({"blueprint": {...}})
graph = result["output"]["graph"]   # {"nodes": [...], "edges": [...]}
```

`decide(state, context=None)` is **pure**: deterministic, stdlib-only, no IO.
Every path emits a `graph` port — an empty graph `{"nodes": [], "edges": []}`
on malformed / empty input — so it never produces a confident-wrong diagram.

The interesting work — fetching the blueprint dict, loading questions off the
ORM, serialising into a template — is the spine's responsibility. The organ
is *handed* the blueprint in `state`.

## Layout

The recommended-state flowchart lays out:

- **users** across the top (`y=0`),
- **modules** in the middle (`y=200`), coloured by their dominant theme,
- **data sources** down the left (`x=0`),
- **integrations** down the right (`x=800`),

with edges user→module, module→data-source and module→integration.

## CLI

```bash
echo '{"state": {"blueprint": {...}}}' | python3 organ.py
```

## Conformance

```bash
python3 check_ports.py      # ports.json contract vs the organ
python3 -m pytest -v        # behaviour + purity + ports
```

The `conformance` GitHub Action runs both on every push / PR across Python
3.11–3.13.
