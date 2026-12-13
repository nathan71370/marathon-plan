import pytest

from app.db import init_db
from app.models.push import PushSubscription
from app.repositories import push_subscriptions as repo


@pytest.mark.asyncio
async def test_insert_and_list(tmp_db):
    sub = PushSubscription(
        endpoint="https://push.example/123",
        p256dh="BPUBK", auth="AUTHK", user_agent="test/1.0",
    )
    await repo.upsert(sub)
    all_ = await repo.list_all()
    assert len(all_) == 1
    assert all_[0].endpoint == "https://push.example/123"


@pytest.mark.asyncio
async def test_upsert_is_idempotent_on_endpoint(tmp_db):
    sub1 = PushSubscription(endpoint="https://e/1", p256dh="A", auth="B")
    sub2 = PushSubscription(endpoint="https://e/1", p256dh="C", auth="D", user_agent="ua2")
    await repo.upsert(sub1)
    await repo.upsert(sub2)
    all_ = await repo.list_all()
    assert len(all_) == 1
    assert all_[0].p256dh == "C"
    assert all_[0].user_agent == "ua2"


@pytest.mark.asyncio
async def test_delete_by_endpoint(tmp_db):
    await repo.upsert(PushSubscription(endpoint="https://e/x", p256dh="A", auth="B"))
    deleted = await repo.delete_by_endpoint("https://e/x")
    assert deleted is True
    assert await repo.list_all() == []


@pytest.mark.asyncio
async def test_delete_missing_returns_false(tmp_db):
    assert await repo.delete_by_endpoint("https://nope") is False


@pytest.mark.asyncio
async def test_record_error(tmp_db):
    await repo.upsert(PushSubscription(endpoint="https://e/y", p256dh="A", auth="B"))
    await repo.record_error("https://e/y", "410 Gone")
    all_ = await repo.list_all()
    assert all_[0].last_error == "410 Gone"
