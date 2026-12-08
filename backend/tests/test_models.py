from collections.abc import Mapping

from sqlalchemy import Table

from app.models import Base


def test_auth_models_register_expected_tables_and_columns() -> None:
    tables: Mapping[str, Table] = Base.metadata.tables

    assert "users" in tables
    assert "user_sessions" in tables

    users_table: Table = tables["users"]
    sessions_table: Table = tables["user_sessions"]

    user_columns: set[str] = set(users_table.columns.keys())
    session_columns: set[str] = set(sessions_table.columns.keys())

    assert user_columns == {
        "id",
        "email",
        "password_hash",
        "display_name",
        "base_currency",
        "is_active",
        "created_at",
        "updated_at",
    }
    assert session_columns == {
        "id",
        "user_id",
        "token_hash",
        "csrf_token",
        "created_at",
        "last_seen_at",
        "expires_at",
        "revoked_at",
    }


def test_auth_models_follow_naming_conventions() -> None:
    tables: Mapping[str, Table] = Base.metadata.tables
    users_table: Table = tables["users"]
    sessions_table: Table = tables["user_sessions"]

    user_constraints: set[str] = {
        constraint.name
        for constraint in users_table.constraints
        if isinstance(constraint.name, str)
    }
    session_constraints: set[str] = {
        constraint.name
        for constraint in sessions_table.constraints
        if isinstance(constraint.name, str)
    }
    session_indexes: set[str] = {
        index.name for index in sessions_table.indexes if isinstance(index.name, str)
    }

    assert {
        "pk_users",
        "uq_users_email",
        "ck_users_email_normalized",
        "ck_users_base_currency_iso_format",
    }.issubset(user_constraints)

    assert {
        "pk_user_sessions",
        "uq_user_sessions_token_hash",
        "fk_user_sessions_user_id_users",
        "ck_user_sessions_token_hash_sha256_len",
        "ck_user_sessions_csrf_token_min_len",
        "ck_user_sessions_expires_after_created",
    }.issubset(session_constraints)

    assert {
        "ix_user_sessions_user_id",
        "ix_user_sessions_expires_at",
    }.issubset(session_indexes)
