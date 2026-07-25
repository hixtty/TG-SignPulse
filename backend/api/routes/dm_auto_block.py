"""私聊防骚扰 API。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from backend.core.auth import get_current_user
from backend.models.user import User
from backend.services.dm_auto_block import get_dm_auto_block_service
from backend.services.telegram import get_telegram_service

router = APIRouter()


class WhitelistItem(BaseModel):
    user_id: Optional[int] = None
    username: Optional[str] = None


class DmConfigUpdate(BaseModel):
    enabled: bool = False
    whitelist: List[WhitelistItem] = Field(default_factory=list)


class DmEnabledUpdate(BaseModel):
    enabled: bool


class UnblockRequest(BaseModel):
    user_id: int
    add_whitelist: bool = False


def _ensure_account(account_name: str) -> None:
    if not get_telegram_service().account_exists(account_name):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="账号不存在")


@router.get("/{account_name}/dm-auto-block")
async def get_dm_auto_block_config(
    account_name: str,
    _user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    _ensure_account(account_name)
    cfg = get_dm_auto_block_service().get_config(account_name)
    return {"account_name": account_name, **cfg}


@router.put("/{account_name}/dm-auto-block")
async def update_dm_auto_block_config(
    account_name: str,
    body: DmConfigUpdate,
    _user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    _ensure_account(account_name)
    service = get_dm_auto_block_service()
    cfg = service.set_config(
        account_name,
        enabled=body.enabled,
        whitelist=[item.dict() for item in body.whitelist],
    )
    await service.restart()
    return {"account_name": account_name, **cfg}


@router.patch("/{account_name}/dm-auto-block/enabled")
async def patch_dm_auto_block_enabled(
    account_name: str,
    body: DmEnabledUpdate,
    _user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """仅切换启用状态，保留白名单。"""
    _ensure_account(account_name)
    service = get_dm_auto_block_service()
    cfg = service.set_enabled(account_name, body.enabled)
    await service.restart()
    return {"account_name": account_name, **cfg}


@router.get("/{account_name}/dm-auto-block/records")
async def list_dm_auto_block_records(
    account_name: str,
    limit: int = 20,
    offset: int = 0,
    _user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    _ensure_account(account_name)
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    payload = get_dm_auto_block_service().list_records(
        account_name, limit=limit, offset=offset
    )
    return {"account_name": account_name, **payload}


@router.get("/{account_name}/dm-auto-block/tg-blocked")
async def list_tg_blocked(
    account_name: str,
    limit: int = 200,
    _user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    _ensure_account(account_name)
    limit = max(1, min(limit, 1000))
    try:
        users = await get_dm_auto_block_service().list_tg_blocked(account_name, limit=limit)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"同步 Telegram 已拉黑失败: {exc}",
        ) from exc
    return {"account_name": account_name, "users": users, "total": len(users)}


@router.post("/{account_name}/dm-auto-block/unblock")
async def unblock_user(
    account_name: str,
    body: UnblockRequest,
    _user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    _ensure_account(account_name)
    try:
        result = await get_dm_auto_block_service().unblock(
            account_name,
            user_id=body.user_id,
            add_whitelist=body.add_whitelist,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"解除拉黑失败: {exc}",
        ) from exc
    return result
