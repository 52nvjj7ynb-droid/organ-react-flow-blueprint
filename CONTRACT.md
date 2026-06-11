# organ-react-flow-blueprint — Contract

Pure decider that lays out blueprint diagram data as React Flow nodes/edges.
Extracted from discovery-engine's `app/services/react_flow_blueprint.py`
(`transform_recommended_state` + `transform_current_state` +
`transform_sequence_diagram`). It reads already-shaped facts and returns
geometry; it never queries the DB, calls Claude, or touches the ORM.

## Operations (`state.op`)

| op | source fn | input | output |
|----|-----------|-------|--------|
| `recommended_state` | `transform_recommended_state` | `data` dict | `{nodes, edges}` |
| `current_state` | `transform_current_state` | `data` dict | `{nodes, edges}` |
| `sequence_diagram` | `transform_sequence_diagram` | `interviewee_label`, `system_label`, `questions` | `{nodes, edges}` |

## Inputs (union over ops)

| name | type | required | notes |
|------|------|----------|-------|
| `op` | string | yes | discriminator |
| `data` | object | no | system-blueprint data dict (`primary_users`, `modules`, `integrations`); used by `recommended_state` / `current_state` |
| `interviewee_label` | string | no | spine-resolved participant label (default `"Interviewee"`); `sequence_diagram` |
| `system_label` | string | no | defaults to `"Operations"`; `sequence_diagram` |
| `questions` | array | no | spine-flattened `[{theme, text, sequence, answer:{text,skipped}}]`; `sequence_diagram` |

## Outputs (union over ops)

| name | type | notes |
|------|------|-------|
| `nodes` | array | React Flow node dicts (`id`, `type`, `position`, `data`, `style`) |
| `edges` | array | React Flow edge dicts (`id`, `source`, `target`, `type`, ...) |

Per-node/per-edge inner keys are intentionally NOT ports — only the top-level
`output` keys are.

## Spine boundary (what the organ is NOT)

- Loading the blueprint `data` dict (`system_blueprint.py`) — handed in.
- Resolving the interviewee label from the ORM interview
  (`process_flow._participant_label(job_role, business_function)`) — handed in
  as `interviewee_label`.
- Pulling questions/answers off the ORM relationship — handed in flattened.

## Envelope

`decide(state, context)` returns `{output, rationale, self_metric:{confidence,
decision_path}}`. Pure, deterministic, stdlib-only. Fail-safe to an empty
`output` on malformed/empty `state` or an unknown `op`.
