# organ-react-flow-blueprint

A pure decider organ that transforms discovery-engine blueprint data into
[React Flow](https://reactflow.dev/) node / edge structures for the
interactive blueprint UI. Extracted from
`app/services/react_flow_blueprint.py`.

It is multi-op — `decide(state, context)` dispatches on `state.op`:

- `recommended_state` — users + modules + data-sources + integrations flowchart
- `current_state` — users connect directly to data/integrations (no module layer)
- `sequence_diagram` — two-participant Q/A sequence diagram

See [CONTRACT.md](CONTRACT.md) for the full port contract and the spine
boundary.

## Run

```bash
echo '{"state": {"op": "recommended_state", "data": {"primary_users": [], "modules": [], "integrations": []}}}' | python3 organ.py
# or
ORGAN_INPUT=samples/sequence_diagram.json python3 organ.py
```

## Connection standard

`ports.json` declares the organ's typed inputs/outputs per the orchestrator
connection standard; `types.json` is the type vocabulary. `check_ports.py`
asserts ports parse, every type is known, `decide()` reads every declared
input, and the union of produced outputs equals the declared output set. CI
runs it in [`.github/workflows/conformance.yml`](.github/workflows/conformance.yml).

> **Vendored `types.json`.** The canonical vocabulary lives at
> `Data-Flow-Advisory/orchestrator@feat/drift-gate/types.json`, which returned
> 404 at build time (2026-06-11). `types.json` here vendors the JSON-primitive
> subset the ports use; reconcile against the canonical file when reachable.

## Test

```bash
python3 check_ports.py
python3 -m pytest -v
```
