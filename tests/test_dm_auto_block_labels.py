from backend.services.dm_auto_block.labels import decorate_record, reason_text, status_text


def test_labels_zh():
    assert status_text("success") == "成功"
    assert reason_text("first_non_contact_dm") == "首次非联系人私聊"
    row = decorate_record(
        {"status": "success", "reason": "first_non_contact_dm", "block_ok": True}
    )
    assert row["status_text"] == "成功"
    assert row["reason_text"] == "首次非联系人私聊"
    assert row["unblocked_text"] == "拉黑中"
