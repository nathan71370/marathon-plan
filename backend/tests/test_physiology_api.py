import json

import pytest

from app.db import connect


async def _seed_plan(tmp_db) -> None:
    zones = {
        "z1": {"bpm": [0, 119]},
        "z2": {"bpm": [119, 149]},
        "z3": {"bpm": [149, 169]},
        "z4": {"bpm": [169, 184]},
        "z5": {"bpm": [184, 199]},
    }
    async with connect(tmp_db) as c:
        await c.execute(
            "INSERT INTO plans (id, name, race_date, race_name, goal_time, "
            "target_pace, vma_kmh, hr_max, zones_json) "
            "VALUES (1, 'p', '2026-10-04', 'r', '3h40', '5:10', 15.5, 199, ?)",
            (json.dumps(zones),),
        )
        await c.commit()


@pytest.mark.asyncio
async def test_get_physiology_returns_stored_values(client, tmp_db):
    await _seed_plan(tmp_db)
    r = await client.get("/api/settings/physiology")
    assert r.status_code == 200
    body = r.json()
    assert body["fc_max"] == 199
    assert body["vma_kmh"] == 15.5
    assert "z2" in body["zones"]
    assert body["zones"]["z2"]["bpm"] == [119, 149]


@pytest.mark.asyncio
async def test_get_physiology_404_when_no_plan(client, tmp_db):
    r = await client.get("/api/settings/physiology")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_put_physiology_updates(client, tmp_db):
    await _seed_plan(tmp_db)
    new = {
        "fc_max": 195,
        "vma_kmh": 16.0,
        "zones": {
            "z1": {"bpm": [0, 115]},
            "z2": {"bpm": [115, 145]},
            "z3": {"bpm": [145, 165]},
            "z4": {"bpm": [165, 180]},
            "z5": {"bpm": [180, 195]},
        },
    }
    r = await client.put("/api/settings/physiology", json=new)
    assert r.status_code == 200
    r2 = await client.get("/api/settings/physiology")
    body = r2.json()
    assert body["fc_max"] == 195
    assert body["vma_kmh"] == 16.0
    assert body["zones"]["z2"]["bpm"] == [115, 145]


@pytest.mark.asyncio
async def test_put_physiology_rejects_non_contiguous(client, tmp_db):
    await _seed_plan(tmp_db)
    bad = {
        "fc_max": 199,
        "vma_kmh": 15.5,
        "zones": {
            "z1": {"bpm": [0, 119]},
            "z2": {"bpm": [120, 149]},  # gap: z1.high=119 vs z2.low=120
            "z3": {"bpm": [149, 169]},
            "z4": {"bpm": [169, 184]},
            "z5": {"bpm": [184, 199]},
        },
    }
    r = await client.put("/api/settings/physiology", json=bad)
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_put_physiology_rejects_fc_max_out_of_range(client, tmp_db):
    await _seed_plan(tmp_db)
    r = await client.put("/api/settings/physiology", json={
        "fc_max": 300, "vma_kmh": 15.5,
        "zones": {
            "z1": {"bpm": [0, 100]},
            "z2": {"bpm": [100, 200]},
            "z3": {"bpm": [200, 250]},
            "z4": {"bpm": [250, 280]},
            "z5": {"bpm": [280, 300]},
        },
    })
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_put_physiology_rejects_zone_above_fc_max(client, tmp_db):
    await _seed_plan(tmp_db)
    r = await client.put("/api/settings/physiology", json={
        "fc_max": 195,
        "vma_kmh": 15.5,
        "zones": {
            "z1": {"bpm": [0, 115]},
            "z2": {"bpm": [115, 145]},
            "z3": {"bpm": [145, 165]},
            "z4": {"bpm": [165, 180]},
            "z5": {"bpm": [180, 200]},  # 200 > fc_max=195
        },
    })
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_get_physiology_normalises_legacy_uppercase_keys(client, tmp_db):
    """Legacy DBs seeded from the xlsx loader hold Z1..Z5 (uppercase).
    GET must return z1..z5 so the frontend can read zones[z].bpm."""
    zones_upper = {
        "Z1": {"bpm": [0, 119]},
        "Z2": {"bpm": [119, 149]},
        "Z3": {"bpm": [149, 169]},
        "Z4": {"bpm": [169, 184]},
        "Z5": {"bpm": [184, 199]},
    }
    async with connect(tmp_db) as c:
        await c.execute(
            "INSERT INTO plans (id, name, race_date, race_name, goal_time, "
            "target_pace, vma_kmh, hr_max, zones_json) "
            "VALUES (1, 'p', '2026-10-04', 'r', '3h40', '5:10', 15.5, 199, ?)",
            (json.dumps(zones_upper),),
        )
        await c.commit()

    r = await client.get("/api/settings/physiology")
    assert r.status_code == 200
    body = r.json()
    assert set(body["zones"].keys()) == {"z1", "z2", "z3", "z4", "z5"}
    assert body["zones"]["z2"]["bpm"] == [119, 149]
