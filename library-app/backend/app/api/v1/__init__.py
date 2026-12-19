from fastapi import APIRouter, Depends

from app.api.v1.admin import router as admin_router
from app.api.v1.admin_content import router as admin_content_router
from app.api.v1.admin_packs import router as admin_packs_router
from app.api.v1.auth_routes import router as auth_router
from app.api.v1.data_routes import router as data_router
from app.api.v1.lanes import router as lanes_router
from app.api.v1.loans import router as loans_router
from app.api.v1.packs_routes import router as packs_router
from app.auth import CurrentUser, require_user

router = APIRouter()
router.include_router(auth_router, prefix="/auth")
router.include_router(packs_router, prefix="/packs")
router.include_router(admin_router, prefix="/admin")
router.include_router(admin_packs_router, prefix="/admin")
router.include_router(admin_content_router, prefix="/admin")
router.include_router(loans_router, prefix="/loans")
router.include_router(lanes_router)
router.include_router(data_router)


@router.get("/me")
def me(user: CurrentUser = Depends(require_user)):
    return {"uid": user.uid, "email": user.email, "role": user.role, **({"clubId": user.club_id} if user.club_id else {})}


def build_router(edition: str = "full") -> APIRouter:
    """All routers mount unconditionally now that Firebase Spark limits are gone."""
    return router
