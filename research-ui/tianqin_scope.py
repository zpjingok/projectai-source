"""Small, local editor for the Tianqin collection scope."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


PROJECT = Path(__file__).resolve().parent.parent
SCOPE = PROJECT / "data-collection-route/tianqin/index_scope.json"
BACKUPS = PROJECT / "runtime/state/tianqin-scope-backups"
_LOCK = threading.Lock()


def _read(path: Path):
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("products"), list):
        raise ValueError("天勤清单格式错误")
    return raw, data


def _version(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _contract_symbol(exchange, product, month):
    year, calendar_month = (int(part) for part in month.split("-"))
    code = (f"{year % 10}{calendar_month:02d}" if exchange == "CZCE"
            else f"{year % 100:02d}{calendar_month:02d}")
    return f"{exchange}.{product}{code}"


def _supported_products(items):
    return [{"exchange": item["exchange"], "product": item["product"],
             "name": item["name"].removesuffix("加权指数")}
            for item in items if item.get("series_kind") == "weighted_index"]


def view(path: Path = SCOPE):
    raw, data = _read(path)
    items = data["products"]
    current_year = datetime.now(ZoneInfo("Asia/Shanghai")).year
    return {"version": _version(raw),
            "contracts": [{"symbol": item["symbol"], "name": item["name"],
                           "contract_month": item.get("contract_month"),
                           "enabled": item.get("enabled", True)}
                          for item in items if item.get("series_kind") == "futures_contract"],
            "indexes": [{"symbol": item["symbol"], "name": item["name"]}
                        for item in items if item.get("series_kind") in {"weighted_index", "market_index"}],
            "products": _supported_products(items),
            "year_options": list(range(current_year, current_year + 11))}


def _new_contract(add, items):
    if not isinstance(add, dict) or set(add) != {"exchange", "product", "contract_month"}:
        raise ValueError("新增合约信息不完整")
    exchange, product, month = (add[key] for key in ("exchange", "product", "contract_month"))
    if not all(isinstance(value, str) for value in (exchange, product, month)):
        raise ValueError("合约信息格式错误")
    if not re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])", month):
        raise ValueError("请选择有效的合约年月")
    current_year = datetime.now(ZoneInfo("Asia/Shanghai")).year
    if not current_year <= int(month[:4]) <= current_year + 10:
        raise ValueError("合约年份超出页面可选范围")
    source = next((item for item in _supported_products(items)
                   if (item["exchange"], item["product"]) == (exchange, product)), None)
    if source is None:
        raise ValueError("请从页面提供的品种中选择")
    symbol = _contract_symbol(exchange, product, month)
    if any(item.get("symbol") == symbol for item in items):
        raise ValueError("此合约已在清单中；请勾选已有合约")
    year, calendar_month = (int(part) for part in month.split("-"))
    name = source["name"] + f" {product.upper()}{year % 100:02d}{calendar_month:02d}"
    return {"symbol": symbol, "name": name, "exchange": exchange, "product": product,
            "contract_month": month, "series_kind": "futures_contract", "enabled": True}


def save(request, path: Path = SCOPE, backups: Path = BACKUPS):
    if not isinstance(request, dict) or set(request) - {"version", "enabled_contracts", "add", "remove_contracts"} or not {"version", "enabled_contracts", "add"} <= set(request):
        raise ValueError("保存请求格式错误")
    selected = request["enabled_contracts"]
    if not isinstance(selected, list) or any(not isinstance(s, str) for s in selected) or len(selected) != len(set(selected)):
        raise ValueError("勾选清单格式错误")
    removed = request.get("remove_contracts", [])
    if not isinstance(removed, list) or any(not isinstance(s, str) for s in removed) or len(removed) != len(set(removed)):
        raise ValueError("删除清单格式错误")
    with _LOCK:
        raw, data = _read(path)
        if request["version"] != _version(raw):
            raise ValueError("revision_conflict: 清单已被其他操作修改，请刷新页面后重试")
        items = data["products"]
        known = {item["symbol"] for item in items if item.get("series_kind") == "futures_contract"}
        if set(selected) - known:
            raise ValueError("勾选清单包含未知合约")
        if set(removed) - known:
            raise ValueError("删除清单包含未知合约")
        if set(selected) & set(removed):
            raise ValueError("同一合约不能同时勾选和删除")
        for item in items:
            if item.get("series_kind") == "futures_contract":
                item["enabled"] = item["symbol"] in selected
        added = None
        if request["add"] is not None:
            added = _new_contract(request["add"], items)
            if added["symbol"] in removed:
                raise ValueError("同一合约不能同时新增和删除")
            items.append(added)
        if removed:
            removed_set = set(removed)
            items[:] = [item for item in items if item.get("series_kind") != "futures_contract" or item.get("symbol") not in removed_set]
        if not added and not removed and data == json.loads(raw.decode("utf-8-sig")):
            return {"scope": view(path), "added": None, "changed": False}
        # Validate the exact proposed scope with the collector's own rules.
        import importlib.util
        spec = importlib.util.spec_from_file_location("tianqin_collection_scope", path.parent / "scope.py")
        if spec is None or spec.loader is None:
            raise ValueError("无法读取采集器的清单校验规则")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        candidate = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".json", delete=False) as temp:
            temp.write(candidate)
            temp_path = Path(temp.name)
        try:
            module.load_scope(temp_path)
            if candidate != raw:
                backups.mkdir(parents=True, exist_ok=True)
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                (backups / f"index_scope-{stamp}.json").write_bytes(raw)
                os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)
        return {"scope": view(path), "added": added, "removed": removed, "changed": candidate != raw}
