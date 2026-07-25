from pathlib import Path

import backend.services.dm_auto_block.store as store


def test_store_config_and_records(tmp_path, monkeypatch):
    class S:
        def resolve_workdir(self):
            return Path(tmp_path)

    monkeypatch.setattr(store, "get_settings", lambda: S())

    cfg = store.get_account_config("acc1")
    assert cfg["enabled"] is False
    assert cfg["whitelist"] == []

    saved = store.set_account_config(
        "acc1", True, [{"user_id": 1, "username": "a"}]
    )
    assert saved["enabled"] is True
    assert store.list_enabled_accounts() == ["acc1"]

    row = store.append_record(
        "acc1",
        {
            "user_id": 9,
            "status": "success",
            "unblocked": False,
        },
    )
    assert row["id"]
    listed, total = store.list_records("acc1", limit=10, offset=0)
    assert total == 1
    assert listed[0]["user_id"] == 9

    n = store.mark_unblocked("acc1", 9)
    assert n == 1
    listed2, total2 = store.list_records("acc1")
    assert total2 == 1
    assert listed2[0]["unblocked"] is True
