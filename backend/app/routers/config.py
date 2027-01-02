from fastapi import APIRouter

from app.settings import settings

router = APIRouter(tags=["config"])


@router.get("/api/config")
async def config() -> dict:
    """What the signed-in app needs from the server's settings."""
    return {"home_url": settings.home_url or None}
