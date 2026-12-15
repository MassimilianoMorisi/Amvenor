import json
from http import HTTPStatus
from typing import Any, Final

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.models.goal import SavingsGoal, SavingsGoalContribution
from app.models.user import User

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.integration

STRONG_PASSWORD: Final[str] = "AmvenorStrongPass123!"


def _extract_csrf_cookie(response: Response, cookie_name: str) -> str:
    prefix: str = f"{cookie_name}="
    for header in response.headers.get_list("set-cookie"):
        if header.startswith(prefix):
            return header.split(";", maxsplit=1)[0].split("=", maxsplit=1)[1]
    raise AssertionError(f"Missing Set-Cookie header for {cookie_name!r}")


def _setup_user(
    client: TestClient,
    *,
    settings: Settings,
    email: str,
    currency: str | None = "EUR",
) -> dict[str, str]:
    reg_res: Response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": STRONG_PASSWORD},
    )
    assert reg_res.status_code == HTTPStatus.CREATED
    headers: dict[str, str] = {
        "X-CSRF-Token": _extract_csrf_cookie(reg_res, settings.csrf_cookie_name),
    }
    if currency is not None:
        assert (
            client.patch(
                "/api/v1/users/me",
                headers=headers,
                json={"base_currency": currency},
            ).status_code
            == HTTPStatus.OK
        )
    return headers


def test_goals_guards_validation_currency_lock_and_account_protection(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        assert client.get("/api/v1/goals").status_code == HTTPStatus.UNAUTHORIZED

        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="goal-guard@example.com",
            currency=None,
        )

        pre_onboard: Response = client.get("/api/v1/goals")
        assert pre_onboard.status_code == HTTPStatus.CONFLICT
        assert pre_onboard.json()["error"]["code"] == "onboarding_required"

        assert (
            client.patch(
                "/api/v1/users/me",
                headers=headers,
                json={"base_currency": "JPY"},
            ).status_code
            == HTTPStatus.OK
        )

        assert (
            client.post(
                "/api/v1/goals",
                json={"name": "Trip", "target_amount": "100000"},
            ).status_code
            == HTTPStatus.FORBIDDEN
        )

        for bad_payload in (
            {"name": "   ", "target_amount": "100000"},
            {"name": "Trip", "target_amount": "0"},
            {"name": "Trip", "target_amount": "-500"},
            {"name": "Trip", "target_amount": "1000.5"},
        ):
            res: Response = client.post(
                "/api/v1/goals",
                headers=headers,
                json=bad_payload,
            )
            assert res.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

        created_res: Response = client.post(
            "/api/v1/goals",
            headers=headers,
            json={"name": "Emergency Fund", "target_amount": "500000"},
        )
        assert created_res.status_code == HTTPStatus.CREATED
        goal: dict[str, Any] = created_res.json()
        assert goal["currency"] == "JPY"
        assert goal["target_amount"] == "500000"
        assert goal["current_amount"] == "0"
        assert goal["remaining_amount"] == "500000"
        assert goal["percent_complete"] == "0.0"
        assert goal["status"] == "in_progress"

        lock_res: Response = client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"base_currency": "EUR"},
        )
        assert lock_res.status_code == HTTPStatus.CONFLICT
        assert lock_res.json()["error"]["code"] == "base_currency_locked"

        assert (
            client.post(
                f"/api/v1/goals/{goal['id']}/contributions",
                headers=headers,
                json={"amount": "0"},
            ).status_code
            == HTTPStatus.UNPROCESSABLE_ENTITY
        )

        acc_id: str = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={"name": "Savings", "account_type": "bank"},
        ).json()["id"]
        assert (
            client.patch(
                f"/api/v1/goals/{goal['id']}",
                headers=headers,
                json={"linked_account_id": acc_id},
            ).status_code
            == HTTPStatus.OK
        )

        del_acc: Response = client.delete(
            f"/api/v1/accounts/{acc_id}",
            headers=headers,
        )
        assert del_acc.status_code == HTTPStatus.CONFLICT
        assert del_acc.json()["error"]["code"] == "account_in_use"


