# backend/tests/test_workout_api.py
from pathlib import Path
from scripts.seed_from_xlsx import seed

FIXTURE = Path(__file__).parent / "fixtures" / "plan_marathon_lyon_final.xlsx"

async def test_patch_workout_status(client, tmp_db):
    await seed(FIXTURE, tmp_db)
    # take the first long run
    r = await client.get("/api/plan")
    wid = next(
        w["id"] for wk in r.json()["weeks"] for w in wk["workouts"] if w["kind"] == "long_run"
    )
    r = await client.patch(f"/api/workouts/{wid}", json={"status": "done"})
    assert r.status_code == 200
    assert r.json()["status"] == "done"

async def test_swap_within_week(client, tmp_db):
    await seed(FIXTURE, tmp_db)
    r = await client.get("/api/plan")
    week1_workouts = r.json()["weeks"][0]["workouts"]
    lundi = week1_workouts[0]  # easy
    jeudi = week1_workouts[3]  # rest
    r = await client.post(
        f"/api/workouts/{lundi['id']}/swap",
        json={"target_workout_id": jeudi["id"]},
    )
    assert r.status_code == 200
    assert r.json()["a"]["date"] == jeudi["date"]
    assert r.json()["b"]["date"] == lundi["date"]

async def test_swap_across_weeks_rejected(client, tmp_db):
    await seed(FIXTURE, tmp_db)
    r = await client.get("/api/plan")
    w_week1 = r.json()["weeks"][0]["workouts"][0]
    w_week2 = r.json()["weeks"][1]["workouts"][0]
    r = await client.post(
        f"/api/workouts/{w_week1['id']}/swap",
        json={"target_workout_id": w_week2["id"]},
    )
    assert r.status_code == 400

async def test_reset_restores_original_date(client, tmp_db):
    await seed(FIXTURE, tmp_db)
    r = await client.get("/api/plan")
    lundi = r.json()["weeks"][0]["workouts"][0]
    jeudi = r.json()["weeks"][0]["workouts"][3]
    await client.post(f"/api/workouts/{lundi['id']}/swap",
                      json={"target_workout_id": jeudi["id"]})
    r = await client.post(f"/api/workouts/{lundi['id']}/reset")
    assert r.status_code == 200
    assert r.json()["date"] == r.json()["original_date"]

async def test_reset_after_swap_moves_occupant_back(client, tmp_db):
    """Swap lundi↔jeudi then reset lundi; assert jeudi is also back at its original date."""
    await seed(FIXTURE, tmp_db)
    r = await client.get("/api/plan")
    week1 = r.json()["weeks"][0]["workouts"]
    lundi = week1[0]
    jeudi = week1[3]
    lundi_original_date = lundi["original_date"]
    jeudi_original_date = jeudi["original_date"]

    # swap lundi ↔ jeudi
    swap_r = await client.post(
        f"/api/workouts/{lundi['id']}/swap",
        json={"target_workout_id": jeudi["id"]},
    )
    assert swap_r.status_code == 200

    # reset lundi (which is now sitting at jeudi's slot)
    reset_r = await client.post(f"/api/workouts/{lundi['id']}/reset")
    assert reset_r.status_code == 200
    assert reset_r.json()["date"] == lundi_original_date

    # jeudi should also be back at its original date (cascade)
    r2 = await client.get("/api/plan")
    week1_updated = r2.json()["weeks"][0]["workouts"]
    jeudi_updated = next(w for w in week1_updated if w["id"] == jeudi["id"])
    assert jeudi_updated["date"] == jeudi_original_date
