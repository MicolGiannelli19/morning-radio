from fastapi import APIRouter

router = APIRouter(tags=["utils"])


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness check."""
    return {"status": "ok"}
