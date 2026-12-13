# backend/tests/test_fit_api.py
"""3 tests for GET /api/workouts/{id}/fit."""
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "plan_marathon_lyon_final.xlsx"


async def test_fit_download_works_for_non_rest_workout(client, tmp_db):
    """Non-rest workout → 200 with FIT binary."""
    from scripts.seed_from_xlsx import seed

    await seed(FIXTURE, tmp_db)
    # Find a non-rest workout
    r = await client.get("/api/plan")
    wid = next(
        w["id"] for wk in r.json()["weeks"]
        for w in wk["workouts"] if w["kind"] != "rest"
    )
    r = await client.get(f"/api/workouts/{wid}/fit")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/fit"
    assert "attachment" in r.headers.get("content-disposition", "")
    assert ".fit" in r.headers.get("content-disposition", "")
    # FIT binary magic
    assert r.content[8:12] == b".FIT"


async def test_fit_download_rejects_rest_workout(client, tmp_db):
    """Rest day workout → 400."""
    from scripts.seed_from_xlsx import seed

    await seed(FIXTURE, tmp_db)
    r = await client.get("/api/plan")
    wid = next(
        w["id"] for wk in r.json()["weeks"]
        for w in wk["workouts"] if w["kind"] == "rest"
    )
    r = await client.get(f"/api/workouts/{wid}/fit")
    assert r.status_code == 400


async def test_fit_download_404_on_unknown_id(client, tmp_db):
    """Unknown workout ID → 404."""
    from scripts.seed_from_xlsx import seed

    await seed(FIXTURE, tmp_db)
    r = await client.get("/api/workouts/999999/fit")
    assert r.status_code == 404
