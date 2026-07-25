"""账号级配置与自动防护记录（JSON 落盘）。"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.core.config import get_settings
from backend.utils.time import utc_now_naive

_LOCK = threading.RLock()
# safe for concurrent calls that hold _LOCK


def _root() -> Path:
    return get_settings().resolve_workdir() / "dm_auto_block"


def _config_path() -> Path:
    return _root() / "config.json"


def _records_path(account_name: str) -> Path:
    safe = account_name.replace("/", "_").replace("\\", "_")
    return _root() / "records" / f"{safe}.json"


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    tmp.replace(path)


def default_account_config() -> Dict[str, Any]:
    return {"enabled": False, "whitelist": []}


def get_account_config(account_name: str) -> Dict[str, Any]:
    with _LOCK:
        root = _read_json(_config_path(), {"accounts": {}})
        accounts = root.get("accounts") if isinstance(root, dict) else {}
        if not isinstance(accounts, dict):
            accounts = {}
        raw = accounts.get(account_name)
        if not isinstance(raw, dict):
            return default_account_config()
        cfg = default_account_config()
        cfg["enabled"] = bool(raw.get("enabled", False))
        wl = raw.get("whitelist")
        cfg["whitelist"] = wl if isinstance(wl, list) else []
        return cfg


def set_account_config(account_name: str, enabled: bool, whitelist: List[Dict[str, Any]]) -> Dict[str, Any]:
    with _LOCK:
        root = _read_json(_config_path(), {"accounts": {}})
        if not isinstance(root, dict):
            root = {"accounts": {}}
        accounts = root.setdefault("accounts", {})
        if not isinstance(accounts, dict):
            accounts = {}
            root["accounts"] = accounts
        cfg = {"enabled": bool(enabled), "whitelist": whitelist}
        accounts[account_name] = cfg
        _write_json(_config_path(), root)
        return cfg


def list_enabled_accounts() -> List[str]:
    with _LOCK:
        root = _read_json(_config_path(), {"accounts": {}})
        accounts = root.get("accounts") if isinstance(root, dict) else {}
        if not isinstance(accounts, dict):
            return []
        names: List[str] = []
        for name, cfg in accounts.items():
            if isinstance(cfg, dict) and cfg.get("enabled"):
                names.append(str(name))
        return sorted(names)


def list_records(
    account_name: str,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Dict[str, Any]], int]:
    """返回 (当前页记录, 总条数)，记录按时间倒序。"""
    with _LOCK:
        data = _read_json(_records_path(account_name), {"records": []})
        records = data.get("records") if isinstance(data, dict) else []
        if not isinstance(records, list):
            return [], 0
        items = [r for r in records if isinstance(r, dict)]
        ordered = list(reversed(items))
        total = len(ordered)
        limit_n = max(1, min(int(limit), 200))
        offset_n = max(0, int(offset))
        page = ordered[offset_n : offset_n + limit_n]
        return page, total


def append_record(account_name: str, record: Dict[str, Any]) -> Dict[str, Any]:
    with _LOCK:
        path = _records_path(account_name)
        data = _read_json(path, {"records": []})
        if not isinstance(data, dict):
            data = {"records": []}
        records = data.setdefault("records", [])
        if not isinstance(records, list):
            records = []
            data["records"] = records
        row = dict(record)
        if "id" not in row:
            row["id"] = f"{utc_now_naive().strftime('%Y%m%d%H%M%S%f')}-{row.get('user_id', 'x')}"
        if "created_at" not in row:
            row["created_at"] = utc_now_naive().isoformat() + "Z"
        records.append(row)
        # bound growth
        if len(records) > 2000:
            data["records"] = records[-2000:]
        _write_json(path, data)
        return row


def update_record(
    account_name: str,
    record_id: str,
    **fields: Any,
) -> Optional[Dict[str, Any]]:
    with _LOCK:
        path = _records_path(account_name)
        data = _read_json(path, {"records": []})
        records = data.get("records") if isinstance(data, dict) else []
        if not isinstance(records, list):
            return None
        for idx, row in enumerate(records):
            if not isinstance(row, dict):
                continue
            if str(row.get("id")) != str(record_id):
                continue
            updated = dict(row)
            updated.update(fields)
            records[idx] = updated
            data["records"] = records
            _write_json(path, data)
            return updated
        return None


def mark_unblocked(account_name: str, user_id: int) -> int:
    """将匹配 user_id 且未解除的记录标为已解除。返回更新条数。"""
    with _LOCK:
        path = _records_path(account_name)
        data = _read_json(path, {"records": []})
        records = data.get("records") if isinstance(data, dict) else []
        if not isinstance(records, list):
            return 0
        count = 0
        now = utc_now_naive().isoformat() + "Z"
        for idx, row in enumerate(records):
            if not isinstance(row, dict):
                continue
            if row.get("user_id") != user_id:
                continue
            if row.get("unblocked"):
                continue
            updated = dict(row)
            updated["unblocked"] = True
            updated["unblocked_at"] = now
            records[idx] = updated
            count += 1
        if count:
            data["records"] = records
            _write_json(path, data)
        return count
