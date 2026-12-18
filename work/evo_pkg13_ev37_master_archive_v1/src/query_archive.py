"""Pure Python 3.9.6 standard-library CLI for querying the EV37 Dependency DAG & Snapshot Registry.

Supports:
  --lineage <CARD_ID> : upstream dependency chain (ancestors in topological order) + SHA-256 anchors
  --impact <CARD_ID>  : downstream impacted nodes (descendants in topological order)
"""
from __future__ import annotations

import argparse
from collections import deque
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Set


def _load_dag(bundle_dir: Path) -> Dict[str, Any]:
    dag_path = bundle_dir / "evidence/dependency_dag.json"
    if not dag_path.is_file():
        raise SystemExit("Missing dependency_dag.json at: " + str(dag_path))
    return json.loads(dag_path.read_text(encoding="utf-8"))


def query_lineage(dag: Dict[str, Any], card_id: str) -> Dict[str, Any]:
    nodes_by_id = {n["node_id"]: n for n in dag["nodes"]}
    if card_id not in nodes_by_id:
        raise KeyError("Unknown CARD_ID in dependency DAG: " + card_id)
    parents: Dict[str, List[str]] = {n["node_id"]: [] for n in dag["nodes"]}
    for e in dag["edges"]:
        parents[e["to"]].append(e["from"])

    visited: Set[str] = set()
    q = deque([card_id])
    while q:
        cur = q.popleft()
        for p in sorted(parents[cur]):
            if p not in visited:
                visited.add(p)
                q.append(p)

    topo_rank = {nid: idx for idx, nid in enumerate(dag["kahn_verification"]["topo_order"])}
    ordered_ancestors = sorted(visited, key=lambda nid: topo_rank.get(nid, 999999))
    chain = []
    for nid in ordered_ancestors + [card_id]:
        meta = dict(nodes_by_id[nid])
        meta["role_in_query"] = "TARGET" if nid == card_id else "UPSTREAM_DEPENDENCY"
        chain.append(meta)
    return {
        "query": "lineage",
        "card_id": card_id,
        "upstream_count": len(ordered_ancestors),
        "upstream_ids": ordered_ancestors,
        "chain": chain,
    }


def query_impact(dag: Dict[str, Any], card_id: str) -> Dict[str, Any]:
    nodes_by_id = {n["node_id"]: n for n in dag["nodes"]}
    if card_id not in nodes_by_id:
        raise KeyError("Unknown CARD_ID in dependency DAG: " + card_id)
    children: Dict[str, List[str]] = {n["node_id"]: [] for n in dag["nodes"]}
    for e in dag["edges"]:
        children[e["from"]].append(e["to"])

    visited: Set[str] = set()
    q = deque([card_id])
    while q:
        cur = q.popleft()
        for ch in sorted(children[cur]):
            if ch not in visited:
                visited.add(ch)
                q.append(ch)

    topo_rank = {nid: idx for idx, nid in enumerate(dag["kahn_verification"]["topo_order"])}
    ordered_desc = sorted(visited, key=lambda nid: topo_rank.get(nid, 999999))
    impacted = []
    for nid in ordered_desc:
        meta = dict(nodes_by_id[nid])
        meta["role_in_query"] = "DOWNSTREAM_IMPACTED"
        impacted.append(meta)
    return {
        "query": "impact",
        "card_id": card_id,
        "impacted_count": len(ordered_desc),
        "impacted_ids": ordered_desc,
        "impacted_nodes": impacted,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Query EV37 Dependency DAG (--lineage / --impact).")
    ap.add_argument("--bundle-dir", default=".")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--lineage", metavar="CARD_ID")
    grp.add_argument("--impact", metavar="CARD_ID")
    a = ap.parse_args()

    dag = _load_dag(Path(a.bundle_dir).resolve())
    try:
        res = query_lineage(dag, a.lineage) if a.lineage else query_impact(dag, a.impact)
    except KeyError as exc:
        sys.stderr.write(str(exc) + "\n")
        sys.exit(2)
    print(json.dumps(res, indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
