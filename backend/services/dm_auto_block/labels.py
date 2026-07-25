"""防骚扰状态/原因中文文案。"""

from __future__ import annotations

from typing import Any, Dict, Optional

REASON_ZH: Dict[str, str] = {
    "first_non_contact_dm": "首次非联系人私聊",
    "disabled": "防护未启用",
    "not_private": "非私聊",
    "no_from_user": "无发送者",
    "self": "本人消息",
    "is_bot": "机器人消息",
    "is_contact": "联系人",
    "whitelist": "白名单豁免",
    "history_unknown": "历史不可判定",
    "has_history": "已有聊天历史",
}

STATUS_ZH: Dict[str, str] = {
    "success": "成功",
    "failed": "失败",
    "pending": "处理中",
}


def reason_text(code: Optional[str]) -> str:
    if not code:
        return "-"
    key = str(code).strip()
    return REASON_ZH.get(key, key)


def status_text(code: Optional[str]) -> str:
    if not code:
        return "-"
    key = str(code).strip()
    return STATUS_ZH.get(key, key)


def decorate_record(row: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(row)
    out["reason_text"] = reason_text(out.get("reason"))
    out["status_text"] = status_text(out.get("status"))
    if out.get("unblocked"):
        out["unblocked_text"] = "已解除"
    else:
        out["unblocked_text"] = "拉黑中" if out.get("block_ok") else "-"
    return out
