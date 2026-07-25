"""私聊防骚扰纯规则：无 IO，便于单测。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, List, Optional


@dataclass(frozen=True)
class WhitelistEntry:
    user_id: Optional[int] = None
    username: Optional[str] = None


@dataclass(frozen=True)
class EvaluateInput:
    enabled: bool
    is_private: bool
    from_user_id: Optional[int]
    self_user_id: Optional[int]
    is_bot: bool
    is_contact: bool
    username: Optional[str]
    has_prior_history: Optional[bool]
    """None = 历史不可判定，必须跳过。"""
    whitelist: List[WhitelistEntry]


@dataclass(frozen=True)
class EvaluateResult:
    action: str
    """enforce | skip"""
    reason: str


def normalize_username(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    if text.startswith("@"):
        text = text[1:]
    text = text.strip().lower()
    return text or None


def parse_whitelist(raw: Any) -> List[WhitelistEntry]:
    if not isinstance(raw, list):
        return []
    entries: List[WhitelistEntry] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        user_id = item.get("user_id")
        username = normalize_username(item.get("username"))
        parsed_id: Optional[int] = None
        if user_id is not None and str(user_id).strip() != "":
            try:
                parsed_id = int(user_id)
            except (TypeError, ValueError):
                parsed_id = None
        if parsed_id is None and username is None:
            continue
        entries.append(WhitelistEntry(user_id=parsed_id, username=username))
    return entries


def whitelist_match(
    user_id: Optional[int],
    username: Optional[str],
    whitelist: Iterable[WhitelistEntry],
) -> bool:
    uname = normalize_username(username)
    for entry in whitelist:
        if entry.user_id is not None and user_id is not None and entry.user_id == user_id:
            return True
        if entry.username and uname and entry.username == uname:
            return True
    return False


def evaluate(inp: EvaluateInput) -> EvaluateResult:
    if not inp.enabled:
        return EvaluateResult(action="skip", reason="disabled")
    if not inp.is_private:
        return EvaluateResult(action="skip", reason="not_private")
    if inp.from_user_id is None:
        return EvaluateResult(action="skip", reason="no_from_user")
    if inp.self_user_id is not None and inp.from_user_id == inp.self_user_id:
        return EvaluateResult(action="skip", reason="self")
    if inp.is_bot:
        return EvaluateResult(action="skip", reason="is_bot")
    if inp.is_contact:
        return EvaluateResult(action="skip", reason="is_contact")
    if whitelist_match(inp.from_user_id, inp.username, inp.whitelist):
        return EvaluateResult(action="skip", reason="whitelist")
    if inp.has_prior_history is None:
        return EvaluateResult(action="skip", reason="history_unknown")
    if inp.has_prior_history:
        return EvaluateResult(action="skip", reason="has_history")
    return EvaluateResult(action="enforce", reason="first_non_contact_dm")
