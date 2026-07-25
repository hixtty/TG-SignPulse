"""账号级私聊防骚扰。"""

from backend.services.dm_auto_block.service import (
    DmAutoBlockService,
    get_dm_auto_block_service,
)

__all__ = ["DmAutoBlockService", "get_dm_auto_block_service"]
