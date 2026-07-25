from backend.services.dm_auto_block.rules import (
    EvaluateInput,
    WhitelistEntry,
    evaluate,
    normalize_username,
    parse_whitelist,
    whitelist_match,
)


def _base(**kwargs):
    data = dict(
        enabled=True,
        is_private=True,
        from_user_id=1001,
        self_user_id=1,
        is_bot=False,
        is_contact=False,
        username="spammer",
        has_prior_history=False,
        whitelist=[],
    )
    data.update(kwargs)
    return EvaluateInput(**data)


def test_enforce_first_non_contact():
    r = evaluate(_base())
    assert r.action == "enforce"
    assert r.reason == "first_non_contact_dm"


def test_skip_disabled_bot_contact_whitelist_history():
    assert evaluate(_base(enabled=False)).reason == "disabled"
    assert evaluate(_base(is_bot=True)).reason == "is_bot"
    assert evaluate(_base(is_contact=True)).reason == "is_contact"
    assert evaluate(_base(has_prior_history=True)).reason == "has_history"
    assert evaluate(_base(has_prior_history=None)).reason == "history_unknown"
    assert (
        evaluate(
            _base(whitelist=[WhitelistEntry(user_id=1001)])
        ).reason
        == "whitelist"
    )
    assert (
        evaluate(
            _base(whitelist=[WhitelistEntry(username="spammer")])
        ).reason
        == "whitelist"
    )


def test_skip_self_and_non_private():
    assert evaluate(_base(from_user_id=1, self_user_id=1)).reason == "self"
    assert evaluate(_base(is_private=False)).reason == "not_private"
    assert evaluate(_base(from_user_id=None)).reason == "no_from_user"


def test_whitelist_helpers():
    assert normalize_username("@Foo") == "foo"
    entries = parse_whitelist(
        [{"user_id": "12", "username": "@Bar"}, {"user_id": "x"}, {}]
    )
    assert len(entries) == 1
    assert entries[0].user_id == 12
    assert entries[0].username == "bar"
    assert whitelist_match(12, None, entries)
    assert whitelist_match(99, "bar", entries)
    assert not whitelist_match(99, "baz", entries)
