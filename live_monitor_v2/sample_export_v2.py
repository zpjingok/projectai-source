"""Validate editable research annotations against immutable V2 evidence."""
from __future__ import annotations
import copy
import math

EDITABLE = {"context","context_note","entry_region","entry_ma","entry_candles","exit_ma","exit_candles",
            "entry_stop_loss","add_position_points","add_position_stop_losses","ma_segments","main_judgment_time",
            "entry_time","exit_time","entry_price_mode","exit_price_mode","direction","note","research_meta",
            "process_stages","observation_time","confirmation_time"}
ENVELOPE = {"schema_version","contract_id","timeframe","dataset_id","category","outcome","ma_config"}


def enrich_manual_sample(payload, submitted, dataset):
    from schema import normalize_sample, validate_structure, BOXES, bar_key
    from research_metadata import validate_time_anchors
    from ma_annotations import enrich_ma_segments
    if not isinstance(submitted, dict) or set(submitted) - EDITABLE - ENVELOPE:
        raise ValueError("sample contains unsupported or server-owned fields")
    for key in ("contract_id","timeframe","dataset_id"):
        if submitted.get(key) != dataset[key]:
            raise ValueError(f"sample {key} does not match frozen evidence")
    if submitted.get("schema_version",2) != 2:
        raise ValueError("unsupported sample schema_version")
    payload = {**copy.deepcopy(payload), **{k:copy.deepcopy(v) for k,v in submitted.items() if k in EDITABLE}}
    if not isinstance(payload.get("note",""),str) or len(payload.get("note",""))>10000:raise ValueError("invalid sample note")
    payload = normalize_sample(payload)
    payload.update(category="pending",outcome="pending")
    validate_structure(payload)
    rows=dataset["bars"]
    by_time={str(value):(i,row) for i,row in enumerate(rows) for value in (row.get("time"),row.get("source_time")) if value is not None}
    def anchor(value,label):
        found=by_time.get(str(value))
        if not found or found[1].get("is_complete") is not True:
            raise ValueError(f"{label} must identify a frozen completed bar")
        return found
    validate_time_anchors(payload,by_time)
    if payload.get("main_judgment_time") is not None:
        payload["main_judgment_time"]=anchor(payload["main_judgment_time"],"main_judgment_time")[1]["time"]
    payload["ma_segments"]=enrich_frozen_ma_segments(payload.get("ma_segments",[]),dataset,main_judgment_time=payload.get("main_judgment_time"))
    # Strip any submitted MA derived fields through enrich_ma_segments above.
    for key in ("context","entry_region",*BOXES):
        box=payload.get(key)
        if box is None:continue
        a,z=anchor(box["start_time"],key),anchor(box["end_time"],key)
        if a[0]>z[0]:raise ValueError(f"{key} is reversed")
    def validate_line(line,label):
        if line is None:return
        a,z=anchor(line["start_time"],label),anchor(line["end_time"],label)
        if a[0]>z[0]:raise ValueError(f"{label} is reversed")
        ref=anchor(line.get("reference_time"),label+".reference_time")
        source=line.get("price_source","manual")
        if source!="manual" and not math.isclose(float(line["price"]),float(ref[1][source]),rel_tol=0,abs_tol=1e-9):
            raise ValueError(f"{label} price does not match frozen {source}")
    validate_line(payload.get("entry_stop_loss"),"entry_stop_loss")
    points={p["id"]:p for p in payload.get("add_position_points",[])}
    for point in points.values():
        row=anchor(point["time"],"supplemental entry")[1]
        if str(point["reference_time"])!=str(point["time"]):raise ValueError("supplemental reference must equal point time")
        if point["price_source"]!="manual" and not math.isclose(float(point["price"]),float(row[point["price_source"]]),rel_tol=0,abs_tol=1e-9):
            raise ValueError("supplemental entry price differs from frozen source")
    for line in payload.get("add_position_stop_losses",[]):
        validate_line(line,"supplemental stop")
        linked=points.get(line.get("point_id"))
        if line.get("point_id") is not None and (linked is None or str(line["reference_time"])!=str(linked["time"])):
            raise ValueError("supplemental stop has invalid linked point")
        if line.get("source")=="auto":
            source="low" if payload["direction"]=="long" else "high"
            if linked is None or line.get("price_source")!=source:raise ValueError("automatic stop has invalid reference source")
    resolved={}
    for key in ("entry_time","exit_time"):
        value=payload.get(key)
        mode=payload[key.replace("time","price_mode")]
        found=anchor(value,key) if value is not None else None
        if found:payload[key]=found[1]["time"]
        payload[key.replace("time","price")]=float(found[1][mode]) if found else None
        payload[key.replace("time","feature_cutoff")]=("previous_completed_bar_plus_open" if mode=="open" else "decision_bar_close") if found else None
        resolved[key]=(found,mode)
    (entry,em),(exit,xm)=resolved["entry_time"],resolved["exit_time"]
    if entry and exit and bar_key(entry[0],em)>=bar_key(exit[0],xm):raise ValueError("exit must be later than entry")
    payload["decision_time"]=payload.get("entry_time")
    payload["feature_cutoff"]=payload.get("entry_feature_cutoff")
    payload["dataset_snapshot"]=copy.deepcopy(dataset)
    return payload


