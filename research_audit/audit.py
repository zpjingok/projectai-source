"""Local metadata only. No project imports, Git operations, execution or scanning of runs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from datetime import datetime, timezone

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
STORE = BASE / "records"
REASONS = set("REFUTED UNDERPOWERED DATA_LIMITED IMPLEMENTATION_ERROR DESIGN_ERROR BUDGET_LIMITED MODEL_LIMITED INCONCLUSIVE ACCESS_VIOLATION EARLY_BREAK_OR_ENDPOINT_WORSENED".split())
FIELDS = "id commit scope verdict science rationale review dependencies components reasons evidence replay".split()
REPLAY = "environment dependencies_lock data_version data_cutoff commands seeds code_version parameters model_versions alternatives authorization".split()
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,110}")

def require(condition, message):
    if not condition:
        raise ValueError(message)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)+"\n").encode()

def unique(items):
    out = {}
    for k, v in items:
        require(k not in out, "duplicate key: "+k)
        out[k] = v
    return out

def read(p):
    return json.loads(p.read_bytes(), object_pairs_hook=unique)

def local(path):
    rel = Path(path)
    require(not rel.is_absolute() and '..' not in rel.parts and str(rel)==path, "unsafe path")
    p = ROOT
    for part in rel.parts:
        p /= part
        require(not p.is_symlink(), "link refused")
    return p

FORBIDDEN_PARTS = {"private_local", "d_only_local", "d_only_cache", "tmp", "_verify_tamper_tmp", "__pycache__", ".git"}
FORBIDDEN_SUFFIXES = {".parquet", ".npz", ".npy", ".pkl", ".pt", ".bin", ".zip", ".gz", ".csv", ".db", ".sqlite", ".pyc"}
WORK_DOC_RE = re.compile(
    r"(?:PROTOCOL|INPUT_MANIFEST|ARTIFACT_MANIFEST|SHA256_MANIFEST|EXPOSURE|FOLD_PROOF|BUDGET|DELIVERY|SCOPE|REDTEAM_PRIOR_SEAL|PROTECTED_BEFORE|PROTECTED_AFTER|PROTECTED_RECONCILE)(?:_STEP[123])?(?:_REV2)?\.json"
    r"|ATTEMPT_LEDGER\.jsonl"
    r"|commands(?:_step[123])?(?:_rev2)?\.txt"
    r"|(?:INDEPENDENT_REVIEW(?:_LOCAL)?|CLOSE|EV00_CLOSE|INCIDENT|AUTHORIZATION|REPORT(?:_STEP[123])?|CHANGELOG|NOT_APPLICABLE|D1_2_1_CLOSE|D1_2_1_ANTIGRAVITY|D1_2_1_GEMINI|BLUEPRINT_RC2_1|EVOLUTION_ADDENDUM_D1_2|LC5_EVO_CHECKPOINT_GATE|[A-Z0-9_]+_REPORT|[A-Z0-9_]+_SUMMARY)\.md",
    re.I,
)
SEALED_WORK_DELIVERABLE_RE = re.compile(
    r"(?:DELIVERY|SHA256_MANIFEST|ARTIFACT_MANIFEST|SCOPE|PROTOCOL(?:_STEP[123])?(?:_REV2)?)\.json"
    r"|(?:REPORT(?:_STEP[123])?|[A-Z0-9_]+_REPORT|[A-Z0-9_]+_SUMMARY|INDEPENDENT_REVIEW(?:_LOCAL)?|CLOSE)\.md",
    re.I,
)
PRE_20261220_WORK_WHITELIST = frozenset({
    "dual_route_review",
    "hsl_synthetic_demo",
    "evo_cal_rev1_v1",
    "evo_v43_rev1_v1",
    "evo_w20_first_pinch_v1",
    "evo_w20_first_pinch_v2",
    "evo_w23_census_v1",
    "evo_w23_p0_pregate_v1",
    "evo_w23_p1_calibration_v1",
})
WORK_ORDER_KEYS = ("work_order_id", "work_order", "workorder_id", "workorder_path")
INVALID_WO_TOKENS = frozenset({"", "NONE", "UNKNOWN", "NA", "N/A", "TBD", "NULL"})

def document(path):
    p = local(path)
    rel = Path(path)
    parts = rel.parts
    require(not (set(parts) & FORBIDDEN_PARTS) and p.suffix.lower() not in FORBIDDEN_SUFFIXES, "forbidden path or type: "+path)
    size_cap = 8_000_000
    if path.startswith("work/"):
        is_evidence_json = len(parts) == 4 and parts[2] == "evidence" and re.fullmatch(r"[A-Za-z0-9_.-]+\.json", p.name)
        is_work_doc = bool(WORK_DOC_RE.fullmatch(p.name))
        require(is_work_doc or is_evidence_json, "not an approved document: "+path)
    elif path.startswith("handoff/"):
        require(bool(re.fullmatch(r"[A-Za-z0-9_.-]+\.md", p.name)), "not an approved document: "+path)
    elif path.startswith("shotcut/conversations/"):
        require(bool(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}_[A-Za-z0-9_.-]+\.md", p.name)), "not an approved document: "+path)
    elif path.startswith("knowledge/"):
        require(len(parts) == 2 and bool(re.fullmatch(r"[A-Za-z0-9_.-]+\.md", p.name)), "not an approved document: "+path)
    elif path.startswith("quant_lib/"):
        require(len(parts) >= 2 and parts[1] != "backtests" and p.suffix.lower() in {".py", ".md", ".json"}, "not an approved document: "+path)
        size_cap = 2_000_000
    elif path.startswith("e08_backtest/core_v1/"):
        require(p.name == "FROZEN.sha256" or p.suffix.lower() in {".py", ".md"}, "not an approved document: "+path)
        size_cap = 2_000_000
    elif path.startswith("data-collection-route/tianqin/"):
        require(p.suffix.lower() in {".py", ".md", ".json"}, "not an approved document: "+path)
        size_cap = 2_000_000
    else:
        raise ValueError("scope refused")
    require(p.is_file() and p.stat().st_size < size_cap, "missing or large: "+path)
    return sha(p.read_bytes())

def validate(r):
    require(set(r)==set(FIELDS), "schema mismatch")
    require(NAME.fullmatch(r["id"]) and re.fullmatch("[0-9a-f]{40}", r["commit"]), "invalid id or commit")
    for k in ("scope","verdict","science","rationale","review"):
        require(isinstance(r[k],str) and r[k].strip(), "missing "+k)
    for k in ("reasons","components"):
        a = r[k]
        require(isinstance(a,list) and all(isinstance(x,str) for x in a) and len(set(a))==len(a),k)
    require(set(r["reasons"])<=REASONS, "invalid reason")
    if re.search("HOLD|STOP|INVALID|ERROR|FAIL|REJECT|SUPERSEDED",r["verdict"]+" "+r["science"]):
        require(r["reasons"], "missing reason")
    require(r["components"] and all(re.fullmatch(r"[A-Za-z0-9_.:-]+@[A-Za-z0-9_.:-]+",x) for x in r["components"]), "need versioned components")
    deps = r["dependencies"]
    require(isinstance(deps,dict) and all(NAME.fullmatch(k) and isinstance(v,str) and v.strip() for k,v in deps.items()), "invalid dependency")
    require(isinstance(r["evidence"],dict) and r["evidence"] and all(re.fullmatch("[a-f0-9]{64}",s) for s in r["evidence"].values()),"invalid evidence")
    require(set(r["replay"])==set(REPLAY) and all(isinstance(v,str) and v.strip() for v in r["replay"].values()),"invalid replay fields")

def graph(rows):
    edges = {}
    for key,r in rows.items():
        validate(r)
        require(key==r["id"] and set(r["dependencies"])<=rows.keys(), "missing upstream: "+key)
        for dep,reason in r["dependencies"].items():
            edges.setdefault(dep,{})[key]=reason
        for comp in r["components"]:
            edges.setdefault(comp,{})[key]="component"
        for path,digest in r["evidence"].items():
            edges.setdefault("sha256:"+digest,{})[key]=path
    seen=set()
    def visit(k,stack):
        require(k not in stack, "cycle: "+k)
        if k not in seen:
            for d in rows[k]["dependencies"]:
                visit(d,stack|{k})
            seen.add(k)
    for k in rows:
        visit(k,set())
    return edges

def impact(rows, start):
    edges=graph(rows)
    require(start in rows or start in edges, "unregistered source; impact unknown")
    paths={start:[start]}
    queue=[start]
    for node in queue:
        for child in sorted(edges.get(node,{})):
            if child not in paths:
                paths[child]=paths[node]+[child]
                queue.append(child)
    return {k:v for k,v in paths.items() if k in rows}

def load():
    require(STORE.is_dir() and not STORE.is_symlink(),"bad record directory")
    rows={}
    for f in sorted(STORE.iterdir()):
        require(f.is_file() and not f.is_symlink(),"unexpected record")
        obj=read(f)
        r=obj["record"]
        key=r["id"]
        require(f.name==key+".json" and key not in rows and obj["version"]==1 and obj["sha256"]==sha(encode(r)), "snapshot mismatch: "+f.name)
        rows[key]=r
    graph(rows)
    return rows

def save(rows,r):
    key=r["id"]
    require(key not in rows,"immutable id")
    graph({**rows,key:r})
    for p,h in r["evidence"].items():
        require(document(p)==h, "evidence changed: "+p)
    obj=dict(version=1,indexed_utc=datetime.now(timezone.utc).isoformat(),record=r,sha256=sha(encode(r)))
    with (STORE/(key+".json")).open("xb") as f:
        f.write(encode(obj))
    rows[key]=r

def check_work_dirs(rows):
    work_root = ROOT / "work"
    if not work_root.is_dir():
        return {}
    require(not work_root.is_symlink(), "link refused")
    referenced_dirs = {}
    for rid, r in rows.items():
        for ep in r["evidence"]:
            parts = Path(ep).parts
            if len(parts) >= 3 and parts[0] == "work":
                referenced_dirs.setdefault(parts[1], []).append(rid)
    violations = {}
    for d in sorted(work_root.iterdir()):
        if not d.is_dir() or d.name.startswith("."):
            continue
        require(not d.is_symlink(), "link refused")
        if d.name in PRE_20261220_WORK_WHITELIST:
            continue
        sealed_files = sorted(
            f.name for f in d.iterdir()
            if f.is_file() and not f.is_symlink() and SEALED_WORK_DELIVERABLE_RE.fullmatch(f.name)
        )
        if not sealed_files:
            continue
        reasons = []
        if d.name not in referenced_dirs:
            reasons.append("UNREGISTERED_WORK_DIR_NO_AUDIT_NODE")
        deliv_path = d / "DELIVERY.json"
        if deliv_path.is_file():
            try:
                require(not deliv_path.is_symlink(), "link refused")
                dobj = read(deliv_path)
                require(isinstance(dobj, dict), "DELIVERY.json must be object")
                linked_vals = [
                    dobj.get(k) for k in WORK_ORDER_KEYS
                    if isinstance(dobj.get(k), str) and dobj.get(k).strip().upper() not in INVALID_WO_TOKENS
                ]
                if not linked_vals:
                    reasons.append("DELIVERY_MISSING_WORK_ORDER_LINK")
                wo_rel = dobj.get("workorder_path")
                if wo_rel is not None:
                    if not (isinstance(wo_rel, str) and wo_rel.startswith("handoff/workorders/") and local(wo_rel).is_file()):
                        reasons.append("DELIVERY_WORKORDER_PATH_INVALID_OR_MISSING")
            except (ValueError, OSError, json.JSONDecodeError) as exc:
                reasons.append("DELIVERY_INVALID_JSON: " + str(exc))
        if reasons:
            violations["work/" + d.name] = {"reasons": reasons, "sealed_files": sealed_files}
    return violations

def main():
    p=argparse.ArgumentParser()
    p.add_argument("command", choices=["check","graph","impact","negative","register","inventory"])
    p.add_argument("arg",nargs="?")
    args=p.parse_args()
    rows=load()
    cmd=args.command
    if cmd=="register":
        require(args.arg and re.fullmatch(r"research_audit/[A-Za-z0-9][A-Za-z0-9_.-]*\.json",args.arg),"pass research_audit/ID.json")
        r=read(local(args.arg))
        require(isinstance(r["evidence"],list) and all(isinstance(x,str) for x in r["evidence"]),"expected document list")
        r["evidence"]={x:document(x) for x in r["evidence"]}
        save(rows,r)
        return
    if cmd=="impact":
        out={"scope":"registered edges only","suspects":impact(rows,args.arg)}
    elif cmd=="negative":
        out=[r for r in rows.values() if r["reasons"]]
    elif cmd=="graph":
        out={"nodes":sorted(rows),"from_to":graph(rows)}
    elif cmd=="inventory":
        out={i:dict(verdict=r["verdict"],science=r["science"],unknown=[k for k,v in r["replay"].items() if v.startswith("UNKNOWN")]) for i,r in rows.items()}
    else:
        require(rows,"empty registry")
        failed={}
        for r in rows.values():
            for path,h in r["evidence"].items():
                try:
                    ok=document(path)==h
                except (ValueError,OSError):
                    ok=False
                if not ok:
                    failed[path]=impact(rows,"sha256:"+h)
        work_violations=check_work_dirs(rows)
        out={"records":len(rows),"drift_or_missing":failed,"unregistered_or_unlinked_work":work_violations,"replay":"NOT_RUN"}
        print(encode(out).decode())
        if failed or work_violations:
            raise SystemExit(2)
        return
    print(encode(out).decode())

if __name__=="__main__":
    main()