def test_goals_contributions_balance_checks_dashboard_and_export(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="goal-flow@example.com",
            currency="EUR",
        )

        savings_id: str = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={
                "name": "Savings Vault",
                "account_type": "bank",
                "opening_balance": "1000.00",
                "opening_balance_date": "2026-12-01",
            },
        ).json()["id"]

        goal_res: Response = client.post(
            "/api/v1/goals",
            headers=headers,
            json={
                "name": "Japan Trip",
                "target_amount": "500.00",
                "target_date": "2027-06-01",
                "linked_account_id": savings_id,
                "notes": "Flights + hotels",
            },
        )
        assert goal_res.status_code == HTTPStatus.CREATED
        goal_id: str = goal_res.json()["id"]
        assert goal_res.json()["linked_account_name"] == "Savings Vault"

        c1_detail: dict[str, Any] = client.post(
            f"/api/v1/goals/{goal_id}/contributions",
            headers=headers,
            json={
                "amount": "300.00",
                "contribution_date": "2026-12-05",
                "note": "Initial deposit",
            },
        ).json()
        assert c1_detail["current_amount"] == "300.00"
        assert c1_detail["remaining_amount"] == "200.00"
        assert c1_detail["percent_complete"] == "60.0"
        assert c1_detail["status"] == "in_progress"
        c1_id: str = c1_detail["contributions"][0]["id"]

        c2_detail: dict[str, Any] = client.post(
            f"/api/v1/goals/{goal_id}/contributions",
            headers=headers,
            json={
                "amount": "250.00",
                "contribution_date": "2026-12-10",
                "note": "Bonus",
            },
        ).json()
        assert c2_detail["current_amount"] == "550.00"
        assert c2_detail["remaining_amount"] == "0.00"
        assert c2_detail["percent_complete"] == "110.0"
        assert c2_detail["status"] == "completed"
        assert c2_detail["contributions_count"] == 2

        w1_detail: dict[str, Any] = client.post(
            f"/api/v1/goals/{goal_id}/contributions",
            headers=headers,
            json={
                "amount": "-150.00",
                "contribution_date": "2026-12-12",
                "note": "Emergency dip",
            },
        ).json()
        assert w1_detail["current_amount"] == "400.00"
        assert w1_detail["remaining_amount"] == "100.00"
        assert w1_detail["percent_complete"] == "80.0"
        assert w1_detail["status"] == "in_progress"
        w1_id: str = next(
            c["id"] for c in w1_detail["contributions"] if c["amount"] == "-150.00"
        )

        over_w: Response = client.post(
            f"/api/v1/goals/{goal_id}/contributions",
            headers=headers,
            json={"amount": "-450.00"},
        )
        assert over_w.status_code == HTTPStatus.CONFLICT
        assert over_w.json()["error"]["code"] == "insufficient_goal_balance"

        assert (
            client.post(
                f"/api/v1/goals/{goal_id}/contributions",
                headers=headers,
                json={"amount": "-200.00", "contribution_date": "2026-12-13"},
            ).status_code
            == HTTPStatus.CREATED
        )
        bad_del: Response = client.delete(
            f"/api/v1/goals/{goal_id}/contributions/{c1_id}",
            headers=headers,
        )
        assert bad_del.status_code == HTTPStatus.CONFLICT
        assert bad_del.json()["error"]["code"] == "insufficient_goal_balance"

        assert (
            client.delete(
                f"/api/v1/goals/{goal_id}/contributions/{w1_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.NO_CONTENT
        )
        refreshed: dict[str, Any] = client.get(f"/api/v1/goals/{goal_id}").json()
        assert refreshed["current_amount"] == "350.00"
        assert refreshed["remaining_amount"] == "150.00"
        assert refreshed["contributions_count"] == 3

        dash: dict[str, Any] = client.get(
            "/api/v1/dashboard/summary?month=2026-12",
        ).json()
        assert dash["total_balance"] == "1000.00"
        assert dash["monthly_expense"] == "0.00"
        assert dash["goals_summary"]["total_target"] == "500.00"
        assert dash["goals_summary"]["total_saved"] == "350.00"
        assert dash["goals_summary"]["total_remaining"] == "150.00"
        assert dash["goals_summary"]["percent_complete"] == "70.0"
        assert dash["goals_summary"]["active_count"] == 1
        assert dash["goals_summary"]["completed_count"] == 0
        assert len(dash["goals_summary"]["items"]) == 1

        exported: dict[str, Any] = json.loads(
            client.get("/api/v1/export/data.json").text,
        )
        assert exported["schema_version"] == "1.4"
        assert len(exported["savings_goals"]) == 1
        assert exported["savings_goals"][0]["current_amount"] == "350.00"
        assert len(exported["savings_goals"][0]["contributions"]) == 3

        assert (
            client.patch(
                f"/api/v1/goals/{goal_id}",
                headers=headers,
                json={"is_archived": True},
            ).status_code
            == HTTPStatus.OK
        )
        assert client.get("/api/v1/goals").json()["goals"] == []
        assert (
            len(client.get("/api/v1/goals?include_archived=true").json()["goals"]) == 1
        )
        archived_post: Response = client.post(
            f"/api/v1/goals/{goal_id}/contributions",
            headers=headers,
            json={"amount": "10.00"},
        )
        assert archived_post.status_code == HTTPStatus.CONFLICT
        assert archived_post.json()["error"]["code"] == "goal_archived"

        assert (
            client.delete(
                f"/api/v1/goals/{goal_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.NO_CONTENT
        )
        assert (
            client.get(f"/api/v1/accounts/{savings_id}").json()["balance"] == "1000.00"
        )


def test_goals_user_isolation_and_gdpr_cascade(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        headers_a: dict[str, str] = _setup_user(
            client_a,
            settings=integration_settings,
            email="goal-a@example.com",
        )
        headers_b: dict[str, str] = _setup_user(
            client_b,
            settings=integration_settings,
            email="goal-b@example.com",
        )

        acc_a: str = client_a.post(
            "/api/v1/accounts",
            headers=headers_a,
            json={"name": "A Savings", "account_type": "bank"},
        ).json()["id"]

        goal_a: str = client_a.post(
            "/api/v1/goals",
            headers=headers_a,
            json={
                "name": "House Down Payment",
                "target_amount": "10000.00",
                "linked_account_id": acc_a,
            },
        ).json()["id"]
        contrib_a: str = client_a.post(
            f"/api/v1/goals/{goal_a}/contributions",
            headers=headers_a,
            json={"amount": "500.00"},
        ).json()["contributions"][0]["id"]

        assert (
            client_b.get(f"/api/v1/goals/{goal_a}").status_code == HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.post(
                "/api/v1/goals",
                headers=headers_b,
                json={
                    "name": "Hijack",
                    "target_amount": "100.00",
                    "linked_account_id": acc_a,
                },
            ).status_code
            == HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.post(
                f"/api/v1/goals/{goal_a}/contributions",
                headers=headers_b,
                json={"amount": "10.00"},
            ).status_code
            == HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.delete(
                f"/api/v1/goals/{goal_a}/contributions/{contrib_a}",
                headers=headers_b,
            ).status_code
            == HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.delete(
                f"/api/v1/goals/{goal_a}",
                headers=headers_b,
            ).status_code
            == HTTPStatus.NOT_FOUND
        )

    with Session(clean_integration_db) as db:
        user_a: User | None = db.scalar(
            select(User).where(User.email == "goal-a@example.com"),
        )
        assert user_a is not None
        db.delete(user_a)
        db.commit()
        assert db.scalar(select(func.count(SavingsGoal.id))) == 0
        assert db.scalar(select(func.count(SavingsGoalContribution.id))) == 0
