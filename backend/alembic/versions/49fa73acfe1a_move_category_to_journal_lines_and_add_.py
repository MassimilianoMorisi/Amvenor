"""move category to journal lines and add split fields

Revision ID: 49fa73acfe1a
Revises: a11c79357530
Create Date: 2026-12-12 16:43:43.129988

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "49fa73acfe1a"
down_revision: str | Sequence[str] | None = "a11c79357530"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("journal_lines", sa.Column("category_id", sa.Uuid(), nullable=True))
    op.add_column(
        "journal_lines",
        sa.Column("memo", sa.String(length=200), nullable=True),
    )
    op.add_column(
        "journal_lines",
        sa.Column(
            "line_order",
            sa.SmallInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )

    # Backfill category_id and line_order onto system income/expense lines
    op.execute(
        """
        UPDATE journal_lines AS jl
        SET category_id = je.category_id,
            line_order = 1
        FROM journal_entries AS je,
             accounts AS a
        WHERE jl.entry_id = je.id
          AND jl.account_id = a.id
          AND je.category_id IS NOT NULL
          AND a.is_system = true
          AND a.account_type IN ('income', 'expense')
        """,
    )
    # Normalize line_order = 1 on equity counter-lines and transfer destinations
    op.execute(
        """
        UPDATE journal_lines AS jl
        SET line_order = 1
        FROM accounts AS a
        WHERE jl.account_id = a.id
          AND a.is_system = true
          AND a.account_type = 'equity'
        """,
    )
    op.execute(
        """
        UPDATE journal_lines AS jl
        SET line_order = 1
        FROM journal_entries AS je
        WHERE jl.entry_id = je.id
          AND je.entry_type = 'transfer'
          AND jl.amount > 0
        """,
    )
    # Flush deferred FK trigger events queued by the backfill UPDATEs before ALTER TABLE
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")

    op.create_index(
        op.f("ix_journal_lines_category_id"),
        "journal_lines",
        ["category_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_journal_lines_category_id_categories"),
        "journal_lines",
        "categories",
        ["category_id"],
        ["id"],
        initially="DEFERRED",
        deferrable=True,
    )
    op.create_check_constraint(
        op.f("ck_journal_lines_memo_non_blank"),
        "journal_lines",
        "memo IS NULL OR length(btrim(memo)) > 0",
    )
    op.create_check_constraint(
        op.f("ck_journal_lines_line_order_non_negative"),
        "journal_lines",
        "line_order >= 0",
    )

    op.drop_constraint(
        op.f("ck_journal_entries_category_matches_entry_type"),
        "journal_entries",
        type_="check",
    )
    op.drop_constraint(
        op.f("fk_journal_entries_category_id_categories"),
        "journal_entries",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_journal_entries_category_id"), table_name="journal_entries")
    op.drop_column("journal_entries", "category_id")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column("journal_entries", sa.Column("category_id", sa.Uuid(), nullable=True))

    op.execute(
        """
        UPDATE journal_entries AS je
        SET category_id = sub.category_id
        FROM (
            SELECT DISTINCT ON (jl.entry_id)
                jl.entry_id,
                jl.category_id
            FROM journal_lines AS jl
            WHERE jl.category_id IS NOT NULL
            ORDER BY jl.entry_id, jl.line_order ASC, jl.id ASC
        ) AS sub
        WHERE je.id = sub.entry_id
        """,
    )
    # Flush deferred FK trigger events queued by the backfill UPDATE before ALTER TABLE
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")

    op.create_index(
        op.f("ix_journal_entries_category_id"),
        "journal_entries",
        ["category_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_journal_entries_category_id_categories"),
        "journal_entries",
        "categories",
        ["category_id"],
        ["id"],
        initially="DEFERRED",
        deferrable=True,
    )
    op.create_check_constraint(
        op.f("ck_journal_entries_category_matches_entry_type"),
        "journal_entries",
        "(entry_type IN ('income', 'expense') AND category_id IS NOT NULL) "
        "OR (entry_type IN ('opening_balance', 'transfer') "
        "AND category_id IS NULL) OR (entry_type = 'reversal')",
    )

    op.drop_constraint(
        op.f("ck_journal_lines_line_order_non_negative"),
        "journal_lines",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_journal_lines_memo_non_blank"),
        "journal_lines",
        type_="check",
    )
    op.drop_constraint(
        op.f("fk_journal_lines_category_id_categories"),
        "journal_lines",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_journal_lines_category_id"), table_name="journal_lines")
    op.drop_column("journal_lines", "line_order")
    op.drop_column("journal_lines", "memo")
    op.drop_column("journal_lines", "category_id")
