from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

import tg_signer.core as tg_core
from backend.services.telegram import accounts as accounts_module
from backend.services.telegram.accounts import TelegramAccountsMixin


class ProbeClient:
    """Test double that exposes whether the managed client scope was closed."""

    def __init__(
        self,
        error: BaseException | None = None,
        active_refs: int = 0,
    ) -> None:
        self.error = error
        self.active_refs = active_refs
        self.is_connected = active_refs > 0
        self.enter_count = 0
        self.exit_count = 0

    async def connect(self) -> bool:
        self.is_connected = True
        return True

    async def __aenter__(self) -> "ProbeClient":
        self.enter_count += 1
        self.active_refs += 1
        self.is_connected = True
        return self

    async def __aexit__(self, exc_type, exc_value, traceback) -> None:
        self.exit_count += 1
        self.active_refs -= 1
        self.is_connected = self.active_refs > 0

    async def get_me(self):
        if self.error is not None:
            raise self.error
        return SimpleNamespace(id=12345)


def _make_service(tmp_path, monkeypatch, client: ProbeClient):
    service = TelegramAccountsMixin()
    service.session_dir = tmp_path
    service.account_exists = lambda _account_name: True

    monkeypatch.setattr(
        accounts_module,
        "get_account_profile",
        lambda _account_name: {"proxy": "http://127.0.0.1:8080"},
    )
    monkeypatch.setattr(accounts_module, "build_proxy_dict", lambda _value: {})
    monkeypatch.setattr(accounts_module, "get_session_mode", lambda: "file")
    monkeypatch.setattr(tg_core, "get_client", lambda *args, **kwargs: client)
    return service


@pytest.mark.asyncio
async def test_check_account_status_closes_probe_client_on_success(
    tmp_path, monkeypatch
):
    client = ProbeClient()
    service = _make_service(tmp_path, monkeypatch, client)

    result = await service.check_account_status("account", timeout_seconds=1)

    assert result["ok"] is True
    assert client.enter_count == 1
    assert client.exit_count == 1
    assert client.is_connected is False


@pytest.mark.asyncio
async def test_check_account_status_preserves_managed_shared_client(
    tmp_path, monkeypatch
):
    client = ProbeClient(active_refs=1)
    service = _make_service(tmp_path, monkeypatch, client)

    result = await service.check_account_status("account", timeout_seconds=1)

    assert result["ok"] is True
    assert client.enter_count == 1
    assert client.exit_count == 1
    assert client.active_refs == 1
    assert client.is_connected is True


@pytest.mark.asyncio
async def test_check_account_status_closes_probe_client_on_timeout(
    tmp_path, monkeypatch
):
    client = ProbeClient(error=asyncio.TimeoutError())
    service = _make_service(tmp_path, monkeypatch, client)

    result = await service.check_account_status("account", timeout_seconds=1)

    assert result["code"] == "TIMEOUT"
    assert client.enter_count == 1
    assert client.exit_count == 1
    assert client.is_connected is False
