"""Durable JSON storage for strategies, samples, revisions and full batches."""
from __future__ import annotations
import hashlib, html, json, math, os, re, shutil, stat, threading, time, uuid
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover - Python versions with no zoneinfo
    ZoneInfo = None
    ZoneInfoNotFoundError = Exception

from schema import normalize_sample, validate_structure, validate_strategy_research
from research_metadata import observed_changes, validate_research_progress
from snapshot_resolver import load_verified_snapshot, resolve_snapshot
from frozen_datasets import assert_default_research_root, canonical_json_bytes, compression_enabled, write_reference_file


PROMPT_VERSION = "shape-research-handoff-v8"
EVOLUTION_PROMPT_VERSION = "shape-research-handoff-v8"
CONTINUOUS_LAYOUT = "continuous/v1"


def read_review_prompt(version):
    prompt = Path(__file__).parent / "prompts" / "research_review.md"
    text = prompt.read_text(encoding="utf-8")
    match = re.search(r"(?m)^提示词版本：[ `]*([^`\s]+)", text)
    if not match or match.group(1) != version:
        raise ValueError("研究提示词正文版本与prompt_version不一致")
    return text

def _finite(value):
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False

def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")

def safe_name(value: str) -> str:
    value = re.sub(r'[\\/:*?"<>|\r\n]+', "_", str(value).strip())
    value = re.sub(r"\s+", " ", value).strip(" .")
    return value[:80] or "未命名"