def annotation_content(payload):
    """Comparable human content, ignoring IDs/revisions and derived MA points."""
    from schema import normalize_sample
    p=normalize_sample(payload)
    selected={key:copy.deepcopy(p.get(key)) for key in EDITABLE|{"category","outcome"}}
    selected["ma_segments"]=[{**{key:segment.get(key) for key in ("id","period","start_time","end_time","note")},"semantic_role":segment.get("semantic_role","unclassified")}
                             for segment in (p.get("ma_segments") or [])]
    def clean(value):
        if isinstance(value,dict):
            return {key:clean(item) for key,item in value.items() if item is not None and item!="" and item!=[] and item!={}}
        if isinstance(value,list):return [clean(item) for item in value]
        return value
    # Empty form metadata and missing optional annotations mean the same thing.
    def compact(value):
        result=clean(value)
        if isinstance(result,dict):return {k:v for k,item in result.items() if (v:=compact(item)) not in (None,"",[],{})}
        if isinstance(result,list):return [compact(item) for item in result]
        return result
    return compact(selected)


def enrich_frozen_ma_segments(segments, dataset, *, main_judgment_time=None):
    """Rebuild annotation geometry from server-owned full-prefix frozen MAs.

The snapshot includes only 300 visible bars; its MA values were computed before
cropping. Recomputing from the cropped closes would erase valid warmup points.
    """
    from ma_annotations import validate_ma_segments
    validate_ma_segments(segments,purpose="entry",research_object="ma")
    rows=dataset["bars"]
    by_time={str(value):(i,row) for i,row in enumerate(rows) for value in (row.get("time"),row.get("source_time")) if value is not None}
    judgment=by_time.get(str(main_judgment_time)) if main_judgment_time is not None else None
    if main_judgment_time is not None and judgment is None:raise ValueError("main_judgment_time is outside frozen bars")
    output=[]
    for raw in segments:
        start=by_time.get(str(raw["start_time"]));end=by_time.get(str(raw["end_time"]))
        if start is None or end is None or start[0]>end[0]:raise ValueError("MA segment endpoints must identify ordered frozen bars")
        period=raw["period"]
        key=next((m.get("key",f"MA{period}") for m in dataset.get("ma_meta",[]) if m.get("period")==period),f"MA{period}")
        source=dataset.get("ma",{}).get(key)
        if not isinstance(source,list):raise ValueError(f"frozen MA{period} is unavailable")
        values={}
        last=None
        for point in source:
            if not isinstance(point,dict) or not isinstance(point.get("value"),(int,float)) or isinstance(point.get("value"),bool) or not math.isfinite(point["value"]):raise ValueError("invalid frozen MA point")
            if str(point.get("time")) not in by_time or (last is not None and point["time"]<=last):raise ValueError("invalid frozen MA ordering or anchor")
            last=point["time"];values[str(point["time"])]=float(point["value"])
        display=[];research=[];gaps=0
        for row in rows[start[0]:end[0]+1]:
            value=values.get(str(row["time"]))
            if row.get("is_complete") is not True or value is None:raise ValueError(f"selected MA{period} is unavailable on a frozen completed bar")
            gap=row.get("gap_before") is True or str(row.get("gap_before","")).strip().lower() in ("1","true","yes")
            gaps+=gap
            display.append({"time":row["time"],"value":value,"gap_before":gap})
            research.append({"time":row["time"],"value":value})
        item={"id":raw["id"],"period":period,"start_time":start[1]["time"],"end_time":end[1]["time"],
              "note":raw.get("note",""),"annotation_role":"ma_attention","display_points":display,"research_points":research,
              "calculation":{"display":"live_v2_frozen_full_prefix_sma_v1","research":"live_v2_frozen_completed_gap_reset_sma_v1"},
              "quality":{"research_available_points":len(research),"research_unavailable_points":0,"display_research_differing_points":0,
                         "gap_before_count":gaps,"incomplete_bar_count":0,"invalid_close_count":0,
                         "research_explanation":"server-owned full-prefix completed-bar MA values frozen before cropping; submitted point values discarded"}}
        if "semantic_role" in raw:item["semantic_role"]=raw["semantic_role"]
        if judgment and raw.get("semantic_role","unclassified")!="unclassified" and end[0]>judgment[0]:
            item.update(pre_judgment_end_time=judgment[1]["time"] if start[0]<=judgment[0] else None,post_judgment_bar_count=end[0]-max(judgment[0],start[0]-1))
        output.append(item)
    return output
