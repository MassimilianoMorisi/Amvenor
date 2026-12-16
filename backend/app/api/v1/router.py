from fastapi import APIRouter

from app.api.v1 import (
    accounts,
    attachments,
    auth,
    budgets,
    categories,
    dashboard,
    export,
    goals,
    health,
    imports,
    recurring,
    transactions,
    users,
)

api_v1_router: APIRouter = APIRouter()
api_v1_router.include_router(health.router, tags=["health"])
api_v1_router.include_router(auth.router, tags=["auth"])
api_v1_router.include_router(users.router, tags=["users"])
api_v1_router.include_router(accounts.router, tags=["accounts"])
api_v1_router.include_router(categories.router, tags=["categories"])
api_v1_router.include_router(transactions.router, tags=["transactions"])
api_v1_router.include_router(attachments.router, tags=["attachments"])
api_v1_router.include_router(budgets.router, tags=["budgets"])
api_v1_router.include_router(recurring.router, tags=["recurring"])
api_v1_router.include_router(goals.router, tags=["goals"])
api_v1_router.include_router(dashboard.router, tags=["dashboard"])
api_v1_router.include_router(export.router, tags=["export"])
api_v1_router.include_router(imports.router, tags=["imports"])
