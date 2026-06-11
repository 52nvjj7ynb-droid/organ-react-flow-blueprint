#!/usr/bin/env python3
"""
Ports conformance check for organ-react-flow-blueprint.

Verifies the declared ports.json contract against the actual organ code +
behaviour. This is a SINGLE-PORT organ (blueprint -> graph), so the check is
an exact-match on both sides:

  INPUTS  — every name the organ reads off ``state`` (``state.get("x")`` or
            ``state["x"]``) must equal exactly the set of declared input
            ports. Reads off a sub-object (e.g. ``blueprint.get("modules")``)
            are NOT ports — only reads anchored on the ``state`` parameter
            count.

  OUTPUTS — running ``decide`` over every sample plus a synthetic
            empty-state call, the union of keys in ``result["output"]`` must
            equal exactly the set of declared output ports. Because every
            code path emits the same ``graph`` port, this union is stable and
            the equality is exact.

Exit non-zero (AMBIGUOUS / MISMATCH) on any divergence.
"""
from __future__ import annotations

import ast
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _fail(msg: str) -> None:
    print(f"check_ports: FAIL — {msg}")
    sys.exit(1)


def _load_ports() -> tuple[set[str], set[str]]:
    with open(os.path.join(HERE, "ports.json"), encoding="utf-8") as fh:
        ports = json.load(fh)
    declared_in = {p["name"] for p in ports.get("inputs", [])}
    declared_out = {p["name"] for p in ports.get("outputs", [])}
    return declared_in, declared_out


def _state_reads(organ_path: str) -> set[str]:
    """Static scan: collect literal keys read off the ``state`` parameter.

    Matches ``state.get("x"[, ...])`` and ``state["x"]`` where the receiver
    identifier is exactly ``state``. Nested reads off any other name are
    ignored (they are not ports).
    """
    with open(organ_path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())

    reads: set[str] = set()

    for node in ast.walk(tree):
        # state.get("x")
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "state"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            reads.add(node.args[0].value)
        # state["x"]
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Name)
            and node.value.id == "state"
            and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, str)
        ):
            reads.add(node.slice.value)

    return reads


def _output_keys() -> set[str]:
    """Run decide() over all samples + a synthetic empty state; union the
    keys present in result["output"]."""
    sys.path.insert(0, HERE)
    import organ  # noqa: E402

    keys: set[str] = set()

    def _collect(state, context=None):
        result = organ.decide(state, context)
        if not isinstance(result, dict) or "output" not in result:
            _fail("decide() returned no 'output' envelope key")
        out = result["output"]
        if not isinstance(out, dict):
            _fail("decide() 'output' was not a dict")
        keys.update(out.keys())

    sample_paths = sorted(glob.glob(os.path.join(HERE, "samples", "*.json")))
    if not sample_paths:
        _fail("no samples found under samples/")
    for path in sample_paths:
        with open(path, encoding="utf-8") as fh:
            payload = json.load(fh)
        _collect(payload.get("state") or {}, payload.get("context"))

    # Synthetic fail-safe paths — must still emit the same port set.
    _collect({})
    _collect({"blueprint": None})
    _collect({"blueprint": "not-a-dict"})

    return keys


def main() -> None:
    declared_in, declared_out = _load_ports()

    reads = _state_reads(os.path.join(HERE, "organ.py"))
    if reads != declared_in:
        _fail(
            "input ports mismatch — declared "
            f"{sorted(declared_in)} but organ reads {sorted(reads)} off state"
        )

    out_keys = _output_keys()
    if out_keys != declared_out:
        _fail(
            "output ports mismatch — declared "
            f"{sorted(declared_out)} but organ emits {sorted(out_keys)}"
        )

    print(
        "check_ports: OK — "
        f"inputs={sorted(declared_in)} outputs={sorted(declared_out)}"
    )


if __name__ == "__main__":
    main()