class Store:
    def __init__(self, project: Path, root: Path | None = None):
        self.project = Path(project).resolve(); self.root = Path(root or self.project / "strategy-research-v2").resolve()
        self.root.mkdir(parents=True, exist_ok=True); self.index = self.root / "index.json"; self.lock_path = self.root / ".store.lock"
        self._exit_projection_cache = OrderedDict()
        self._exit_projection_cache_lock = threading.Lock()
        if root is None and not self.index.exists(): self._save(self._load())
    def _load(self):
        if not self.index.exists(): return {"storage_generation": "v2", "next": 1, "strategies": {}}
        try:
            d = json.loads(self.index.read_text(encoding="utf-8")); d.setdefault("storage_generation", "v2"); d.setdefault("next", 1); d.setdefault("strategies", {}); return d
        except (OSError, json.JSONDecodeError) as e: raise RuntimeError(f"invalid strategy index: {self.index}") from e
    @staticmethod
    def _write(path: Path, value: Any):
        path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"); os.replace(tmp, path)
    def _save(self, d): self._write(self.index, d)
    def _lock(self): return _FileLock(self.lock_path)
    @staticmethod
    def _sample_number(sample_id):
        match = re.fullmatch(r"S-(\d+)", str(sample_id))
        return int(match.group(1)) if match else 0
    def _next_sample_number(self, item, base):
        """Return the next never-used sample number from index and sample files."""
        highest = max(0, int(item.get("next_sample_number", 1)) - 1)
        for value in item.get("sample_ids", []):
            highest = max(highest, self._sample_number(value))
        if base.exists():
            for path in base.glob("S-*.json"):
                highest = max(highest, self._sample_number(path.stem))
            revisions = base / "revisions"
            if revisions.exists():
                for path in revisions.glob("S-*.r*.json"):
                    match = re.fullmatch(r"(S-\d+)\.r\d+", path.stem)
                    if match:
                        highest = max(highest, self._sample_number(match.group(1)))
        return highest + 1
    def _next_global_sample_number(self, d, item, base):
        """New sample IDs never repeat across studies (ZPJ 2026-11-10): highest S number used in any study + 1.
        Existing samples keep their IDs."""
        highest = self._next_sample_number(item, base) - 1
        for other in d.get("strategies", {}).values():
            if other is item:
                continue
            highest = max(highest, self._next_sample_number(other, self._machine_dir(other, "samples")) - 1)
        return highest + 1
    def _folder_path(self, item):
        p = Path(item["folder"]); return p if p.is_absolute() else (self.project / p).resolve()
    def _machine_dir(self, item, name):
        """Resolve an internal data directory while preserving legacy layouts."""
        folder = self._folder_path(item)
        if item.get("storage_layout") == CONTINUOUS_LAYOUT:
            if name in ("batches", "research"):
                return folder / "系统记录" / "history" / ("b" if name == "batches" else "r")
            return folder / "系统记录" / name
        return folder / name
    @staticmethod
    def _normal_path(path):
        return Path(os.path.abspath(os.path.normpath(os.fspath(path))))
    @staticmethod
    def _is_reparse(path):
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            return False
        if stat.S_ISLNK(info.st_mode):
            return True
        attrs = getattr(info, "st_file_attributes", 0)
        return bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    def _assert_no_reparse_components(self, path):
        path = self._normal_path(path)
        root = self._normal_path(self.root)
        try:
            relative = path.relative_to(root)
        except ValueError as exc:
            raise ValueError("strategy folder must be inside the configured strategy root") from exc
        current = root
        if self._is_reparse(current):
            raise ValueError("strategy root contains a symlink or reparse point")
        for part in relative.parts:
            current = current / part
            if self._is_reparse(current):
                raise ValueError("strategy folder contains a symlink or reparse point")
    def validate_strategy_folder(self, item, *, recursive=False):
        """Return an indexed strategy folder only when it is a safe direct child of root."""
        sid = item.get("id")
        raw = Path(item["folder"])
        target = self._normal_path(raw if raw.is_absolute() else self.project / raw)
        root = self._normal_path(self.root)
        if target.parent != root or not target.name.startswith(f"{sid}_"):
            raise ValueError("strategy folder is not a direct, strategy-owned child of the configured root")
        self._assert_no_reparse_components(target)
        d = self._load()
        target_key = os.path.normcase(str(target))
        for other_sid, other in d.get("strategies", {}).items():
            if other_sid == sid:
                continue
            other_path = Path(other["folder"])
            other_path = self._normal_path(other_path if other_path.is_absolute() else self.project / other_path)
            if os.path.normcase(str(other_path)) == target_key:
                raise ValueError("strategy folder is also registered to another strategy")
        if recursive and target.exists():
            for base, dirs, files in os.walk(target, topdown=True, followlinks=False):
                for name in dirs + files:
                    child = Path(base) / name
                    if self._is_reparse(child):
                        raise ValueError("strategy folder contains a symlink or reparse point")
        return target
    def _item(self, sid):
        x = self._load()["strategies"].get(sid)
        if not x: raise KeyError("strategy not found")
        x.setdefault("purpose", "entry"); x.setdefault("research_object", None if x["purpose"] == "evolution" else "ma"); x.setdefault("focus_ma_periods", [])
        return x
    def list(self): return [{**x, "purpose": x.get("purpose", "entry"), "research_object": x.get("research_object", None if x.get("purpose") == "evolution" else "ma"), "focus_ma_periods": x.get("focus_ma_periods", []), "storage_generation": "continuous/v1" if x.get("storage_layout") == CONTINUOUS_LAYOUT else "v2", "storage_root": str(self.root), "folder_path": str(self._folder_path(x))} for x in self._load()["strategies"].values()]
    def create(self, name: str, purpose: str = "entry", research_object: str | None = None, focus_ma_periods=None):
        name = str(name).strip(); purpose = str(purpose or "entry").strip().lower()
        if not name: raise ValueError("strategy name is required")
        if research_object is None and purpose in ("entry", "exit"): research_object = "ma"
        research_object, focus_ma_periods = validate_strategy_research(purpose, research_object, focus_ma_periods or [])
        # Validate the current research contract before reserving an ID.
        read_review_prompt(EVOLUTION_PROMPT_VERSION if purpose == "evolution" else PROMPT_VERSION)
        with self._lock():
            d = self._load()
            while True:
                sid = f"STR-V2-{int(d['next']):04d}"; d["next"] = int(d["next"]) + 1; label = {"entry":"入场研究", "exit":"离场研究", "evolution":"行情演变研究"}[purpose]; folder = self.root / f"{sid}_{label}_{safe_name(name)}"
                if not folder.exists(): break
            for sub in ("当前研究", "系统记录"): (folder / sub).mkdir(parents=True, exist_ok=False)
            for sub in ("samples", "datasets", "snapshots", "rules", "scans", "history"): (folder / "系统记录" / sub).mkdir(parents=True, exist_ok=False)
            for sub in ("b","r"): (folder / "系统记录" / "history" / sub).mkdir(parents=True, exist_ok=True)
            (folder / "系统记录" / "rules" / "inbox").mkdir(parents=True, exist_ok=True)
            rel = str(folder.relative_to(self.project)).replace("\\", "/") if folder.is_relative_to(self.project) else str(folder); stamp = now()
            item = {"id": sid, "name": name, "purpose": purpose, "research_object": research_object, "focus_ma_periods": focus_ma_periods, "storage_generation": "continuous/v1", "storage_layout": CONTINUOUS_LAYOUT, "storage_epoch": uuid.uuid4().hex, "folder": rel, "created_at": stamp, "updated_at": stamp, "sample_ids": [], "latest_batch_id": None, "markdown_legacy_managed": False, "research_progress":{"status":"discussion","note":"","artifacts":[],"history":[]}, "review_progress":{"run_id":None,"match_id":None,"filter":"pending"}}
            d["strategies"][sid] = item; self._save(d); self._write_md(item, []); return {**item, "storage_root": str(self.root), "folder_path": str(folder)}
    def update_strategy(self, sid, patch):
        allowed = {"name", "purpose", "research_object", "focus_ma_periods"}
        if not isinstance(patch, dict) or not patch or set(patch) - allowed:
            raise ValueError("strategy patch may contain name, purpose, research_object, focus_ma_periods")
        with self._lock():
            d = self._load(); item = d["strategies"].get(sid)
            if not item: raise KeyError("strategy not found")
            name = str(patch.get("name", item.get("name", "未命名"))).strip() or "未命名"
            purpose = str(patch.get("purpose", item.get("purpose", "entry"))).strip().lower()
            research_object = patch.get("research_object", item.get("research_object", None if purpose == "evolution" else "ma"))
            if item.get("sample_ids") and (purpose != item.get("purpose", "entry") or research_object != item.get("research_object", None if purpose == "evolution" else "ma")):
                raise ValueError("purpose and research_object cannot change after samples exist")
            focus = patch.get("focus_ma_periods", item.get("focus_ma_periods", []))
            research_object, focus = validate_strategy_research(purpose, research_object, focus)
            item.update({"name": name, "purpose": purpose, "research_object": research_object, "focus_ma_periods": focus, "storage_generation": "continuous/v1" if item.get("storage_layout")==CONTINUOUS_LAYOUT else "v2", "updated_at": now()})
            self._save(d); self._write_md(item, self.samples(sid)); return {**item, "storage_root": str(self.root), "folder_path": str(self._folder_path(item))}
    def rename(self, sid, name):
        with self._lock():
            d = self._load(); item = d["strategies"].get(sid)
            if not item: raise KeyError("strategy not found")
            item["name"] = str(name).strip() or "未命名"; item["updated_at"] = now(); self._save(d); self._write_md(item, self.samples(sid)); return {**item, "purpose": item.get("purpose", "entry")}
    def update_research_progress(self, sid, value):
        progress=validate_research_progress(value)
        with self._lock():
            d=self._load(); item=d["strategies"].get(sid)
            if not item: raise KeyError("strategy not found")
            old=item.get("research_progress",{"status":"discussion","note":"","artifacts":[],"history":[]})
            history=list(old.get("history",[]))
            next_value={**progress,"history":history}
            if any(old.get(k)!=progress.get(k) for k in ("status","note","artifacts")):
                history.append({"confirmed_at":now(),"old":{"status":old.get("status","discussion"),"note":old.get("note",""),"artifacts":old.get("artifacts",[])},"new":progress})
            next_value["history"]=history; item["research_progress"]=next_value; item["updated_at"]=now(); self._save(d); self._write_md(item,self.samples(sid),item.get("latest_batch_id")); return {**item,"purpose":item.get("purpose","entry")}
    def review_progress(self, sid):
        item=self._item(sid); default_filter="pending" if item.get("storage_layout")==CONTINUOUS_LAYOUT else "all"
        return dict(item.get("review_progress", {"run_id": None, "match_id": None, "filter": default_filter}))
    def update_review_progress(self, sid, value):
        if not isinstance(value, dict) or set(value) != {"run_id", "match_id", "filter"}:
            raise ValueError("review progress requires run_id, match_id, and filter")
        if value["run_id"] is not None and not isinstance(value["run_id"], str): raise ValueError("run_id must be a string or null")
        if value["match_id"] is not None and not isinstance(value["match_id"], str): raise ValueError("match_id must be a string or null")
        if value["filter"] not in ("all", "pending", "reviewed", "skipped"): raise ValueError("invalid review filter")
        with self._lock():
            d=self._load(); item=d["strategies"].get(sid)
            if not item: raise KeyError("strategy not found")
            progress=dict(value); item["review_progress"]=progress; item["updated_at"]=now(); self._save(d)
            if item.get("storage_layout") == CONTINUOUS_LAYOUT:
                self._write(self._machine_dir(item,"history")/"review-progress.json",progress)
            return progress
    def research_contract(self, sid, *, sample_count=None):
        item=self._item(sid); root=self._folder_path(item); current=root/"当前研究"; records=root/"系统记录"
        self._require_continuous_layout(item)
        fixed={"progress":root/"研究进度.md","samples_overview":root/"样本总览.md","current_research":current,"system_records":records,"study_note":current/"研究说明.md","validation_record":current/"验证记录.md","candidate_rule":current/"候选规则.json","research_basis":current/"研究依据.json","evaluated_matches":current/"已评价命中.json","attachments":current/"附件","entrypoint":current/"开始研究.md","sample_index":records/"samples"/"current-index.json","reviewed_evidence":records/"history"/"current-evaluated-evidence.json","prompt":records/"持续研究提示词.md","review_progress":records/"history"/"review-progress.json"}
        for p in (current,records,fixed["attachments"],records/"samples",records/"history"):
            p.mkdir(parents=True,exist_ok=True)
        for key in ("study_note","validation_record"):
            if not fixed[key].exists(): fixed[key].write_text("",encoding="utf-8")
        if not fixed["evaluated_matches"].exists(): self._write(fixed["evaluated_matches"],{"strategy_id":sid,"reviewed_count":0,"unreviewed_count":0,"runs":[]})
        if not fixed["candidate_rule"].exists(): self._write(fixed["candidate_rule"],{"strategy_id":sid,"rule":None})
        if not fixed["research_basis"].exists(): self._write(fixed["research_basis"],{"strategy_id":sid,"sample_ids":[],"evaluated_fingerprints":[]})
        if not fixed["review_progress"].exists(): self._write(fixed["review_progress"],self.review_progress(sid))
        paths={k:{"path":str(v.relative_to(self.project)).replace("\\","/") if v.is_relative_to(self.project) else str(v),"absolute_path":str(v)} for k,v in fixed.items()}
        candidate=None
        try: candidate=json.loads(fixed["candidate_rule"].read_text(encoding="utf-8"))
        except (OSError,json.JSONDecodeError): pass
        try: last_refreshed=json.loads(fixed["sample_index"].read_text(encoding="utf-8")).get("refreshed_at")
        except (OSError,json.JSONDecodeError): last_refreshed=None
        return {"strategy_id":sid,"storage_layout":CONTINUOUS_LAYOUT,"storage_epoch":item.get("storage_epoch"),"paths":paths,"review_progress":self.review_progress(sid),"status":{"sample_count":self.sample_count(sid) if sample_count is None else sample_count,"candidate_rule_present":bool(candidate and isinstance(candidate.get("rule"),dict)),"has_study_note":bool(fixed["study_note"].stat().st_size),"has_validation_record":bool(fixed["validation_record"].stat().st_size),"last_refreshed_at":last_refreshed}}
    def reset_continuous_strategy(self, sid, folder_path=None):
        """Initialize a fresh continuous/v1 tree after an operator has cleared the old directory."""
        with self._lock():
            d=self._load(); item=d["strategies"].get(sid)
            if not item: raise KeyError("strategy not found")
            folder=self._folder_path(item) if folder_path is None else self._normal_path(folder_path)
            root=self._normal_path(self.root)
            if folder.parent!=root or not folder.name.startswith(f"{sid}_"): raise ValueError("continuous strategy folder must be a strategy-owned direct child")
            if folder.exists() and any(folder.iterdir()): raise ValueError("strategy folder must be cleared before initializing a fresh continuous layout")
            folder.mkdir(parents=True,exist_ok=True)
            item.update({"folder":str(folder.relative_to(self.project)).replace("\\","/") if folder.is_relative_to(self.project) else str(folder),"storage_layout":CONTINUOUS_LAYOUT,"storage_generation":"continuous/v1","storage_epoch":uuid.uuid4().hex,"sample_ids":[],"latest_batch_id":None,"research_progress":{"status":"discussion","note":"","artifacts":[],"history":[]},"review_progress":{"run_id":None,"match_id":None,"filter":"pending"},"updated_at":now(),"markdown_legacy_managed":False})
            for sub in ("当前研究","系统记录"): (folder/sub).mkdir(parents=True,exist_ok=True)
            for sub in ("samples","datasets","snapshots","rules","scans","history"): (folder/"系统记录"/sub).mkdir(parents=True,exist_ok=True)
            for sub in ("b","r"): (folder/"系统记录"/"history"/sub).mkdir(parents=True,exist_ok=True)
            (folder/"系统记录"/"rules"/"inbox").mkdir(parents=True,exist_ok=True)
            self._save(d); self._write_md(item,[]); return self.research_contract(sid)
    @staticmethod
    def _require_continuous_layout(item):
        if item.get("storage_layout") != CONTINUOUS_LAYOUT:
            raise ValueError("migration_required: strategy must be migrated to continuous/v1 before current research files can be created or refreshed")
    @staticmethod
    def _projection_file_signature(path):
        """Include each path component so replacements and symlinks invalidate reuse."""
        path = Path(os.path.abspath(path)); chain = []
        for part in (path, *path.parents):
            info = os.lstat(part)
            # Directory timestamps change when unrelated siblings are written;
            # inode/mode still detect replacement and path-link changes.
            detail = () if stat.S_ISDIR(info.st_mode) else (info.st_size, info.st_mtime_ns, info.st_ctime_ns)
            chain.append((str(part), info.st_dev, info.st_ino, info.st_mode, *detail))
        return tuple(chain)

    def _projection_dependencies(self, sample, root):
        """Conservative fast-path signature for a directly resolved frozen snapshot.

        Missing/recovered paths are never cached. The resolver remains authoritative
        on every cache miss; this signature only reuses a result already verified by it.
        """
        from frozen_datasets import SCHEMA, object_root
        from snapshot_resolver import _inside, _reject_snapshot_path_links, _safe_snapshot_root
        raw = sample.get('snapshot_path')
        if not isinstance(raw, str) or not raw:
            raise ValueError('missing snapshot path')
        path = Path(raw); path = path if path.is_absolute() else self.project / path
        datasets = _safe_snapshot_root(self.project, root, raw)
        path = _reject_snapshot_path_links(path, datasets)
        if not _inside(path, datasets):
            raise ValueError('snapshot escapes strategy datasets')
        signature = [self._projection_file_signature(path)]
        # A reference may contain arbitrary JSON whitespace. Do not cache large
        # files whose type cannot be established cheaply; resolver still reads them.
        if path.stat().st_size <= 4096:
            try:
                reference = json.loads(path.read_text(encoding='utf-8'))
            except (ValueError, UnicodeError):
                reference = None
            if isinstance(reference, dict) and reference.get('schema') == SCHEMA:
                digest = reference.get('sha256')
                if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
                    raise ValueError('invalid frozen reference')
                signature.append(self._projection_file_signature(object_root(self.project) / f'{digest}.json.gz'))
        else:
            raise ValueError('snapshot type not safely identified for caching')
        for name in ('exit_review.py', 'post_entry_evolution.py', 'exit_measurements.py',
                     'ma_annotations.py', 'schema.py', 'snapshot_resolver.py', 'frozen_datasets.py'):
            signature.append(self._projection_file_signature(Path(__file__).parent / name))
        signature.append(hashlib.sha256(canonical_json_bytes(sample)).hexdigest())
        signature.append(str(root))
        return tuple(signature)

    def _exit_projection(self, sample, root, projection_file):
        from exit_review import project_exit_evidence
        key = (str(projection_file), sample.get('strategy_id'), sample['id'])
        try:
            deps = self._projection_dependencies(sample, root)
            with self._exit_projection_cache_lock:
                cached = self._exit_projection_cache.get(key)
            if cached and cached[0] == deps and cached[1] == self._projection_file_signature(projection_file):
                with self._exit_projection_cache_lock:
                    if self._exit_projection_cache.get(key) is cached:
                        self._exit_projection_cache.move_to_end(key)
                        return cached[2]
        except (OSError, ValueError, TypeError):
            deps = None
        with self._exit_projection_cache_lock:
            self._exit_projection_cache.pop(key, None)
        verified = False
        try:
            resolved, snapshot = load_verified_snapshot(self.project, root, sample)
            raw = Path(sample['snapshot_path']); expected = raw if raw.is_absolute() else self.project / raw
            verified = resolved == expected.absolute()
            projection = project_exit_evidence(sample, snapshot)
        except (OSError, ValueError, json.JSONDecodeError):
            projection = project_exit_evidence({**sample, "exit_review":{**(sample.get("exit_review") or {}), "judgment_time":None}}, {"bars": []})
            projection["cutoff"] = (sample.get('post_entry_evolution') or {}).get('evidence_cutoff', (sample.get("exit_review") or {}).get("judgment_time"))
            if sample.get('post_entry_evolution') is None:
                projection["evidence_id"] = f"exit-review-evidence:{sample.get('strategy_id', '')}:{sample['id']}:{sample.get('revision', 1)}:{projection['cutoff']}"
            if projection["cutoff"] is not None: projection["status"] = "snapshot_unavailable"
        self._write(projection_file, projection)
        # Retain only fields used to build the index, not the large bar array.
        compact = {k: projection.get(k) for k in ('human_review', 'automatic_intervals')}
        measurements = projection.get('measurements') or {}
        compact['measurements_summary'] = {'status': measurements.get('status', 'unknown'),
            'reference_leg_status': (measurements.get('reference_leg') or {}).get('status', 'unknown'),
            'items_count': len(measurements.get('items', []))}
        try:
            if verified and deps is not None and deps == self._projection_dependencies(sample, root):
                projection_signature = self._projection_file_signature(projection_file)
                with self._exit_projection_cache_lock:
                    self._exit_projection_cache[key] = (deps, projection_signature, compact)
                    while len(self._exit_projection_cache) > 512:
                        self._exit_projection_cache.popitem(last=False)
        except (OSError, ValueError, TypeError):
            pass
        return compact
    def refresh_research(self,sid, *, _samples=None):
        """Refresh compact continuous-study inputs without creating a batch or touching AI-authored notes."""
        item=self._item(sid); self._require_continuous_layout(item)
        samples=self.samples(sid) if _samples is None else _samples
        contract=self.research_contract(sid, sample_count=len(samples)); paths={k:Path(v["absolute_path"]) for k,v in contract["paths"].items()}
        root=self._folder_path(item); sample_dir=self._machine_dir(item,"samples"); refs=[]
        index=[]
        for s in samples:
            row={k:s.get(k) for k in ("id","revision","purpose","main_judgment_time","contract_id","timeframe","dataset_id") if k in s}
            sample_file=sample_dir/f"{s['id']}.json"
            row["sample_path"]=str(sample_file.relative_to(root)).replace("\\","/")
            row["ma_attention"]=[{**{k:segment.get(k) for k in ("id","period","start_time","end_time")},
                                  "semantic_role":segment.get("semantic_role","unclassified")} for segment in (s.get("ma_segments") or [])]
            if s.get("purpose") == "evolution":
                # One move marked on several timeframes = one sample per timeframe sharing an event (ZPJ 2026-11-10):
                # research_meta.event_id, or the sample's own full name when empty (the first timeframe's sample).
                row["event_group"] = str((s.get("research_meta") or {}).get("event_id") or "").strip() or f"{sid}/{s['id']}"
                row["linked_samples"] = list((s.get("research_meta") or {}).get("linked_samples") or [])
                row["pullback_end_points"] = [p.get("time") for p in s.get("pullback_end_points") or [] if isinstance(p, dict)]
                row["entry_candle_boxes"] = int(s.get("entry_candles") is not None) + len(s.get("extra_entry_candles") or [])
                row["exit_candle_boxes"] = int(s.get("exit_candles") is not None) + len(s.get("extra_exit_candles") or [])
            synced = (s.get("research_meta") or {}).get("synced_from")
            if isinstance(synced, dict) and synced.get("sample"):
                # Filed from one part of a 行情演变 case (evolution_sync.py): same move as that case, count once.
                row["synced_from"] = synced.get("sample")
                row["event_group"] = str((s.get("research_meta") or {}).get("event_id") or "").strip() or synced["sample"]
            if s.get("purpose") == "exit" and s.get("research_object") == "ma":
                projection_file = sample_dir / "exit-review-evidence" / f"{s['id']}.r{int(s.get('revision', 1)):06d}.json"
                projection = self._exit_projection(s, root, projection_file)
                row["exit_review_evidence_path"] = str(projection_file.relative_to(root)).replace("\\", "/")
                if s.get('post_entry_evolution') is not None:
                    observation = s['post_entry_evolution']
                    row['post_entry_evolution_evidence_path'] = row['exit_review_evidence_path']
                    row['post_entry_evolution'] = {k: observation.get(k) for k in
                        ('state', 'direction_mode', 'direction_basis', 'linked_entry', 'overall_range', 'evidence_cutoff')}
                    row['post_entry_evolution']['state'] = projection.get('human_review', {}).get('state')
                    row['direction'] = s.get('direction')
                    row['automatic_intervals'] = projection.get('automatic_intervals', [])
                    row['state_availability'] = projection.get('human_review', {}).get('state_status')
                er = s.get("exit_review") or {}
                row["warning_type"] = er.get("warning_type")
                row["intent"] = er.get("intent")
                if er.get("s_anchor"):
                    row["s_anchor"] = {"time": er["s_anchor"].get("time"), "s_period": er["s_anchor"].get("s_period")}
                row["event_id"] = (s.get("research_meta") or {}).get("event_id")
                row["looked_at"] = er.get("looked_at", [])
                row["measurements_summary"] = projection['measurements_summary']
            index.append(row)
            refs.append({"sample_id":s["id"],"revision":s.get("revision",1),"sample_path":row["sample_path"],"dataset_id":s.get("dataset_id"),"snapshot_path":s.get("snapshot_path"),**({"exit_review_evidence_path":row["exit_review_evidence_path"]} if "exit_review_evidence_path" in row else {})})
            if 'post_entry_evolution_evidence_path' in row:
                refs[-1]['post_entry_evolution_evidence_path'] = row['post_entry_evolution_evidence_path']
        self._write(paths["sample_index"],{"schema":"continuous-sample-index/v1","strategy_id":sid,"storage_epoch":contract["storage_epoch"],"refreshed_at":now(),"sample_count":len(index),"samples":index})
        from matching_store import MatchingStore
        evidence=MatchingStore(self,lambda *_:None,recover=False).reviewed_evidence(sid)
        self._write(paths["reviewed_evidence"],evidence)
        self._write(paths["evaluated_matches"],evidence)
        basis={"schema":"continuous-research-basis/v1","strategy_id":sid,"storage_epoch":contract["storage_epoch"],"sample_refs":refs,"evaluated_fingerprints":sorted({m.get("fingerprint") for run in evidence.get("runs",[]) for m in run.get("matches",[]) if m.get("fingerprint")}),"reviewed_count":evidence.get("reviewed_count",0),"unreviewed_count":evidence.get("unreviewed_count",0)}
        self._write(paths["research_basis"],basis)
        source_prompt_version=EVOLUTION_PROMPT_VERSION if item.get("purpose")=="evolution" else PROMPT_VERSION
        prompt=read_review_prompt(source_prompt_version)
        paths["prompt"].write_text(prompt,encoding="utf-8")
        entry=("# 开始研究\n\n持续研究入口：先读取本目录的研究说明.md、验证记录.md 和候选规则.json，再读取根目录研究进度.md、样本总览.md；随后阅读系统记录/持续研究提示词.md、系统记录/samples/current-index.json 与系统记录/history/current-evaluated-evidence.json。离场均线先读取索引的 exit_review_evidence_path，按 cutoff 研究，状态 pending 或 snapshot_unavailable 不可作为判断证据；完整样本与未来行情仅供事后复核。索引中的 sample_path 指向完整样本 JSON，必须逐个读取以查看 main_judgment_time、ma_segments 的 semantic_role 与验证点值及其它完整注释。旧样本缺少 semantic_role 时按 unclassified 读取，不得据此追溯生成信号。\n\n不要创建新批次。需要完整行情时，按完整样本 JSON 中的 snapshot_path 读取并核验对应冻结文件。\n")
        paths["entrypoint"].write_text(entry,encoding="utf-8")
        self._archive_research_version(sid,paths,refs,evidence)
        contract["status"]["sample_count"]=len(samples); contract["status"]["last_refreshed_at"]=json.loads(paths["sample_index"].read_text(encoding="utf-8"))["refreshed_at"]
        self._write_md(item, samples, refresh_inputs=False)
        return {**contract,"refreshed":True,"prompt_version":"continuous-research/v2","source_prompt_version":source_prompt_version,"sample_index_count":len(index),"reviewed_count":evidence.get("reviewed_count",0)}
    def _archive_research_version(self,sid,paths,sample_refs,evidence):
        """Archive only changed current-research files, with their immutable input references."""
        history=paths["system_records"]/"history"; state_path=history/"research-version-state.json"
        try: state=json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError,json.JSONDecodeError): state={"version":0,"files":{},"latest":None}
        tracked=("study_note","validation_record","candidate_rule")
        companions=("research_basis","evaluated_matches")
        digests={}; changed={}
        for key in (*tracked,*companions):
            raw=paths[key].read_bytes(); digest=hashlib.sha256(raw).hexdigest(); digests[key]=digest
            bootstrap_candidate=False
            if key=="candidate_rule" and key not in state.get("files",{}):
                try: bootstrap_candidate=json.loads(raw).get("rule") is None
                except (ValueError,AttributeError): pass
            if key in tracked and not bootstrap_candidate and state.get("files",{}).get(key)!=digest and raw.strip(): changed[key]=raw
        if not changed: return
        for key in companions:
            raw=paths[key].read_bytes()
            if raw.strip(): changed[key]=raw
        version=int(state.get("version",0))+1; version_id=f"RV-{version:06d}"; folder=history/"research-versions"/version_id; folder.mkdir(parents=True,exist_ok=False)
        files={}
        for key,raw in changed.items():
            name=paths[key].name; (folder/name).write_bytes(raw); files[name]=hashlib.sha256(raw).hexdigest()
        refs_by_id={}
        item=self._item(sid); samples_dir=self._machine_dir(item,"samples"); root=self._folder_path(item)
        for ref in sample_refs:
            immutable_ref=dict(ref)
            revision_path=str((samples_dir/"revisions"/f"{ref['sample_id']}.r{int(ref.get('revision',1)):06d}.json").relative_to(root)).replace("\\","/")
            immutable_ref["current_sample_path"]=immutable_ref.get("sample_path")
            immutable_ref["sample_path"]=revision_path
            immutable_ref["revision_path"]=revision_path
            refs_by_id[ref["sample_id"]]=immutable_ref
        manifest={"schema":"continuous-research-version/v1","strategy_id":sid,"storage_epoch":item.get("storage_epoch"),"version":version,"version_id":version_id,"previous_version":state.get("latest"),"created_at":now(),"changed_files":files,"current_file_digests":digests,"input_samples":list(refs_by_id.values()),"evaluated_fingerprints":sorted({m.get("fingerprint") for run in evidence.get("runs",[]) for m in run.get("matches",[]) if m.get("fingerprint")})}
        self._write(folder/"manifest.json",manifest)
        self._write(state_path,{"version":version,"latest":version_id,"files":{key:digests[key] for key in tracked}})
    def delete_strategy(self, sid, *, delete_folder=False, expected_folder_path=None):
        """Remove a strategy from the catalog, optionally deleting its trusted v2 folder."""
        if type(delete_folder) is not bool:
            raise ValueError("delete_folder must be a boolean")
        if delete_folder and not isinstance(expected_folder_path, str):
            raise ValueError("expected_folder_path is required for permanent deletion")
        with self._lock():
            d = self._load(); item = d["strategies"].get(sid)
            if not item: raise KeyError("strategy not found")
            folder = self.validate_strategy_folder(item, recursive=delete_folder)
            folder_path = str(folder)
            folder_was_missing = not folder.exists()
            folder_deleted = False
            if delete_folder:
                legacy_root = self._normal_path(self.project / "strategy-research")
                if folder == legacy_root or legacy_root in folder.parents:
                    raise ValueError("permanent deletion is disabled for the legacy strategy-research archive")
                if item.get("storage_generation", "v2") not in ("v2", "continuous/v1") or not str(sid).startswith("STR-V2-"):
                    raise ValueError("permanent deletion is only available for registered v2 or continuous/v1 strategies")
                if not Path(expected_folder_path).is_absolute() or self._normal_path(expected_folder_path) != folder:
                    raise ValueError("strategy folder path changed; reload strategy details before retrying")
                # Recheck links and ownership immediately before touching disk.
                folder = self.validate_strategy_folder(item, recursive=True)
                try:
                    if folder.exists():
                        shutil.rmtree(folder)
                        if folder.exists():
                            raise OSError("strategy folder still exists after recursive deletion")
                        folder_deleted = True
                except Exception as exc:
                    raise RuntimeError(f"目录未完整删除，策略仍保留，部分文件可能已删除: {exc}") from exc
            d["strategies"].pop(sid)
            try:
                self._save(d)
            except Exception as exc:
                raise RuntimeError(f"策略索引保存失败；目录可能已删除，请保留策略 {sid} 的登记并重试: {exc}") from exc
            return {**item, "strategy": item, "folder_path": folder_path, "folder_deleted": folder_deleted, "folder_was_missing": bool(delete_folder and folder_was_missing)}
    def sample(self, sid, sample_id, include_deleted=False):
        """One sample by id, reading only its own file. KeyError when unknown, missing or deleted."""
        item = self._item(sid)
        if str(sample_id) not in [str(n) for n in item.get("sample_ids", [])]:
            raise KeyError(f"sample not found: {sample_id}")
        p = self._machine_dir(item, "samples") / f"{sample_id}.json"
        if not p.exists():
            raise KeyError(f"sample not found: {sample_id}")
        x = json.loads(p.read_text(encoding="utf-8"))
        if x.get("deleted") and not include_deleted:
            raise KeyError(f"sample not found: {sample_id}")
        return x
    def sample_count(self, sid):
        """len(self.samples(sid)) without parsing every sample again: each file's deleted flag is remembered until its
        mtime or size changes (S-Trend sample files are tens of KB each; 2026-11-15)."""
        item = self._item(sid); root = self._machine_dir(item, "samples"); n = 0
        cache = self.__dict__.setdefault("_deleted_flags", {})
        for sample_id in item.get("sample_ids", []):
            p = root / f"{sample_id}.json"
            try:
                st = p.stat()
            except FileNotFoundError:
                continue
            token = (st.st_mtime_ns, st.st_size); hit = cache.get(str(p))
            if hit is None or hit[0] != token:
                hit = (token, bool(json.loads(p.read_text(encoding="utf-8")).get("deleted"))); cache[str(p)] = hit
            if not hit[1]: n += 1
        return n
    def samples(self, sid, include_deleted=False):
        item = self._item(sid); out = []
        for n in item.get("sample_ids", []):
            p = self._machine_dir(item, "samples") / f"{n}.json"
            if p.exists():
                x = json.loads(p.read_text(encoding="utf-8"))
                if include_deleted or not x.get("deleted"): out.append(x)
        return out
    def _validate(self, p):
        # Tianqin channel symbols can contain '@' (for example KQ.i@DCE.p).
        # fullmatch is intentional: '$' also accepts a position before a final
        # newline, which would let malformed IDs through.
        if not re.fullmatch(r"[A-Za-z0-9_.:@-]+", str(p.get("dataset_id", ""))): raise ValueError("invalid dataset_id")
        validate_structure(p)
    @staticmethod
    def _snapshot_rows(snapshot):
        rows = snapshot.get("bars", []) if isinstance(snapshot, dict) else []
        return [row for row in rows if isinstance(row, dict) and all(_finite(row.get(k)) for k in ("open", "high", "low", "close"))]

    @staticmethod
    def _snapshot_time(row):
        value = row.get("time", row.get("source_time"))
        try:
            return float(value)
        except (TypeError, ValueError):
            # ISO strings and opaque test fixture times are still useful for
            # ordering; preserve their textual order when no numeric time is
            # available.
            return str(value or "")

    @classmethod
    def _chart_svg(cls, sample, snapshot):
        """Render only the frozen chart evidence, never the research UI.

        The SVG is intentionally self contained: it can be opened from a
        Markdown link without the server or the current live dataset.  All
        geometry comes from the bars stored in the immutable dataset snapshot.
        """
        raise ValueError("static_chart_generation_disabled")
        plot_rows = cls._snapshot_rows(snapshot)
        if not plot_rows:
            raise ValueError("snapshot contains no plottable bars")
        rows = snapshot.get("bars", [])
        if sample.get("purpose") == "evolution":
            return cls._evolution_chart_svg(sample, snapshot, snapshot.get("bars", []))
        esc = lambda value: html.escape(str(value), quote=True)
        width, height, left, right, top, bottom = 1200, 700, 72, 24, 54, 58
        plot_w, plot_h = width - left - right, height - top - bottom
        lows = [float(r["low"]) for r in plot_rows]; highs = [float(r["high"]) for r in plot_rows]
        for key in ("context", "entry_ma", "entry_candles", "exit_ma", "exit_candles", "entry_region"):
            box = sample.get(key)
            if isinstance(box, dict):
                if _finite(box.get("low")): lows.append(float(box["low"]))
                if _finite(box.get("high")): highs.append(float(box["high"]))
        for stage in sample.get("process_stages", []):
            box=stage.get("box",{})
            if _finite(box.get("low")): lows.append(float(box["low"]))
            if _finite(box.get("high")): highs.append(float(box["high"]))
        stop_loss = sample.get("entry_stop_loss")
        if isinstance(stop_loss, dict) and _finite(stop_loss.get("price")):
            lows.append(float(stop_loss["price"]))
            highs.append(float(stop_loss["price"]))
        for line in sample.get("add_position_stop_losses", []):
            if isinstance(line, dict) and _finite(line.get("price")):
                lows.append(float(line["price"]))
                highs.append(float(line["price"]))
        for point in sample.get("add_position_points", []):
            if isinstance(point, dict) and _finite(point.get("price")):
                lows.append(float(point["price"]))
                highs.append(float(point["price"]))
        for segment in sample.get("ma_segments", []):
            for point in segment.get("display_points", []) if isinstance(segment, dict) else []:
                if isinstance(point, dict) and _finite(point.get("value")):
                    lows.append(float(point["value"]))
                    highs.append(float(point["value"]))
        lo, hi = min(lows), max(highs)
        pad = max((hi - lo) * .08, abs(hi) * .001, 1e-9); lo -= pad; hi += pad
        step = plot_w / max(len(rows), 1); candle_w = max(1.0, min(12.0, step * .62))
        def x(index): return left + (index + .5) * step
        def y(value): return top + (hi - float(value)) / (hi - lo) * plot_h
        by_time = {}
        for index, row in enumerate(rows):
            if not isinstance(row, dict): continue
            for key in ("time", "source_time"):
                if row.get(key) is not None: by_time[str(row[key])] = index
        def endpoint(value): return by_time.get(str(value))
        parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
                 f'<title>{esc(sample.get("contract_id"))} {esc(sample.get("timeframe"))} {esc(sample.get("id"))}</title>',
                 '<rect width="100%" height="100%" fill="#111827"/>',
                 f'<text x="{left}" y="28" fill="#f3f4f6" font-family="sans-serif" font-size="18">{esc(sample.get("contract_id"))} · {esc(sample.get("timeframe"))} · {esc(sample.get("id"))} · frozen chart evidence</text>',
                 f'<rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" fill="#0f172a" stroke="#64748b"/>']
        for n in range(5):
            value = lo + (hi - lo) * n / 4; yy = y(value)
            parts.append(f'<path d="M {left} {yy:.2f} H {left + plot_w}" stroke="#263449"/>')
            parts.append(f'<text x="8" y="{yy + 4:.2f}" fill="#cbd5e1" font-size="11">{value:g}</text>')
        for index, row in enumerate(rows):
            if not isinstance(row, dict) or not all(_finite(row.get(k)) for k in ("open", "high", "low", "close")): continue
            xx = x(index); color = "#22c55e" if float(row["close"]) >= float(row["open"]) else "#ef4444"
            parts.append(f'<path d="M {xx:.2f} {y(row["high"]):.2f} V {y(row["low"]):.2f}" stroke="{color}"/>')
            body_y = min(y(row["open"]), y(row["close"])); body_h = max(1, abs(y(row["close"]) - y(row["open"])))
            parts.append(f'<rect x="{xx - candle_w / 2:.2f}" y="{body_y:.2f}" width="{candle_w:.2f}" height="{body_h:.2f}" fill="{color}"/>')
        configs = sample.get("ma_config", {})
        configs = configs.get("mas", configs.get("periods", [])) if isinstance(configs, dict) else configs
        default_colors = {3:"#6D7C95",5:"#3699B5",10:"#000000",20:"#E52DB7",35:"#FF5400",50:"#C9DDC5",60:"#2D871B",120:"#D2D2F4",168:"#5252EA"}
        if not configs: configs = [{"period": p, "color": c, "width": 2} for p, c in default_colors.items()]
        mas = []
        for entry in configs if isinstance(configs, list) else []:
            if isinstance(entry, dict): period, color, line_width = entry.get("period"), entry.get("color", "#2563eb"), entry.get("width", 2)
            else: period, color, line_width = entry, default_colors.get(entry, "#2563eb"), 2
            try: period = int(period); line_width = float(line_width)
            except (TypeError, ValueError): continue
            if period > 0 and math.isfinite(line_width) and re.fullmatch(r"#[0-9a-fA-F]{6}", str(color)): mas.append((period, str(color), max(.5, min(line_width, 8))))
        periods = [p for p, _, _ in mas]
        for period, color, line_width in mas:
            segments = []; pts = []
            window = []
            for index, row in enumerate(rows):
                valid = isinstance(row, dict) and row.get("is_complete") is True and _finite(row.get("close")) and all(_finite(row.get(k)) for k in ("open", "high", "low"))
                gap = isinstance(row, dict) and (row.get("gap_before") is True or str(row.get("gap_before", "")).lower() in ("true", "yes", "1"))
                if not valid or gap:
                    if len(pts) > 1: segments.append(pts)
                    pts = []
                    window = []
                    if not valid: continue
                window.append(float(row["close"]))
                if len(window) > period: window.pop(0)
                if len(window) == period: pts.append(f"{x(index):.2f},{y(sum(window) / period):.2f}")
            if len(pts) > 1: segments.append(pts)
            for segment in segments: parts.append(f'<polyline points="{" ".join(segment)}" fill="none" stroke="{color}" stroke-width="{line_width:g}"/>')
        # Freeze the manually brushed MA path exactly as reconstructed by the
        # backend. Break lines at source gaps; render isolated points visibly.
        default_ma_colors = {3:"#6D7C95",5:"#3699B5",10:"#000000",20:"#E52DB7",35:"#FF5400",50:"#C9DDC5",60:"#2D871B",120:"#D2D2F4",168:"#5252EA"}
        attention_ma_colors = dict(default_ma_colors)
        configured = sample.get("ma_config", {})
        configured = configured.get("mas", configured.get("periods", [])) if isinstance(configured, dict) else configured
        for entry in configured if isinstance(configured, list) else []:
            if isinstance(entry, dict):
                try: configured_period = int(entry.get("period"))
                except (TypeError, ValueError): continue
                if re.fullmatch(r"#[0-9a-fA-F]{6}", str(entry.get("color", ""))):
                    attention_ma_colors[configured_period] = str(entry["color"])
        attention_periods = []
        def attention_point(cx, cy, color):
            parts.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="4.2" fill="none" stroke="#f8fafc" stroke-width="1.7"/>')
            parts.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="2.8" fill="{color}"/>')
        def attention_line(path, color):
            points = " ".join(f"{px:.2f},{py:.2f}" for px, py in path)
            parts.append(f'<polyline points="{points}" fill="none" stroke="#f8fafc" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"/>')
            parts.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>')
        for segment_index, segment in enumerate(sample.get("ma_segments", [])):
            if not isinstance(segment, dict):
                continue
            color = attention_ma_colors.get(segment.get("period"), "#2563eb")
            if segment.get("period") not in attention_periods:
                attention_periods.append(segment.get("period"))
            path = []
            for point in segment.get("display_points", []):
                index = endpoint(point.get("time"))
                value = point.get("value")
                gap_before = point.get("gap_before") is True
                if index is None or not _finite(value):
                    if len(path) == 1:
                        attention_point(*path[0], color)
                    elif len(path) > 1:
                        attention_line(path, color)
                    path = []
                    continue
                if gap_before and path:
                    if len(path) == 1:
                        attention_point(*path[0], color)
                    else:
                        attention_line(path, color)
                    path = []
                path.append((x(index), y(value)))
            if len(path) == 1:
                attention_point(*path[0], color)
            elif len(path) > 1:
                attention_line(path, color)
        legend_rows = min(len(attention_periods), 9)
        if legend_rows:
            parts.append(f'<rect x="{left+3}" y="{top+3}" width="132" height="{10+legend_rows*13+(12 if len(attention_periods)>9 else 0)}" rx="3" fill="#0f172a" fill-opacity=".92" stroke="#94a3b8" stroke-opacity=".6"/>')
        for index, period in enumerate(attention_periods[:9]):
            color = attention_ma_colors.get(period, "#2563eb")
            yy = top + 14 + index*13
            parts.append(f'<line x1="{left+9}" x2="{left+24}" y1="{yy-3}" y2="{yy-3}" stroke="#f8fafc" stroke-width="5" stroke-linecap="round"/><line x1="{left+9}" x2="{left+24}" y1="{yy-3}" y2="{yy-3}" stroke="{color}" stroke-width="3" stroke-linecap="round"/>')
            parts.append(f'<text x="{left+29}" y="{yy}" fill="#f8fafc" font-size="10">MA{esc(period)} 人工关注</text>')
        if len(attention_periods) > 9:
            parts.append(f'<text x="{left+9}" y="{top+14+9*13}" fill="#f8fafc" font-size="10">另有 {len(attention_periods)-9} 个关注周期</text>')
        box_colors = {"context": "#94a3b8", "entry_ma": "#f59e0b", "entry_candles": "#f97316", "exit_ma": "#38bdf8", "exit_candles": "#a78bfa", "entry_region": "#64748b"}
        for key, color in box_colors.items():
            box = sample.get(key)
            if not isinstance(box, dict): continue
            a, z = endpoint(box.get("start_time")), endpoint(box.get("end_time"))
            if a is None or z is None: continue
            x1, x2 = x(min(a, z)) - step / 2, x(max(a, z)) + step / 2
            yy1, yy2 = y(box["high"]), y(box["low"])
            parts.append(f'<rect x="{x1:.2f}" y="{min(yy1, yy2):.2f}" width="{max(1, x2 - x1):.2f}" height="{max(1, abs(yy2 - yy1)):.2f}" fill="{color}" fill-opacity=".10" stroke="{color}" stroke-dasharray="5 3"/>')
        for i,stage in enumerate(sample.get("process_stages", [])):
            box=stage.get("box",{}); a,z=endpoint(box.get("start_time")),endpoint(box.get("end_time"))
            if a is None or z is None: continue
            stage_colors=("#2563eb", "#d97706", "#9333ea", "#0891b2", "#be123c", "#15803d")
            color=stage_colors[i % len(stage_colors)]; x1,x2=x(min(a,z))-step/2,x(max(a,z))+step/2
            yy1,yy2=y(box["high"]),y(box["low"])
            parts.append(f'<rect x="{x1:.2f}" y="{min(yy1,yy2):.2f}" width="{max(1,x2-x1):.2f}" height="{max(1,abs(yy2-yy1)):.2f}" fill="{color}" fill-opacity=".16" stroke="{color}" stroke-dasharray="3 2"/><text x="{x1+3:.2f}" y="{min(yy1,yy2)+13:.2f}" fill="{color}" font-size="11">PROCESS {i+1}: {esc(stage.get("name", ""))}</text>')
        stop_loss = sample.get("entry_stop_loss")
        if isinstance(stop_loss, dict) and _finite(stop_loss.get("price")):
            a, z = endpoint(stop_loss.get("start_time")), endpoint(stop_loss.get("end_time"))
            if a is not None and z is not None:
                x1, x2 = x(min(a, z)) - step / 2, x(max(a, z)) + step / 2
                yy = y(stop_loss["price"])
                source_label = {"low": "LOW", "high": "HIGH", "open": "OPEN", "close": "CLOSE", "manual": "MANUAL"}.get(stop_loss.get("price_source", "manual"), "MANUAL")
                parts.append(f'<line x1="{x1:.2f}" x2="{x2:.2f}" y1="{yy:.2f}" y2="{yy:.2f}" stroke="#dc2626" stroke-width="2.2" stroke-dasharray="8 4"/><text x="{x1 + 5:.2f}" y="{yy - 7:.2f}" fill="#dc2626" font-size="12">ENTRY STOP-LOSS ({source_label})</text>')
        for i, line in enumerate(sample.get("add_position_stop_losses", [])):
            a, z = endpoint(line.get("start_time")), endpoint(line.get("end_time"))
            if a is None or z is None: continue
            x1, x2 = x(min(a, z)) - step / 2, x(max(a, z)) + step / 2
            yy = y(line["price"])
            source_label = {"low": "LOW", "high": "HIGH", "open": "OPEN", "close": "CLOSE", "manual": "MANUAL"}.get(line.get("price_source", "manual"), "MANUAL")
            stop_label = ("默认止损参考" if line.get("source") == "auto" else "止损参考（已调整）") if line.get("point_id") else "加仓止损点（历史标注）"
            relation = f"（关联点 {line.get('point_id')}）" if line.get("point_id") else ""
            parts.append(f'<line x1="{x1:.2f}" x2="{x2:.2f}" y1="{yy:.2f}" y2="{yy:.2f}" stroke="#7c3aed" stroke-width="2.2" stroke-dasharray="5 3"/><text x="{x1 + 5:.2f}" y="{yy - 7:.2f}" fill="#7c3aed" font-size="12">{stop_label} {i + 1} ({source_label}{relation})</text>')
        for i, point in enumerate(sample.get("add_position_points", [])):
            index = endpoint(point.get("time"))
            if index is None: continue
            cx, cy = x(index), y(point["price"])
            point_label = "补充入场点" if point.get("annotation_role") == "supplemental_entry" else "加仓"
            parts.append(f'<path d="M {cx:.2f} {cy-7:.2f} L {cx+7:.2f} {cy:.2f} L {cx:.2f} {cy+7:.2f} L {cx-7:.2f} {cy:.2f} Z" fill="#7c3aed" stroke="#ffffff" stroke-width="1.5"/><text x="{cx+9:.2f}" y="{cy-8:.2f}" fill="#7c3aed" font-size="12">{point_label} {i + 1}</text>')
        for key, color, label, mode in (("entry_time", "#facc15", "ENTRY", sample.get("entry_price_mode", "close")), ("exit_time", "#f0abfc", "EXIT", sample.get("exit_price_mode", "close"))):
            index = endpoint(sample.get(key))
            if index is None: continue
            row = rows[index]; price = row.get("open" if mode == "open" else "close")
            parts.append(f'<circle cx="{x(index):.2f}" cy="{y(price):.2f}" r="5" fill="{color}" stroke="#111827" stroke-width="2"/><text x="{x(index) + 8:.2f}" y="{y(price) - 8:.2f}" fill="{color}" font-size="12">{label}</text>')
        for key,color,label in (("observation_time","#f97316","OBSERVATION"),("confirmation_time","#22d3ee","CONFIRMATION")):
            index=endpoint(sample.get(key))
            if index is None: continue
            price=rows[index].get("close")
            parts.append(f'<path d="M {x(index)-6:.2f} {y(price)-6:.2f} L {x(index)+6:.2f} {y(price)+6:.2f} M {x(index)+6:.2f} {y(price)-6:.2f} L {x(index)-6:.2f} {y(price)+6:.2f}" stroke="{color}" stroke-width="2"/><text x="{x(index)+8:.2f}" y="{y(price)+16:.2f}" fill="{color}" font-size="11">{label}</text>')
        watermark = sample.get("_strategy_watermark")
        if isinstance(watermark, dict):
            name = str(watermark.get("name", "")).strip()
            if len(name) > 16: name = name[:15] + "…"
            label = f'{name} · {watermark.get("id", "")}'.strip(" ·")
            parts.append(f'<defs><clipPath id="plot-watermark-clip"><rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}"/></clipPath></defs>')
            parts.append(f'<text x="{left + plot_w / 2:.2f}" y="{top + plot_h / 2:.2f}" text-anchor="middle" dominant-baseline="middle" clip-path="url(#plot-watermark-clip)" fill="#94a3b8" fill-opacity=".18" font-family="Microsoft YaHei, sans-serif" font-size="40" font-weight="700" pointer-events="none">{esc(label)}</text>')
            parts.append(f'<text x="{left}" y="{height - 51}" fill="#94a3b8" font-size="11">策略水印：{esc(label)}</text>')
        if sample.get("ma_segments"):
            parts.append(f'<text x="{left}" y="{height-34}" fill="#cbd5e1" font-size="10">人工 MA 路径按 displaySma 显示；严格研究 SMA 按完成柱及 gap_before 重置，数值/缺失原因见样本 JSON。</text>')
        parts += [f'<text x="{left}" y="{height - 18}" fill="#cbd5e1" font-size="11">bars: {len(rows)} · MA: {", ".join(map(str, periods)) or "none"} · frozen source: {esc(snapshot.get("dataset_id"))}</text>', '</svg>']
        return "".join(parts)

    @classmethod
    def _evolution_chart_svg(cls, sample, snapshot, rows=None):
        """Render the overall range and ordered narrative stages from frozen bars."""
        raise ValueError("static_chart_generation_disabled")
        rows = rows or cls._snapshot_rows(snapshot)
        if not rows: raise ValueError("snapshot contains no plottable bars")
        esc = lambda value: html.escape(str(value), quote=True)
        by_time = {}
        for i, row in enumerate(rows):
            if not isinstance(row,dict): continue
            for key in ("time", "source_time"):
                if row.get(key) is not None: by_time[str(row[key])] = i
        overall = sample["overall_range"]
        a, z = by_time.get(str(overall["start_time"])), by_time.get(str(overall["end_time"]))
        if a is None or z is None or a > z: raise ValueError("evolution overall range is unavailable in frozen bars")
        time_basis=sample.get("time_basis") or "source time basis unavailable"
        # `time` may be a drawing coordinate synthesized from a wall clock
        # (for Tianqin it is encoded as UTC while source_time retains the
        # provider wall clock). Never timezone-convert that plotting key.
        def source_time_label(row):
            if isinstance(row,dict):
                value=row.get("source_time")
                if value in (None, ""): value=row.get("bar_end")
                if value not in (None, ""): return str(value)
                value=row.get("time")
            else: value=row
            return f"{value} (raw plotting key; time_basis={time_basis})"
        def endpoint_label(value):
            entry=next((row for row in rows if isinstance(row,dict) and value is not None and str(value) in (str(row.get("time")),str(row.get("source_time")),str(row.get("bar_end")))),None)
            return source_time_label(entry) if entry else f"{value} (raw plotting key; time_basis={time_basis})"
        visible = rows[a:z + 1]
        stage_count=len(sample.get("stages",[])); legend_rows=max(1,(stage_count+2)//3)
        width, height, left, right, top, bottom = 1440, 860+max(0,legend_rows-2)*22, 90, 36, 112+legend_rows*22, 72
        plot_w, plot_h = width-left-right, height-top-bottom
        vlo, vhi = float(overall["low"]), float(overall["high"])
        if vlo == vhi:
            pad = max(abs(vlo)*.005, 1e-9); vlo -= pad; vhi += pad
        lo, hi = vlo, vhi
        step = plot_w / max(len(visible), 1); candle_w=max(1.0,min(12.0,step*.58))
        def x(i): return left + (i + .5) * step
        def y(v): return top + (hi-float(v))/(hi-lo)*plot_h
        parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
            f'<title>{esc(sample.get("title"))} · {esc(sample.get("id"))}</title>',
            '<rect width="100%" height="100%" fill="#ffffff"/>',
            f'<text x="{left}" y="34" fill="#172033" font-family="Microsoft YaHei, sans-serif" font-size="22" font-weight="700">{esc(sample.get("id"))}｜{esc(sample.get("title"))}</text>',
            f'<text x="{left}" y="62" fill="#475569" font-family="Microsoft YaHei, sans-serif" font-size="13">{esc(sample.get("contract_id"))} · {esc(sample.get("timeframe"))} · 总体范围 {esc(endpoint_label(overall["start_time"]))} 至 {esc(endpoint_label(overall["end_time"]))} · time_basis={esc(time_basis)}</text>',
            f'<rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" fill="#fbfdff" stroke="#0f766e" stroke-width="2.5" stroke-dasharray="9 4"/>']
        for n in range(5):
            value=lo+(hi-lo)*n/4; yy=y(value)
            parts.append(f'<text x="8" y="{yy+4:.2f}" fill="#475569" font-family="Microsoft YaHei, sans-serif" font-size="11">{value:g}</text>')
        for i,row in enumerate(visible):
            if not isinstance(row,dict) or row.get("is_complete") is not True or not all(_finite(row.get(k)) for k in ("open","high","low","close")): continue
            xx=x(i); up=float(row["close"])>=float(row["open"]); color="#d64b4b" if up else "#171b22"
            parts.append(f'<path d="M {xx:.2f} {y(row["high"]):.2f} V {y(row["low"]):.2f}" stroke="{color}"/>')
            by=min(y(row["open"]),y(row["close"])); bh=max(1,abs(y(row["close"])-y(row["open"])))
            fill="#ffffff" if up else "#171b22"
            parts.append(f'<rect x="{xx-candle_w/2:.2f}" y="{by:.2f}" width="{candle_w:.2f}" height="{bh:.2f}" fill="{fill}" stroke="{color}" stroke-width="1.25"/>')
        configs=sample.get("ma_config") or []
        if isinstance(configs,dict): configs=configs.get("mas",configs.get("periods",[]))
        mas=[]
        if isinstance(configs,list):
            for item in configs:
                if isinstance(item,dict):
                    period=item.get("period"); color=item.get("color") or "#2563eb"; line_width=item.get("width",1.5)
                else: period=item; color="#2563eb"; line_width=1.5
                try: period=int(period); line_width=float(line_width)
                except (TypeError,ValueError): continue
                if period>0 and math.isfinite(line_width) and re.fullmatch(r"#[0-9a-fA-F]{3,8}",str(color)): mas.append((period,str(color),max(.5,min(line_width,8))))
        for period,color,line_width in mas:
            segments=[]; points=[]
            # Compute against all frozen history. Incomplete or malformed rows
            # reset the rolling window so a missing bar cannot be bridged.
            window=[]
            for idx,row in enumerate(rows):
                valid=isinstance(row,dict) and row.get("is_complete") is True and _finite(row.get("close")) and all(_finite(row.get(k)) for k in ("open","high","low"))
                if not valid:
                    if len(points)>1: segments.append(points)
                    points=[]; window=[]; continue
                gap_value=row.get("gap_before")
                if gap_value is True or str(gap_value).lower() in ("true","yes","1"):
                    if len(points)>1: segments.append(points)
                    points=[]; window=[]
                window.append(float(row["close"]))
                if len(window)>period: window.pop(0)
                if a<=idx<=z and len(window)==period: points.append(f"{x(idx-a):.2f},{y(sum(window)/period):.2f}")
            if len(points)>1: segments.append(points)
            for segment in segments: parts.append(f'<polyline points="{" ".join(segment)}" fill="none" stroke="{esc(color)}" stroke-width="{line_width:g}"/>')
        colors=("#2563eb","#d97706","#9333ea","#0891b2","#be123c","#15803d")
        for n,stage in enumerate(sample.get("stages",[]),1):
            box=stage["box"]; si,ei=by_time.get(str(box["start_time"])),by_time.get(str(box["end_time"]))
            if si is None or ei is None: continue
            color=colors[(n-1)%len(colors)]; sx=x(si-a)-step/2; ex=x(ei-a)+step/2
            yy1,yy2=y(box["high"]),y(box["low"])
            parts.append(f'<rect x="{sx:.2f}" y="{min(yy1,yy2):.2f}" width="{max(1,ex-sx):.2f}" height="{max(1,abs(yy2-yy1)):.2f}" fill="{color}" fill-opacity=".12" stroke="{color}" stroke-width="2"/>')
            parts.append(f'<rect x="{sx+4:.2f}" y="{max(top+3,min(yy1,yy2)+4):.2f}" width="34" height="22" rx="5" fill="{color}"/>')
            parts.append(f'<text x="{sx+21:.2f}" y="{max(top+19,min(yy1,yy2)+20):.2f}" text-anchor="middle" fill="#ffffff" font-family="Microsoft YaHei, sans-serif" font-size="13" font-weight="700">{n}</text>')
            label=str(stage.get("name","")); label_display=label if len(label)<=34 else label[:33]+"…"
            legend_x=left+((n-1)%3)*(plot_w/3); legend_y=86+((n-1)//3)*22
            parts.append(f'<text x="{legend_x:.2f}" y="{legend_y:.2f}" fill="{color}" font-family="Microsoft YaHei, sans-serif" font-size="13"><title>{esc(label)}</title>{n}. {esc(label_display)}</text>')
        for tick_index in sorted(set((0,len(visible)//2,len(visible)-1))):
            row=visible[tick_index]
            if not isinstance(row,dict): continue
            label=source_time_label(row)
            label=label if len(str(label))<=35 else str(label)[:34]+"…"
            tick_x=x(tick_index)
            parts.append(f'<path d="M {tick_x:.2f} {top+plot_h} V {top+plot_h+5}" stroke="#64748b"/><text x="{tick_x:.2f}" y="{top+plot_h+21}" text-anchor="middle" fill="#475569" font-family="Microsoft YaHei, sans-serif" font-size="10">{esc(label)}</text>')
        periods_label=", ".join(str(m[0]) for m in mas) or "无"
        watermark = sample.get("_strategy_watermark")
        if isinstance(watermark, dict):
            name = str(watermark.get("name", "")).strip()
            if len(name) > 16: name = name[:15] + "…"
            label = f'{name} · {watermark.get("id", "")}'.strip(" ·")
            parts.append(f'<defs><clipPath id="plot-watermark-clip"><rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}"/></clipPath></defs>')
            parts.append(f'<text x="{left + plot_w / 2:.2f}" y="{top + plot_h / 2:.2f}" text-anchor="middle" dominant-baseline="middle" clip-path="url(#plot-watermark-clip)" fill="#94a3b8" fill-opacity=".18" font-family="Microsoft YaHei, sans-serif" font-size="40" font-weight="700" pointer-events="none">{esc(label)}</text>')
            parts.append(f'<text x="{left}" y="{height-42}" fill="#94a3b8" font-family="Microsoft YaHei, sans-serif" font-size="11">策略水印：{esc(label)}</text>')
        parts += [f'<text x="{left}" y="{height-24}" fill="#475569" font-family="Microsoft YaHei, sans-serif" font-size="12">{len(visible)} 根范围内K线 · MA periods={esc(periods_label)} · 完成柱 SMA 在不完整/无效柱及 gap_before 处重置，使用总体范围前完整冻结历史预热 · 数据集 {esc(snapshot.get("dataset_id"))}</text>','</svg>']
        return "".join(parts)

    def _save_snapshot(self, item, sample, snapshot, *, render_chart=False):
        if type(render_chart) is not bool: raise ValueError("render_chart must be a boolean")
        if render_chart: raise ValueError("static_chart_generation_disabled")
        if not self._snapshot_rows(snapshot):
            raise ValueError("snapshot contains no plottable bars")
        raw = canonical_json_bytes(snapshot); digest = hashlib.sha256(raw).hexdigest()[:24]
        path = self._machine_dir(item, "datasets") / f"{safe_name(str(sample['dataset_id']))}-{digest}.json"
        if compression_enabled():
            assert_default_research_root(self.project, self.root)
            if path.exists():
                existing_sample = {**sample, "snapshot_path": str(path.relative_to(self.project)).replace("\\", "/")}
                _, existing = load_verified_snapshot(self.project, self._folder_path(item), existing_sample)
                if canonical_json_bytes(existing) != raw:
                    raise ValueError("existing snapshot path contains different data")
            else:
                write_reference_file(self.project, path, raw)
        else:
            self._write(path, snapshot)
        sample["snapshot_path"] = str(path.relative_to(self.project)).replace("\\", "/") if path.is_relative_to(self.project) else str(path)
        for key in ("source", "source_manifest", "source_paths", "time_basis", "aggregation_policy", "review_flags"):
            if key in snapshot and key not in sample: sample[key] = snapshot[key]
        sample["snapshot_status"] = "created"
        # Each current revision describes only artifacts created for that
        # revision. Older revision JSON and SVG files remain available.
        for key in ("chart_snapshot_path", "snapshot_image_path", "chart_snapshot_error", "snapshot_image_error", "snapshot_error"):
            sample.pop(key, None)
        sample["chart_snapshot_status"] = "not_requested"
        sample["snapshot_image_status"] = "not_requested"
    def add_sample(self, sid, payload, *, source_match=None, source_annotation=None, idempotent=False, render_chart=False):
        if type(idempotent) is not bool: raise ValueError("idempotent must be a boolean")
        if type(render_chart) is not bool: raise ValueError("render_chart must be a boolean")
        if render_chart: raise ValueError("static_chart_generation_disabled")
        if idempotent and source_match is None: raise ValueError("idempotent collection requires source_match")
        payload = normalize_sample(payload)
        from post_entry_evolution import is_observation, resolve_link, enrich_observation
        if is_observation(payload):
            payload, linked_snapshot = resolve_link(self, sid, payload)
            snapshot = linked_snapshot or payload.get('dataset_snapshot') or payload.get('snapshot')
            if not snapshot:
                raise ValueError('post-entry observation requires a frozen snapshot')
            payload = enrich_observation(payload, snapshot['bars'])
            if linked_snapshot is not None:
                payload['dataset_snapshot'] = linked_snapshot
        if "correction_history" in payload: raise ValueError("correction_history is server-owned")
        if "source_match" in payload: raise ValueError("source_match is server-owned")
        if "source_annotation" in payload: raise ValueError("source_annotation is server-owned")
        with self._lock():
            d = self._load(); item = d["strategies"].get(sid)
            if not item: raise KeyError("strategy not found")
            entry_continuation = item.get('purpose', 'entry') == 'entry' and item.get('research_object', 'ma') == 'ma'
            request_id = payload.get('client_request_id') if is_observation(payload) or entry_continuation else None
            request_digest = None
            if request_id:
                if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,128}', request_id):
                    raise ValueError('invalid client_request_id')
                # Keep retry identity independent of generated provenance and
                # snapshot serialization. The request still covers every
                # editable annotation and the fixed market-data identity.
                request_content = {k: payload.get(k) for k in (
                    'schema_version', 'purpose', 'research_object', 'focus_ma_periods',
                    'contract_id', 'timeframe', 'dataset_id', 'direction', 'category',
                    'outcome', 'ma_config', 'note', 'title', 'entry_time', 'exit_time',
                    'entry_price_mode', 'exit_price_mode', 'main_judgment_time',
                    'observation_time', 'confirmation_time', 'context', 'context_note', 'entry_region',
                    'entry_ma', 'entry_candles', 'exit_ma', 'exit_candles',
                    'entry_stop_loss', 'process_stages', 'research_meta',
                    'add_position_points', 'add_position_stop_losses', 'exit_review',
                    'post_entry_evolution', 'ma_segments')}
                request_digest = hashlib.sha256(canonical_json_bytes(request_content)).hexdigest()
                prior = next((s for s in self.samples(sid, include_deleted=True) if s.get('client_request_id') == request_id), None)
                if prior is not None:
                    if prior.get('client_request_digest') != request_digest:
                        raise ValueError('client_request_id already exists with different content')
                    return prior
            if 'client_request_digest' in payload:
                raise ValueError('client_request_digest is server-owned')
            if payload.get("purpose", item.get("purpose", "entry")) != item.get("purpose", "entry"):
                raise ValueError("sample purpose does not match strategy purpose")
            payload.setdefault("purpose", item.get("purpose", "entry"))
            if item.get("purpose") != "evolution":
                for key, value in (("research_object", item.get("research_object", "ma")), ("focus_ma_periods", item.get("focus_ma_periods", []))):
                    if key in payload and payload[key] != value: raise ValueError(f"sample {key} does not match strategy")
                payload["research_object"] = item.get("research_object", "ma")
                payload["focus_ma_periods"] = list(item.get("focus_ma_periods", []))
                payload.setdefault("outcome", "pending")
                payload.setdefault("category", "pending")
            payload.setdefault("strategy_context", {"purpose": item.get("purpose", "entry"), "research_object": item.get("research_object", None if item.get("purpose") == "evolution" else "ma"), "focus_ma_periods": list(item.get("focus_ma_periods", []))})
            payload.setdefault("storage_generation", "continuous/v1" if item.get("storage_layout")==CONTINUOUS_LAYOUT else "v2")
            if source_match is not None:
                if not isinstance(source_match,dict) or set(source_match)!={"fingerprint","run_id","match_id","rule_id","rule_version"} or source_match.get("strategy_id",sid)!=sid:
                    raise ValueError("invalid source_match provenance")
                if not isinstance(source_match.get("fingerprint"),str) or not re.fullmatch(r"[0-9a-f]{64}",source_match["fingerprint"]):
                    raise ValueError("source_match fingerprint must be a nonempty SHA-256 hex digest")
                payload["source_match"]={**source_match,"strategy_id":sid}
                if idempotent:
                    prior=next((x for x in self.samples(sid) if (x.get("source_match") or {}).get("fingerprint")==source_match["fingerprint"]),None)
                    if prior is not None: return {"sample":prior,"already_exists":True}
            if source_annotation is not None:
                if not isinstance(source_annotation,dict) or source_annotation.get("schema")!="machine-match-source/v1" or source_annotation.get("fingerprint")!=(source_match or {}).get("fingerprint"):
                    raise ValueError("invalid server-owned source_annotation")
                payload["source_annotation"]=source_annotation
            self._validate(payload)
            read_review_prompt(EVOLUTION_PROMPT_VERSION if item.get("purpose") == "evolution" else PROMPT_VERSION)
            base = self._machine_dir(item, "samples")
            n = self._next_global_sample_number(d, item, base); sample_id = f"S-{n:04d}"
            if sid == "STR-V2-0015" and item.get("purpose") == "evolution":
                payload["title"] = sample_id
            current_path = base / f"{sample_id}.json"
            revision_path = base / "revisions" / f"{sample_id}.r000001.json"
            if current_path.exists() or revision_path.exists():
                raise RuntimeError(f"sample path already exists: {sample_id}")
            # Persist the reservation under the Store lock before writing sample data.
            # A failure after this point may leave a gap, but can never reuse the ID.
            item["next_sample_number"] = n + 1
            self._save(d)
            stamp = now()
            sample = {**payload, "id": sample_id, "strategy_id": sid, "revision": 1, "deleted": False, "created_at": stamp, "updated_at": stamp}
            if request_digest:
                sample['client_request_digest'] = request_digest
            if item.get("purpose") != "evolution":
                sample["entry_price_mode"] = payload.get("entry_price_mode", "close")
                sample["exit_price_mode"] = payload.get("exit_price_mode", "close")
            (base / "revisions").mkdir(parents=True, exist_ok=True)
            snapshot = sample.pop("dataset_snapshot", None) or sample.pop("snapshot", None)
            if snapshot is not None:
                try:
                    self._save_snapshot(item, sample, snapshot, render_chart=render_chart)
                    if sample.get("snapshot_status") != "created" or (render_chart and sample.get("chart_snapshot_status") != "created"): raise ValueError(sample.get("snapshot_error") or sample.get("chart_snapshot_error") or "snapshot generation failed")
                except Exception as exc:
                    raise ValueError(f"frozen snapshot failed: {exc}") from exc
            else:
                if item.get("purpose") == "evolution": raise ValueError("evolution frozen snapshot is required")
                sample["chart_snapshot_status"] = "unavailable"; sample["snapshot_image_status"] = "unavailable"; sample["snapshot_status"] = "unavailable"
            self._write(current_path, sample); self._write(revision_path, sample); item.setdefault("sample_ids", []).append(sample_id); item["updated_at"] = now(); self._save(d); self._write_md(item, self.samples(sid)); return {"sample":sample,"already_exists":False} if idempotent else sample
    def update_sample(self, sid, sample_id, payload, *, expected_revision=None, correction=None, render_chart=False):
        if type(render_chart) is not bool: raise ValueError("render_chart must be a boolean")
        if render_chart: raise ValueError("static_chart_generation_disabled")
        if not re.fullmatch(r"S-\d{4,}", str(sample_id)): raise ValueError("invalid sample id")
        with self._lock():
            item = self._item(sid); p = self._machine_dir(item, "samples") / f"{sample_id}.json"
            if not p.exists(): raise KeyError("sample not found")
            old = json.loads(p.read_text(encoding="utf-8"))
            from post_entry_evolution import is_observation, resolve_link, enrich_observation
            if is_observation(old) and 'post_entry_evolution' in payload and payload['post_entry_evolution'] is None:
                raise ValueError('post-entry observation type is immutable')
            if is_observation(old) and 'post_entry_evolution' in payload:
                before = old['post_entry_evolution'].get('linked_entry') or {}
                after = (payload['post_entry_evolution'] or {}).get('linked_entry') or {}
                if any(before.get(key) != after.get(key) for key in ('strategy_id', 'sample_id', 'revision')):
                    raise ValueError('linked entry provenance is immutable; save a new observation')
            for key in ('client_request_id', 'client_request_digest'):
                if key in payload and payload[key] != old.get(key):
                    raise ValueError(f'{key} is immutable for a sample')
            if expected_revision is not None and expected_revision != old.get("revision",1): raise ValueError("revision_conflict")
            old_purpose=old.get("purpose",self._item(sid).get("purpose","entry"))
            if old_purpose != self._item(sid).get("purpose", "entry"):
                raise ValueError("sample purpose does not match strategy purpose")
            if "purpose" in payload and payload["purpose"] != old_purpose:
                raise ValueError("sample purpose is immutable")
            for key in ("research_object", "focus_ma_periods", "strategy_context", "storage_generation"):
                if key in payload and payload[key] != old.get(key): raise ValueError(f"{key} is immutable for a sample")
            if "source_match" in payload and payload["source_match"] != old.get("source_match"): raise ValueError("source_match is server-owned")
            if "source_annotation" in payload and payload["source_annotation"] != old.get("source_annotation"): raise ValueError("source_annotation is server-owned")
            if "schema_version" in payload and payload["schema_version"] != old.get("schema_version", 2):
                raise ValueError("sample schema_version is immutable")
            for key in ("contract_id", "timeframe", "dataset_id"):
                if key in payload and payload[key] != old.get(key): raise ValueError(f"{key} is immutable for a sample")
            patch = dict(payload)
            if "decision_time" in patch and "entry_time" not in patch: patch["entry_time"] = patch["decision_time"]
            if "correction_history" in patch and patch["correction_history"] != old.get("correction_history",[]): raise ValueError("correction_history is server-owned")
            merged = normalize_sample({**old, **patch}); merged["purpose"]=old_purpose; merged.update({"id": sample_id, "strategy_id": sid, "deleted": False}); self._validate(merged)
            if is_observation(merged):
                merged, linked_snapshot = resolve_link(self, sid, merged)
                _, frozen = load_verified_snapshot(self.project, self._folder_path(item), old)
                merged = enrich_observation(merged, frozen['bars'])
                # An observation always retains its original frozen market view.
                if linked_snapshot is not None and canonical_json_bytes(linked_snapshot) != canonical_json_bytes(frozen):
                    raise ValueError('linked entry snapshot differs from observation snapshot')
            read_review_prompt(EVOLUTION_PROMPT_VERSION if item.get("purpose") == "evolution" else PROMPT_VERSION)
            if item.get("purpose") != "evolution":
                merged["entry_price_mode"] = merged.get("entry_price_mode", "close")
                merged["exit_price_mode"] = merged.get("exit_price_mode", "close")
            # No-op updates preserve the existing revision, including old samples
            # for which newer optional fields were absent.
            comparable_old = normalize_sample(old)
            comparable_new = {k:v for k,v in merged.items() if k not in ("dataset_snapshot", "snapshot")}
            if old_purpose in ("exit", "evolution"):
                # Enrichment may add absent empty source-status fields; they
                # are not a user change and must not manufacture a revision.
                for key in ("status", "warning", "conflicts"):
                    if key not in comparable_old and comparable_new.get(key) in (None, []):
                        comparable_new.pop(key, None)
            # Treat a legacy missing role as the UI's explicit unclassified
            # value only for equality; do not rewrite the stored sample.
            def roles_for_comparison(value):
                value = dict(value)
                if isinstance(value.get("ma_segments"), list):
                    value["ma_segments"] = [({**segment, "semantic_role": segment.get("semantic_role", "unclassified")} if isinstance(segment, dict) else segment) for segment in value["ma_segments"]]
                return value
            legacy_role_roundtrip = any(isinstance(before, dict) and isinstance(after, dict) and "semantic_role" not in before and after.get("semantic_role") == "unclassified" and "semantic_role" in after for before, after in zip(old.get("ma_segments", []), merged.get("ma_segments", [])))
            if roles_for_comparison(comparable_new) == roles_for_comparison(comparable_old):
                submitted_snapshot = payload.get("dataset_snapshot", payload.get("snapshot"))
                if submitted_snapshot is None:
                    return old
                if (old_purpose in ("exit", "evolution") or legacy_role_roundtrip) and old.get("snapshot_path"):
                    try:
                        _, old_snapshot = load_verified_snapshot(self.project, self._folder_path(item), old)
                    except (OSError, ValueError, json.JSONDecodeError):
                        old_snapshot = None
                    if old_snapshot is not None and submitted_snapshot == old_snapshot:
                        return old
            changes=observed_changes(old,merged)
            if old.get("main_judgment_time") != merged.get("main_judgment_time"):
                changes.append({"field":"main_judgment_time","old":old.get("main_judgment_time"),"new":merged.get("main_judgment_time")})
            history=list(old.get("correction_history",[]))
            if changes:
                reason,source=(correction or {}).get("reason","未提供（兼容旧客户端）"),(correction or {}).get("source","legacy_client")
                if not isinstance(reason,str) or not reason.strip() or not isinstance(source,str) or not source.strip(): raise ValueError("correction.reason and correction.source are required")
                history.append({"revision":int(old.get("revision",1))+1,"confirmed_at":now(),"reason":reason,"source":source,"changes":changes})
            if history: merged["correction_history"]=history
            merged["revision"] = int(old.get("revision", 1)) + 1; merged["updated_at"] = now()
            snapshot = merged.pop("dataset_snapshot", None) or merged.pop("snapshot", None)
            if snapshot is None and old.get("snapshot_path"):
                try:
                    _, snapshot = load_verified_snapshot(self.project, self._folder_path(item), old)
                except (OSError, ValueError, json.JSONDecodeError):
                    snapshot = None
            if snapshot is not None:
                try:
                    self._save_snapshot(item, merged, snapshot, render_chart=render_chart)
                    if merged.get("snapshot_status") != "created" or (render_chart and merged.get("chart_snapshot_status") != "created"): raise ValueError(merged.get("snapshot_error") or merged.get("chart_snapshot_error") or "snapshot generation failed")
                except Exception as exc:
                    raise ValueError(f"frozen snapshot failed: {exc}") from exc
            else:
                if item.get("purpose") == "evolution": raise ValueError("evolution frozen snapshot is required")
                for key in ("chart_snapshot_path", "snapshot_image_path", "chart_snapshot_error", "snapshot_image_error"):
                    merged.pop(key, None)
                merged["chart_snapshot_status"] = "unavailable"; merged["snapshot_image_status"] = "unavailable"; merged["snapshot_status"] = "unavailable"
            self._write(p, merged); self._write(p.parent / "revisions" / f"{sample_id}.r{merged['revision']:06d}.json", merged); d = self._load(); d["strategies"][sid]["updated_at"] = now(); self._save(d); self._write_md(d["strategies"][sid], self.samples(sid)); return merged
    def delete_sample(self, sid, sample_id, *, expected_revision=None):
        if not re.fullmatch(r"S-\d{4,}", str(sample_id)): raise ValueError("invalid sample id")
        with self._lock():
            item = self._item(sid); p = self._machine_dir(item, "samples") / f"{sample_id}.json"
            if not p.exists(): raise KeyError("sample not found")
            old = json.loads(p.read_text(encoding="utf-8"))
            revision = int(old.get("revision", 1))
            if expected_revision is not None and revision != expected_revision:
                raise ValueError("revision_conflict")
            old.update(deleted=True, revision=revision + 1, deleted_at=now(), updated_at=now()); self._write(p, old); self._write(p.parent / "revisions" / f"{sample_id}.r{old['revision']:06d}.json", old); d = self._load(); d["strategies"][sid]["updated_at"] = now(); self._save(d); self._write_md(d["strategies"][sid], self.samples(sid))
            try:
                import favorites
                favorites.remove_favorite_sample(self, sid, sample_id)
            except Exception:
                pass
            return old
    def batch(self, sid, purpose: str | None = None, *, require_reviewed=False):
        """Refuse creation of new immutable batches; current research is continuous."""
        item = self._item(sid)  # preserve the normal not-found error for unknown strategies
        if item.get("storage_layout") != CONTINUOUS_LAYOUT:
            raise ValueError("migration_required: migrate the strategy before using the current research workflow")
        raise ValueError("new research batches are disabled; update the current research files instead")

    def read_batch(self, sid, batch_id):
        """Read an existing immutable historical batch without creating one."""
        item = self._item(sid)
        if not re.fullmatch(r"B-[A-Za-z0-9._-]+", str(batch_id)):
            raise ValueError("invalid batch id")
        path = self._machine_dir(item, "batches") / f"{batch_id}.json"
        if not path.is_file():
            raise KeyError("batch not found")
        return json.loads(path.read_text(encoding="utf-8"))

    def _legacy_experience_summary(self):
        path = self.root / "reference" / "旧研究经验摘要.md"
        if not path.is_file(): path = self.project / "strategy-research-v2" / "reference" / "旧研究经验摘要.md"
        if not path.is_file(): path = Path(__file__).parent.parent / "strategy-research-v2" / "reference" / "旧研究经验摘要.md"
        if not path.is_file():
            return {"version": "empty-template/v1", "path": "code-defined empty template", "content": "版本：empty-template/v1\n尚未导入旧研究资料；这不代表不存在历史研究结论。\n"}
        content = path.read_text(encoding="utf-8")
        match = re.search(r"(?im)^版本[：:]\s*([^\s]+)", content)
        if not match: raise ValueError("新版研究经验摘要缺少明确版本")
        return {"version": match.group(1), "path": str(path.relative_to(self.project)).replace("\\", "/") if path.is_relative_to(self.project) else str(path), "content": content}


    _BOX_NAMES = {
        "context": "背景观察框",
        "entry_ma": "入场均线框",
        "entry_candles": "入场K线框",
        "exit_ma": "离场均线框",
        "exit_candles": "离场K线框",
        "entry_region": "旧综合入场框",
    }
    _LINE_NAMES = {
        "entry_stop_loss": "开仓止损线",
    }

    @staticmethod
    def _note_text(value):
        """Keep observation text literal and complete, including newlines."""
        if value is None:
            return ""
        return value if isinstance(value, str) else str(value)

    @classmethod
    def _note_md_lines(cls, label, value):
        note = cls._note_text(value)
        # Choose a fence longer than every run of backticks in the note.  The
        # note is then always literal Markdown, even when it contains headings,
        # HTML or instruction-like text.
        runs = re.findall(r"`+", note)
        fence = "`" * max(3, max((len(run) for run in runs), default=0) + 1)
        return [f"- {label}：", f"{fence}text", note, fence]

    @staticmethod
    def _timezone_from_value(value):
        """Return (tzinfo, display name) only for an explicit timezone value."""
        if isinstance(value, dict):
            for key in ("timezone", "time_zone", "tz", "utc_timezone", "utc_offset", "time_basis"):
                if key in value:
                    found = Store._timezone_from_value(value[key])
                    if found:
                        return found
            return None
        if not isinstance(value, str):
            return None
        text = value.strip()
        upper = text.upper()
        if upper in {"UTC", "GMT", "Z"}:
            return timezone.utc, "UTC"
        match = re.fullmatch(r"(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d{2}))?", upper)
        if match:
            hours = int(match.group(2)); minutes = int(match.group(3) or 0)
            if hours > 23 or minutes > 59:
                return None
            offset = (1 if match.group(1) == "+" else -1) * (hours * 60 + minutes)
            label = f"UTC{match.group(1)}{hours:02d}:{minutes:02d}"
            return timezone(timedelta(minutes=offset)), label
        if ZoneInfo is not None:
            try:
                return ZoneInfo(text), text
            except ZoneInfoNotFoundError:
                pass
        return None

    @classmethod
    def _sample_timezone(cls, sample):
        # The source may describe a server wall clock whose offset is unknown;
        # such prose deliberately does not qualify as a timezone.
        for key in ("timezone", "time_zone", "tz", "utc_timezone", "utc_offset", "time_basis"):
            found = cls._timezone_from_value(sample.get(key))
            if found:
                return found
        for key in ("source", "source_manifest", "metadata", "dataset_metadata", "dataset_snapshot"):
            value = sample.get(key)
            if isinstance(value, dict):
                found = cls._timezone_from_value(value)
                if found:
                    return found
        return None

    @classmethod
    def _readable_time(cls, value, sample):
        if value is None:
            return None
        explicit = cls._sample_timezone(sample)
        dt = None
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            if explicit is None:
                return None
            seconds = float(value)
            if abs(seconds) > 100_000_000_000:
                seconds /= 1000
            try:
                dt = datetime.fromtimestamp(seconds, tz=explicit[0])
            except (OverflowError, OSError, ValueError):
                return None
        elif isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            try:
                dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                return None
            if dt.tzinfo is None:
                if explicit is None:
                    return None
                dt = dt.replace(tzinfo=explicit[0])
            else:
                dt = dt.astimezone(dt.tzinfo)
        else:
            return None
        rendered = dt.strftime("%Y-%m-%d %H:%M:%S")
        if dt.tzinfo is not None:
            if dt.utcoffset() == timezone.utc.utcoffset(None):
                rendered += " UTC"
            else:
                offset = dt.utcoffset()
                total_minutes = int(offset.total_seconds() // 60)
                sign = "+" if total_minutes >= 0 else "-"
                total_minutes = abs(total_minutes)
                rendered += f" UTC{sign}{total_minutes // 60:02d}:{total_minutes % 60:02d}"
        return rendered

    @staticmethod
    def _snapshot_source_time_lookup(sample, strategy_folder, project):
        """Map exact frozen plotting keys to the source wall clock without conversion."""
        try:
            _, snapshot = load_verified_snapshot(project, strategy_folder, sample)
        except (OSError, ValueError, json.JSONDecodeError):
            return {}
        rows = snapshot.get("bars")
        if not isinstance(rows, list):
            return {}
        basis = snapshot.get("time_basis")
        lookup = {}
        ambiguous = set()
        for row in rows:
            if not isinstance(row, dict) or row.get("time") is None:
                continue
            source_time = row.get("source_time")
            source_kind = "source_time"
            if source_time in (None, ""):
                source_time = row.get("bar_end")
                source_kind = "bar_end"
            if source_time in (None, ""):
                continue
            record = {"value": source_time, "kind": source_kind, "time_basis": basis}
            for plotting_key in (row.get("time"), row.get("source_time"), row.get("bar_end")):
                if plotting_key in (None, ""): continue
                key = str(plotting_key)
                if key in lookup and lookup[key] != record:
                    ambiguous.add(key)
                else:
                    lookup[key] = record
        for key in ambiguous:
            lookup.pop(key, None)
        return lookup

    @staticmethod
    def _source_wall_clock_label(value, sample):
        lookup = sample.get("_source_time_lookup", {})
        record = lookup.get(str(value)) if value is not None and isinstance(lookup, dict) else None
        if not isinstance(record, dict):
            return None
        basis = record.get("time_basis") or "source time basis unavailable"
        return f"{record.get('value')} (from {record.get('kind')}; source wall clock, time_basis={basis}; raw value is the plotting row key; no additional timezone conversion)"

    @classmethod
    def _box_md_lines(cls, sample, key, box):
        name = cls._BOX_NAMES[key]
        lines = ["", f"#### 框：{name}（type={key}）", f"- name：{name}", f"- type：{key}",
                 f"- contract_id：{sample.get('contract_id')}", f"- timeframe：{sample.get('timeframe')}",
                 f"- raw start_time：{box.get('start_time')}", f"- raw end_time：{box.get('end_time')}",
                 f"- low：{box.get('low')}", f"- high：{box.get('high')}"]
        readable_start = cls._source_wall_clock_label(box.get("start_time"), sample)
        readable_end = cls._source_wall_clock_label(box.get("end_time"), sample)
        lines.append(f"- source wall-clock start_time：{readable_start or 'source mapping unavailable; raw is only a plotting row key, not assumed UTC'}")
        lines.append(f"- source wall-clock end_time：{readable_end or 'source mapping unavailable; raw is only a plotting row key, not assumed UTC'}")
        if key == "context":
            note = sample["context_note"] if "context_note" in sample else box.get("note")
        else:
            note = box.get("note")
        lines += cls._note_md_lines("note（用户观察材料，原文）", note)
        return lines

    @classmethod
    def _line_md_lines(cls, sample, key, line):
        name = cls._LINE_NAMES[key]
        lines = ["", f"#### 线：{name}（type={key}）", f"- name：{name}", f"- type：{key}",
                 f"- contract_id：{sample.get('contract_id')}", f"- timeframe：{sample.get('timeframe')}",
                 f"- raw start_time：{line.get('start_time')}", f"- raw end_time：{line.get('end_time')}",
                 f"- price：{line.get('price')}", f"- price_source：{line.get('price_source', 'manual')}", f"- reference_time：{line.get('reference_time', '—')}"]
        readable_start = cls._source_wall_clock_label(line.get("start_time"), sample)
        readable_end = cls._source_wall_clock_label(line.get("end_time"), sample)
        lines.append(f"- source wall-clock start_time：{readable_start or 'source mapping unavailable; raw is only a plotting row key, not assumed UTC'}")
        lines.append(f"- source wall-clock end_time：{readable_end or 'source mapping unavailable; raw is only a plotting row key, not assumed UTC'}")
        if line.get("reference_time") is not None:
            readable_reference = cls._source_wall_clock_label(line.get("reference_time"), sample)
            lines.append(f"- source wall-clock reference_time：{readable_reference or 'source mapping unavailable; raw is only a plotting row key, not assumed UTC'}")
        source = line.get("price_source", "manual")
        if source == "low":
            lines.append("- 价格来源说明：吸附参考K线最低价；最低价只能在该K线完成后确认，不得把它作为该K线盘中更早时刻已知信息。")
        elif source == "high":
            lines.append("- 价格来源说明：吸附参考K线最高价；最高价只能在该K线完成后确认，不得把它作为该K线盘中更早时刻已知信息。")
        elif source == "open":
            lines.append("- 价格来源说明：吸附参考K线开盘价；开盘价在该K线开盘时已知。")
        elif source == "close":
            lines.append("- 价格来源说明：吸附参考K线收盘价；收盘价只能在该K线完成时确认。")
        else:
            if line.get("reference_time") is not None:
                lines.append("- 价格来源说明：参考K线自定价格；价格由用户在参考K线处指定，不使用该K线的 OHLC 值。")
            else:
                lines.append("- 价格来源说明：历史兼容的未锚定手动画线，未推断K线来源。")
        lines += cls._note_md_lines("note（用户观察材料，原文）", line.get("note"))
        return lines





    @staticmethod
    def _markdown_filename(item):
        return "研究进度.md"

    def markdown_path(self, item):
        """The single generated entry point for every strategy layout."""
        return self._folder_path(item) / "研究进度.md"

    def legacy_markdown_path(self, item):
        """Legacy callers resolve to the same canonical progress file."""
        return self.markdown_path(item)

    def refresh_markdown(self, sid):
        with self._lock():
            item = self._item(sid)
            self._write_md(item, self.samples(sid), item.get("latest_batch_id"))
            return str(self.markdown_path(item).resolve())

    def _write_md(self, item, samples, latest=None, legacy_summary=None, *, refresh_inputs=True):
        """Write a compact progress page; JSON files remain the sample source of truth."""
        folder = self._folder_path(item)
        progress = item.get("research_progress", {"status": "discussion", "note": "", "artifacts": [], "history": []})
        progress_path = self.markdown_path(item)
        overview_path = folder / "样本总览.md"
        records = folder / "系统记录"
        if item.get("storage_layout") != CONTINUOUS_LAYOUT:
            legacy_path = folder / (f"{item['id']}_行情演变研究说明.md" if item.get("purpose") == "evolution" else f"{item['id']}_策略说明.md")
            legacy_link = f"；历史入口：[查看旧说明]({legacy_path.name})" if legacy_path.is_file() else ""
            lines = [
                f"# {item['id']}｜{item['name']} 研究进度", "",
                "当前策略资料尚未迁移到连续研究布局。", "",
                "请先完成迁移；在迁移完成前，研究台不会生成连续研究目录、当前研究提示词或研究投影。",
                f"{legacy_link}",
            ]
            self.markdown_path(item).write_text("\n".join(lines) + "\n", encoding="utf-8")
            return
        summary_path = self.root / "reference" / "旧研究经验摘要.md"
        if not summary_path.is_file():
            summary_path = self.project / "strategy-research-v2" / "reference" / "旧研究经验摘要.md"
        if summary_path.is_file():
            try:
                summary_ref = Path(os.path.relpath(summary_path, folder)).as_posix()
                summary_link = f"[旧研究经验摘要]({summary_ref})"
            except ValueError:
                summary_link = "旧研究经验摘要（可选；当前目录无法提供可移植引用）"
        else:
            summary_link = "旧研究经验摘要（可选；当前环境未提供该文件）"
        state_ref = Path(os.path.relpath(self.index, folder)).as_posix()
        history_root = records / "history"
        research_versions = history_root / "research-versions"
        research_version_files = sorted(path for path in research_versions.iterdir()) if research_versions.is_dir() else []
        historical_research = history_root / "r"
        historical_research_files = sorted(path for path in historical_research.iterdir()) if historical_research.is_dir() else []
        progress_note = str(progress.get("note") or "尚未填写")
        note_limit = 240
        if len(progress_note) > note_limit:
            progress_note = progress_note[:note_limit].rstrip() + "…（内容已截短；完整状态见研究台索引）"
        lines = [
            f"# {item['id']}｜{item['name']} 研究进度", "",
            f"- 研究状态：{progress.get('status', 'discussion')}",
            f"- 当前说明：{progress_note}",
            "- 研究状态可能包含历史记录；当前候选和验证以当前研究入口为准，历史成果不会自动启用。",
            f"- 完整研究状态与变更历史：[研究台索引]({state_ref})（策略键 `{item['id']}`）",
            f"- 研究资料：从 [开始研究](当前研究/开始研究.md) 进入。",
            f"- 样本总览：[打开样本总览]({overview_path.name})（仅列样本标识与 JSON 路径）",
            f"- 当前有效样本数：{len(samples)}",
            f"- 完整样本与修订：[样本 JSON 目录](系统记录/samples/)；每个样本 JSON 是唯一权威记录。",
            f"- 冻结行情：按样本 JSON 中的 `snapshot_path` 回查对应冻结文件。",
            (f"- 历史研究版本：[查看历史研究版本](系统记录/history/research-versions/)。" if research_version_files else "- 历史研究版本：暂无新研究版本。"),
            (f"- 历史研究资料（仅追溯）：[查看迁入的旧研究成果](系统记录/history/r/)。" if historical_research_files else "- 历史研究资料：暂无迁入的旧研究成果。"),
            f"- 旧研究经验摘要：{summary_link}（独立参考，不复制进本文件）。",
            "", "连续研究直接更新 `当前研究/` 中的说明、验证记录和候选规则；本流程不创建新的研究批次。",
        ]
        progress_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        overview = ["# 样本总览", "", "样本详情以对应 JSON 文件为准；本页不保存备注、标注或行情正文。", ""]
        if not samples:
            overview.append("暂无样本。")
        for sample in samples:
            sample_path = self._machine_dir(item, "samples") / f"{sample['id']}.json"
            try:
                sample_ref = str(sample_path.relative_to(folder)).replace("\\", "/")
            except ValueError:
                sample_ref = str(sample_path)
            overview.extend([
                f"## {sample.get('id')} · revision {sample.get('revision', 1)}", "",
                f"- 用途：{sample.get('purpose') or item.get('purpose') or '未记录'}",
                f"- 主要判断点：{sample.get('main_judgment_time') or '未记录（待完善）'}",
                f"- 品种：{sample.get('contract_id') or '未记录'}",
                f"- 周期：{sample.get('timeframe') or '未记录'}",
                f"- 样本 JSON：[打开 {sample.get('id')} JSON]({sample_ref})", "",
            ])
        overview_path.write_text("\n".join(overview), encoding="utf-8")
        if refresh_inputs and item.get("storage_layout") == CONTINUOUS_LAYOUT:
            self.refresh_research(item["id"], _samples=samples)

    def _current_matching_evidence(self, item):
        try:
            from matching_store import MatchingStore
            matching_store=MatchingStore(self, lambda *_: None, recover=False)
            evidence=matching_store.reviewed_evidence(item["id"],matching_store.immutable_evidence(item["id"]))
            latest=item.get("latest_batch_id")
            if latest:
                batch_folder=self._machine_dir(item, "batches")
                json_path=batch_folder/f"{latest}.reviewed-matches.json"
                md_path=batch_folder/f"{latest}.reviewed-matches.md"
                if json_path.is_file() and md_path.is_file():
                    frozen=json.loads(json_path.read_text(encoding="utf-8")).get("matching_evidence",{})
                    evidence["reviewed_export"]={"json_path":str(json_path.relative_to(self._folder_path(item))).replace("\\","/"),"markdown_path":str(md_path.relative_to(self._folder_path(item))).replace("\\","/"),"reviewed_count":frozen.get("reviewed_count",0),"unreviewed_count":frozen.get("unreviewed_count",0)}
            return evidence
        except Exception:
            return {"schema_version":"matching-evidence-reviewed/v1", "reviewed_count":None,"unreviewed_count":None,"rules":[], "runs":[], "warning":"匹配证据无法完整读取或缺少冻结行情引用，已评价集合与计数未知；本节不代表没有证据。"}

    def latest_reviewed_export(self,sid):
        item=self._item(sid); batch_id=item.get("latest_batch_id")
        if not batch_id: return None
        folder=self._machine_dir(item, "batches"); json_path=folder/f"{batch_id}.reviewed-matches.json"; md_path=folder/f"{batch_id}.reviewed-matches.md"
        if not json_path.is_file() or not md_path.is_file(): return None
        data=json.loads(json_path.read_text(encoding="utf-8")); evidence=data.get("matching_evidence",{})
        json_rel=str(json_path.relative_to(self.project)).replace("\\","/") if json_path.is_relative_to(self.project) else str(json_path)
        md_rel=str(md_path.relative_to(self.project)).replace("\\","/") if md_path.is_relative_to(self.project) else str(md_path)
        return {"batch_id":batch_id,"json_path":json_rel,"markdown_path":md_rel,"reviewed_count":evidence.get("reviewed_count",0),"unreviewed_count":evidence.get("unreviewed_count",0),"prompt_version":data.get("prompt_version"),"frozen_at":data.get("frozen_at")}



class _FileLock:
    def __init__(self, path): self.path = path; self.fd = None
    def __enter__(self):
        deadline = time.monotonic() + 10
        while True:
            try: self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(self.fd, str(os.getpid()).encode()); return self
            except FileExistsError:
                if time.monotonic() > deadline: raise TimeoutError("store lock timeout")
                time.sleep(.02)
    def __exit__(self, *_):
        if self.fd is not None: os.close(self.fd)
        try: self.path.unlink()
        except FileNotFoundError: pass
