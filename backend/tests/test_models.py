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


def test_financial_models_register_expected_tables_and_columns() -> None:
    tables: Mapping[str, Table] = Base.metadata.tables

    expected_tables: set[str] = {
        "accounts",
        "categories",
        "journal_entries",
        "journal_lines",
    }
    assert expected_tables.issubset(tables.keys())

    assert set(tables["accounts"].columns.keys()) == {
        "id",
        "user_id",
        "name",
        "account_type",
        "currency",
        "is_system",
        "is_archived",
        "created_at",
        "updated_at",
    }
    assert set(tables["categories"].columns.keys()) == {
        "id",
        "user_id",
        "parent_id",
        "name",
        "kind",
        "is_default",
        "is_archived",
        "created_at",
        "updated_at",
    }
    assert set(tables["journal_entries"].columns.keys()) == {
        "id",
        "user_id",
        "entry_type",
        "transaction_date",
        "description",
        "notes",
        "reverses_entry_id",
        "supersedes_entry_id",
        "created_at",
    }
    assert set(tables["journal_lines"].columns.keys()) == {
        "id",
        "entry_id",
        "account_id",
        "category_id",
        "currency",
        "amount",
        "memo",
        "line_order",
        "created_at",
    }


def test_financial_models_follow_naming_conventions() -> None:
    tables: Mapping[str, Table] = Base.metadata.tables

    account_constraints: set[str] = {
        c.name for c in tables["accounts"].constraints if isinstance(c.name, str)
    }
    account_indexes: set[str] = {
        i.name for i in tables["accounts"].indexes if isinstance(i.name, str)
    }
    assert {
        "pk_accounts",
        "fk_accounts_user_id_users",
        "ck_accounts_name_non_blank",
        "ck_accounts_currency_iso_format",
        "ck_accounts_type_matches_system_flag",
        "ck_accounts_system_account_not_archived",
    }.issubset(account_constraints)
    assert {
        "ix_accounts_user_id",
        "ix_accounts_user_id_is_system",
        "uq_accounts_user_system_type_currency",
    }.issubset(account_indexes)

    category_constraints: set[str] = {
        c.name for c in tables["categories"].constraints if isinstance(c.name, str)
    }
    category_indexes: set[str] = {
        i.name for i in tables["categories"].indexes if isinstance(i.name, str)
    }
    assert {
        "pk_categories",
        "fk_categories_user_id_users",
        "fk_categories_parent_id_categories",
        "ck_categories_name_non_blank",
        "ck_categories_kind_valid",
        "ck_categories_no_self_parent",
    }.issubset(category_constraints)
    assert {
        "ix_categories_user_id",
        "ix_categories_parent_id",
        "ix_categories_user_id_kind",
    }.issubset(category_indexes)

    entry_constraints: set[str] = {
        c.name for c in tables["journal_entries"].constraints if isinstance(c.name, str)
    }
    entry_indexes: set[str] = {
        i.name for i in tables["journal_entries"].indexes if isinstance(i.name, str)
    }
    assert {
        "pk_journal_entries",
        "fk_journal_entries_user_id_users",
        "fk_journal_entries_reverses_entry_id_journal_entries",
        "fk_journal_entries_supersedes_entry_id_journal_entries",
        "uq_journal_entries_reverses_entry_id",
        "ck_journal_entries_entry_type_valid",
        "ck_journal_entries_description_non_blank",
        "ck_journal_entries_reversal_link_matches_type",
        "ck_journal_entries_no_self_reversal",
        "ck_journal_entries_no_self_supersede",
        "ck_journal_entries_reversal_cannot_supersede",
    }.issubset(entry_constraints)
    assert {
        "ix_journal_entries_user_id",
        "ix_journal_entries_user_id_transaction_date",
        "ix_journal_entries_supersedes_entry_id",
    }.issubset(entry_indexes)

    line_constraints: set[str] = {
        c.name for c in tables["journal_lines"].constraints if isinstance(c.name, str)
    }
    line_indexes: set[str] = {
        i.name for i in tables["journal_lines"].indexes if isinstance(i.name, str)
    }
    assert {
        "pk_journal_lines",
        "fk_journal_lines_entry_id_journal_entries",
        "fk_journal_lines_account_id_accounts",
        "fk_journal_lines_category_id_categories",
        "ck_journal_lines_currency_iso_format",
        "ck_journal_lines_amount_nonzero",
        "ck_journal_lines_memo_non_blank",
        "ck_journal_lines_line_order_non_negative",
    }.issubset(line_constraints)
    assert {
        "ix_journal_lines_entry_id",
        "ix_journal_lines_account_id",
        "ix_journal_lines_category_id",
        "ix_journal_lines_account_id_currency",
    }.issubset(line_indexes)


def test_budget_model_registers_expected_schema_and_constraints() -> None:
    tables: Mapping[str, Table] = Base.metadata.tables

    assert "budgets" in tables
    budgets_table: Table = tables["budgets"]

    assert set(budgets_table.columns.keys()) == {
        "id",
        "user_id",
        "category_id",
        "month",
        "currency",
        "amount",
        "created_at",
        "updated_at",
    }

    budget_constraints: set[str] = {
        c.name for c in budgets_table.constraints if isinstance(c.name, str)
    }
    budget_indexes: set[str] = {
        i.name for i in budgets_table.indexes if isinstance(i.name, str)
    }

    assert {
        "pk_budgets",
        "fk_budgets_user_id_users",
        "fk_budgets_category_id_categories",
        "uq_budgets_user_category_month",
        "ck_budgets_month_iso_format",
        "ck_budgets_currency_iso_format",
        "ck_budgets_amount_positive",
    }.issubset(budget_constraints)
    assert {
        "ix_budgets_user_id",
        "ix_budgets_category_id",
        "ix_budgets_user_id_month",
    }.issubset(budget_indexes)


