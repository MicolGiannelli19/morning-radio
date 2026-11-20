from fastapi import APIRouter

router = APIRouter(tags=["utils"])


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness check, used by the testing skill."""
    return {"status": "ok"}
