"""私聊防骚扰运行时：监听、处置、列表与解除。"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, Dict, List, Optional, Set, Tuple

from backend.core.config import get_settings
from backend.services.dm_auto_block import store
from backend.services.dm_auto_block.labels import decorate_record
from backend.services.dm_auto_block.rules import (
    EvaluateInput,
    evaluate,
    normalize_username,
    parse_whitelist,
)
from backend.utils.account_locks import get_account_lock
from backend.utils.proxy import build_proxy_dict
from backend.utils.tg_session import (
    get_account_proxy,
    get_account_session_string,
    get_session_mode,
    load_session_string_file,
)

logger = logging.getLogger("backend.dm_auto_block")

try:
    from pyrogram import filters
    from pyrogram.handlers import MessageHandler
    from pyrogram.types import Message
except Exception:  # pragma: no cover - import surface
    filters = None  # type: ignore
    MessageHandler = None  # type: ignore
    Message = Any  # type: ignore


class DmAutoBlockService:
    """caller must not share one client across accounts without account lock."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._handler_refs: List[Tuple[str, Any, Any]] = []
        self._active_key = ""
        self._peer_locks: Dict[str, asyncio.Lock] = {}
        self._self_ids: Dict[str, int] = {}

    def _peer_lock(self, account_name: str, user_id: int) -> asyncio.Lock:
        key = f"{account_name}:{user_id}"
        lock = self._peer_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._peer_locks[key] = lock
        return lock

    def get_config(self, account_name: str) -> Dict[str, Any]:
        return store.get_account_config(account_name)

    def set_config(
        self, account_name: str, enabled: bool, whitelist: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        cleaned: List[Dict[str, Any]] = []
        for item in whitelist:
            if not isinstance(item, dict):
                continue
            entry: Dict[str, Any] = {}
            if item.get("user_id") is not None and str(item.get("user_id")).strip() != "":
                try:
                    entry["user_id"] = int(item["user_id"])
                except (TypeError, ValueError):
                    pass
            uname = normalize_username(item.get("username"))
            if uname:
                entry["username"] = uname
            if entry:
                cleaned.append(entry)
        return store.set_account_config(account_name, enabled, cleaned)

    def list_records(
        self, account_name: str, limit: int = 50, offset: int = 0
    ) -> Dict[str, Any]:
        rows, total = store.list_records(account_name, limit=limit, offset=offset)
        return {
            "records": [decorate_record(r) for r in rows],
            "total": total,
            "limit": max(1, min(int(limit), 200)),
            "offset": max(0, int(offset)),
        }

    def set_enabled(self, account_name: str, enabled: bool) -> Dict[str, Any]:
        cfg = store.get_account_config(account_name)
        return store.set_account_config(
            account_name,
            enabled=bool(enabled),
            whitelist=list(cfg.get("whitelist") or []),
        )

    async def _open_client(self, account_name: str):
        from backend.services.config import get_config_service
        from tg_signer.core import get_client

        session_dir = get_settings().resolve_session_dir()
        global_settings = get_config_service().get_global_settings()
        tg_config = get_config_service().get_telegram_config()
        api_id = os.getenv("TG_API_ID") or tg_config.get("api_id")
        api_hash = os.getenv("TG_API_HASH") or tg_config.get("api_hash")
        try:
            api_id = int(api_id) if api_id is not None else None
        except (TypeError, ValueError):
            api_id = None

        proxy_value = get_account_proxy(account_name)
        if not proxy_value:
            proxy_value = (global_settings.get("global_proxy") or "").strip() or None
        proxy = build_proxy_dict(proxy_value) if proxy_value else None

        session_mode = get_session_mode()
        session_string = None
        in_memory = False
        if session_mode == "string":
            session_string = get_account_session_string(account_name) or load_session_string_file(
                session_dir, account_name
            )
            in_memory = bool(session_string)
            if not session_string:
                raise RuntimeError("账号没有可用 session_string")

        return get_client(
            account_name,
            proxy=proxy,
            workdir=session_dir,
            session_string=session_string,
            in_memory=in_memory,
            api_id=api_id,
            api_hash=api_hash,
            no_updates=False,
        )

    async def _ensure_self_id(self, account_name: str, client) -> Optional[int]:
        if account_name in self._self_ids:
            return self._self_ids[account_name]
        try:
            me = await client.get_me()
            uid = int(me.id)
            self._self_ids[account_name] = uid
            return uid
        except Exception as exc:
            logger.warning("dm-auto-block get_me failed %s: %s", account_name, exc)
            return None

    async def _has_prior_history(self, client, chat_id: int, message_id: int) -> Optional[bool]:
        try:
            async for msg in client.get_chat_history(chat_id, limit=5):
                mid = getattr(msg, "id", None)
                if mid is not None and mid != message_id:
                    return True
            return False
        except Exception as exc:
            logger.warning("dm-auto-block history check failed chat=%s: %s", chat_id, exc)
            return None

    async def _sleep_flood(self, exc: BaseException) -> bool:
        value = getattr(exc, "value", None)
        if value is None:
            return False
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            return False
        await asyncio.sleep(min(max(seconds, 0.0), 120.0))
        return True

    async def _enforce(
        self,
        account_name: str,
        client,
        user_id: int,
        username: Optional[str],
        chat_id: int,
        reason: str,
    ) -> Dict[str, Any]:
        record = store.append_record(
            account_name,
            {
                "user_id": user_id,
                "username": username,
                "chat_id": chat_id,
                "reason": reason,
                "status": "pending",
                "delete_ok": False,
                "block_ok": False,
                "unblocked": False,
                "error": None,
            },
        )
        delete_ok = False
        block_ok = False
        error: Optional[str] = None
        try:
            try:
                await client.delete_chat_history(chat_id, revoke=False)
                delete_ok = True
            except Exception as exc:
                if await self._sleep_flood(exc):
                    await client.delete_chat_history(chat_id, revoke=False)
                    delete_ok = True
                else:
                    raise
            try:
                await client.block_user(user_id)
                block_ok = True
            except Exception as exc:
                if await self._sleep_flood(exc):
                    await client.block_user(user_id)
                    block_ok = True
                else:
                    raise
        except Exception as exc:
            error = str(exc)[:300]
            logger.warning(
                "dm-auto-block enforce failed account=%s user=%s: %s",
                account_name,
                user_id,
                exc,
            )
        status = "success" if delete_ok and block_ok else "failed"
        updated = store.update_record(
            account_name,
            str(record["id"]),
            status=status,
            delete_ok=delete_ok,
            block_ok=block_ok,
            error=error,
        )
        return updated or record

    async def _on_message(self, account_name: str, client, message: Message) -> None:
        try:
            chat = message.chat
            if chat is None or getattr(chat, "type", None) is None:
                return
            chat_type = chat.type
            type_name = chat_type.name.lower() if hasattr(chat_type, "name") else str(chat_type).lower()
            if "private" not in type_name:
                return
            if getattr(message, "outgoing", False):
                return
            from_user = message.from_user
            if from_user is None:
                return

            cfg = store.get_account_config(account_name)
            whitelist = parse_whitelist(cfg.get("whitelist"))
            self_id = await self._ensure_self_id(account_name, client)
            has_prior = await self._has_prior_history(client, chat.id, message.id)
            result = evaluate(
                EvaluateInput(
                    enabled=bool(cfg.get("enabled")),
                    is_private=True,
                    from_user_id=int(from_user.id),
                    self_user_id=self_id,
                    is_bot=bool(getattr(from_user, "is_bot", False)),
                    is_contact=bool(getattr(from_user, "is_contact", False)),
                    username=getattr(from_user, "username", None),
                    has_prior_history=has_prior,
                    whitelist=whitelist,
                )
            )
            if result.action != "enforce":
                return

            user_id = int(from_user.id)
            async with self._peer_lock(account_name, user_id):
                # re-check history under lock to reduce double enforce
                has_prior2 = await self._has_prior_history(client, chat.id, message.id)
                if has_prior2 is not False:
                    return
                await self._enforce(
                    account_name,
                    client,
                    user_id,
                    normalize_username(getattr(from_user, "username", None)),
                    int(chat.id),
                    result.reason,
                )
        except Exception as exc:
            logger.warning(
                "dm-auto-block on_message failed account=%s: %s",
                account_name,
                exc,
                exc_info=True,
            )

    async def restart(self) -> None:
        async with self._lock:
            from tg_signer.core import _CLIENT_INSTANCES

            enabled = store.list_enabled_accounts()
            # only keep accounts that still have session presence via telegram list
            from backend.services.telegram import get_telegram_service

            known = {
                str(item.get("name"))
                for item in get_telegram_service().list_accounts()
                if item.get("name")
            }
            accounts = sorted(name for name in enabled if name in known)
            key = ",".join(accounts)
            if key == self._active_key and self._handler_refs:
                return

            await self.stop_locked()
            if not accounts:
                self._active_key = key
                return
            if filters is None or MessageHandler is None:
                logger.error("dm-auto-block: pyrogram handlers unavailable")
                return

            session_dir = get_settings().resolve_session_dir()
            started: Set[str] = set()
            for account_name in accounts:
                lock = get_account_lock(account_name)
                async with lock:
                    try:
                        from tg_signer.core import close_client_by_name as _close

                        client_key = str(session_dir.joinpath(account_name).resolve())
                        existing = _CLIENT_INSTANCES.get(client_key)
                        if (
                            existing is not None
                            and getattr(existing, "_tg_signpulse_no_updates", None) is True
                        ):
                            await _close(account_name, workdir=session_dir)

                        client = await self._open_client(account_name)

                        async def handler(
                            client, message: Message, name: str = account_name
                        ) -> None:
                            await self._on_message(name, client, message)

                        handler_ref = client.add_handler(
                            MessageHandler(handler, filters.private)
                        )
                        try:
                            await client.__aenter__()
                        except Exception:
                            try:
                                client.remove_handler(*handler_ref)
                            except Exception:
                                pass
                            logger.warning(
                                "dm-auto-block start failed for %s",
                                account_name,
                                exc_info=True,
                            )
                            continue
                        self._handler_refs.append((account_name, client, handler_ref))
                        started.add(account_name)
                        logger.info("dm-auto-block started for %s", account_name)
                    except Exception:
                        logger.warning(
                            "dm-auto-block start error for %s",
                            account_name,
                            exc_info=True,
                        )
            self._active_key = key if started == set(accounts) else ""

    async def stop_locked(self) -> None:
        for account_name, client, handler_ref in self._handler_refs:
            lock = get_account_lock(account_name)
            async with lock:
                try:
                    client.remove_handler(*handler_ref)
                except Exception:
                    pass
                try:
                    await client.__aexit__(None, None, None)
                except Exception:
                    pass
        self._handler_refs = []
        self._active_key = ""

    async def stop(self) -> None:
        async with self._lock:
            await self.stop_locked()

    async def list_tg_blocked(self, account_name: str, limit: int = 200) -> List[Dict[str, Any]]:
        lock = get_account_lock(account_name)
        async with lock:
            client = await self._open_client(account_name)
            await client.__aenter__()
            try:
                users: List[Dict[str, Any]] = []
                offset = 0
                page = 100
                while len(users) < limit:
                    batch = await self._fetch_blocked_page(client, offset=offset, limit=page)
                    if not batch:
                        break
                    users.extend(batch)
                    if len(batch) < page:
                        break
                    offset += len(batch)
                return users[:limit]
            finally:
                try:
                    await client.__aexit__(None, None, None)
                except Exception:
                    pass

    async def _fetch_blocked_page(
        self, client, offset: int, limit: int
    ) -> List[Dict[str, Any]]:
        try:
            from pyrogram.raw.functions.contacts import GetBlocked
            from pyrogram.raw.types import InputPeerEmpty
        except Exception as exc:
            raise RuntimeError(f"GetBlocked unavailable: {exc}") from exc

        result = await client.invoke(GetBlocked(offset=offset, limit=limit))
        users_by_id = {
            int(u.id): u for u in getattr(result, "users", []) or [] if getattr(u, "id", None)
        }
        items: List[Dict[str, Any]] = []
        for peer in getattr(result, "blocked", []) or []:
            peer_id = getattr(peer, "peer_id", None) or getattr(peer, "user_id", None)
            uid = getattr(peer_id, "user_id", None) if peer_id is not None else None
            if uid is None and isinstance(peer_id, int):
                uid = peer_id
            if uid is None:
                continue
            user = users_by_id.get(int(uid))
            items.append(
                {
                    "user_id": int(uid),
                    "username": normalize_username(getattr(user, "username", None) if user else None),
                    "first_name": getattr(user, "first_name", None) if user else None,
                    "last_name": getattr(user, "last_name", None) if user else None,
                    "is_bot": bool(getattr(user, "bot", False)) if user else False,
                }
            )
        # silence unused
        _ = InputPeerEmpty
        return items

    async def unblock(
        self,
        account_name: str,
        user_id: int,
        add_whitelist: bool = False,
    ) -> Dict[str, Any]:
        lock = get_account_lock(account_name)
        async with lock:
            client = await self._open_client(account_name)
            await client.__aenter__()
            try:
                try:
                    await client.unblock_user(user_id)
                except Exception as exc:
                    if await self._sleep_flood(exc):
                        await client.unblock_user(user_id)
                    else:
                        raise
            finally:
                try:
                    await client.__aexit__(None, None, None)
                except Exception:
                    pass

        store.mark_unblocked(account_name, user_id)
        if add_whitelist:
            cfg = store.get_account_config(account_name)
            whitelist = list(cfg.get("whitelist") or [])
            if not any(
                isinstance(x, dict) and x.get("user_id") == user_id for x in whitelist
            ):
                whitelist.append({"user_id": user_id})
            store.set_account_config(account_name, bool(cfg.get("enabled")), whitelist)
        return {
            "success": True,
            "user_id": user_id,
            "add_whitelist": add_whitelist,
            "config": store.get_account_config(account_name),
        }


_service: Optional[DmAutoBlockService] = None


def get_dm_auto_block_service() -> DmAutoBlockService:
    global _service
    if _service is None:
        _service = DmAutoBlockService()
    return _service