def test_recurring_models_register_expected_schema_and_constraints() -> None:
    tables: Mapping[str, Table] = Base.metadata.tables

    assert "recurring_rules" in tables
    assert "recurring_occurrences" in tables

    rules_table: Table = tables["recurring_rules"]
    occurrences_table: Table = tables["recurring_occurrences"]

    assert set(rules_table.columns.keys()) == {
        "id",
        "user_id",
        "transaction_type",
        "amount",
        "currency",
        "description",
        "notes",
        "account_id",
        "destination_account_id",
        "category_id",
        "frequency",
        "interval",
        "start_date",
        "end_date",
        "next_run_date",
        "is_active",
        "created_at",
        "updated_at",
    }
    assert set(occurrences_table.columns.keys()) == {
        "id",
        "rule_id",
        "user_id",
        "scheduled_date",
        "status",
        "journal_entry_id",
        "created_at",
    }

    rule_constraints: set[str] = {
        c.name for c in rules_table.constraints if isinstance(c.name, str)
    }
    rule_indexes: set[str] = {
        i.name for i in rules_table.indexes if isinstance(i.name, str)
    }
    assert {
        "pk_recurring_rules",
        "fk_recurring_rules_user_id_users",
        "fk_recurring_rules_account_id_accounts",
        "fk_recurring_rules_destination_account_id_accounts",
        "fk_recurring_rules_category_id_categories",
        "ck_recurring_rules_transaction_type_valid",
        "ck_recurring_rules_amount_positive",
        "ck_recurring_rules_currency_iso_format",
        "ck_recurring_rules_description_non_blank",
        "ck_recurring_rules_fields_match_transaction_type",
        "ck_recurring_rules_frequency_valid",
        "ck_recurring_rules_interval_valid",
        "ck_recurring_rules_end_date_after_start",
        "ck_recurring_rules_next_run_after_start",
    }.issubset(rule_constraints)
    assert {
        "ix_recurring_rules_user_id",
        "ix_recurring_rules_account_id",
        "ix_recurring_rules_destination_account_id",
        "ix_recurring_rules_category_id",
        "ix_recurring_rules_user_id_is_active_next_run",
    }.issubset(rule_indexes)

    occ_constraints: set[str] = {
        c.name for c in occurrences_table.constraints if isinstance(c.name, str)
    }
    occ_indexes: set[str] = {
        i.name for i in occurrences_table.indexes if isinstance(i.name, str)
    }
    assert {
        "pk_recurring_occurrences",
        "fk_recurring_occurrences_rule_id_recurring_rules",
        "fk_recurring_occurrences_user_id_users",
        "fk_recurring_occurrences_journal_entry_id_journal_entries",
        "uq_recurring_occurrences_rule_scheduled_date",
        "ck_recurring_occurrences_status_valid",
        "ck_recurring_occurrences_entry_link_matches_status",
    }.issubset(occ_constraints)
    assert {
        "ix_recurring_occurrences_rule_id",
        "ix_recurring_occurrences_user_id",
        "ix_recurring_occurrences_journal_entry_id",
    }.issubset(occ_indexes)


def test_savings_goal_models_register_expected_schema_and_constraints() -> None:
    tables: Mapping[str, Table] = Base.metadata.tables

    assert "savings_goals" in tables
    assert "savings_goal_contributions" in tables

    goals_table: Table = tables["savings_goals"]
    contributions_table: Table = tables["savings_goal_contributions"]

    assert set(goals_table.columns.keys()) == {
        "id",
        "user_id",
        "linked_account_id",
        "name",
        "target_amount",
        "currency",
        "target_date",
        "notes",
        "is_archived",
        "created_at",
        "updated_at",
    }
    assert set(contributions_table.columns.keys()) == {
        "id",
        "goal_id",
        "user_id",
        "contribution_date",
        "amount",
        "currency",
        "note",
        "created_at",
    }

    goal_constraints: set[str] = {
        c.name for c in goals_table.constraints if isinstance(c.name, str)
    }
    goal_indexes: set[str] = {
        i.name for i in goals_table.indexes if isinstance(i.name, str)
    }
    assert {
        "pk_savings_goals",
        "fk_savings_goals_user_id_users",
        "fk_savings_goals_linked_account_id_accounts",
        "ck_savings_goals_name_non_blank",
        "ck_savings_goals_target_amount_positive",
        "ck_savings_goals_currency_iso_format",
    }.issubset(goal_constraints)
    assert {
        "ix_savings_goals_user_id",
        "ix_savings_goals_linked_account_id",
        "ix_savings_goals_user_id_is_archived",
    }.issubset(goal_indexes)

    contrib_constraints: set[str] = {
        c.name for c in contributions_table.constraints if isinstance(c.name, str)
    }
    contrib_indexes: set[str] = {
        i.name for i in contributions_table.indexes if isinstance(i.name, str)
    }
    assert {
        "pk_savings_goal_contributions",
        "fk_savings_goal_contributions_goal_id_savings_goals",
        "fk_savings_goal_contributions_user_id_users",
        "ck_savings_goal_contributions_amount_nonzero",
        "ck_savings_goal_contributions_currency_iso_format",
        "ck_savings_goal_contributions_note_non_blank",
    }.issubset(contrib_constraints)
    assert {
        "ix_savings_goal_contributions_goal_id",
        "ix_savings_goal_contributions_user_id",
        "ix_savings_goal_contributions_goal_id_date",
    }.issubset(contrib_indexes)
