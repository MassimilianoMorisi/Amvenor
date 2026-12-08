from fastapi import APIRouter

from app.api.v1 import auth, health, users

api_v1_router: APIRouter = APIRouter()
api_v1_router.include_router(health.router, tags=["health"])
api_v1_router.include_router(auth.router, tags=["auth"])
api_v1_router.include_router(users.router, tags=["users"])
