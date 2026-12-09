import uuid
from dataclasses import dataclass
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.models.category import Category, CategoryKind


@dataclass(frozen=True)
class DefaultCategorySpec:
    name: str
    kind: CategoryKind
    subcategories: tuple[str, ...] = ()


DEFAULT_CATEGORIES: Final[tuple[DefaultCategorySpec, ...]] = (
    # Income
    DefaultCategorySpec(
        name="Salary",
        kind=CategoryKind.INCOME,
        subcategories=("Base Pay", "Bonus"),
    ),
    DefaultCategorySpec(
        name="Freelance & Business",
        kind=CategoryKind.INCOME,
    ),
    DefaultCategorySpec(
        name="Investments",
        kind=CategoryKind.INCOME,
        subcategories=("Dividends", "Interest"),
    ),
    DefaultCategorySpec(
        name="Other Income",
        kind=CategoryKind.INCOME,
        subcategories=("Gifts", "Refunds"),
    ),
    # Expense
    DefaultCategorySpec(
        name="Housing",
        kind=CategoryKind.EXPENSE,
        subcategories=("Rent & Mortgage", "Utilities", "Maintenance"),
    ),
    DefaultCategorySpec(
        name="Food & Dining",
        kind=CategoryKind.EXPENSE,
        subcategories=("Groceries", "Restaurants", "Coffee & Snacks"),
    ),
    DefaultCategorySpec(
        name="Transportation",
        kind=CategoryKind.EXPENSE,
        subcategories=("Public Transit", "Fuel", "Parking & Tolls"),
    ),
    DefaultCategorySpec(
        name="Shopping",
        kind=CategoryKind.EXPENSE,
        subcategories=("Clothing", "Electronics", "Home Goods"),
    ),
    DefaultCategorySpec(
        name="Health & Wellness",
        kind=CategoryKind.EXPENSE,
        subcategories=("Medical", "Pharmacy", "Fitness"),
    ),
    DefaultCategorySpec(
        name="Entertainment",
        kind=CategoryKind.EXPENSE,
        subcategories=("Subscriptions", "Movies & Events", "Hobbies"),
    ),
    DefaultCategorySpec(
        name="Education",
        kind=CategoryKind.EXPENSE,
        subcategories=("Tuition & Courses", "Books & Supplies"),
    ),
    DefaultCategorySpec(
        name="Personal & Travel",
        kind=CategoryKind.EXPENSE,
        subcategories=("Travel", "Personal Care"),
    ),
    DefaultCategorySpec(
        name="Fees & Taxes",
        kind=CategoryKind.EXPENSE,
        subcategories=("Bank Fees", "Taxes"),
    ),
    DefaultCategorySpec(
        name="Other Expense",
        kind=CategoryKind.EXPENSE,
    ),
)


def seed_default_categories(db: Session, *, user_id: uuid.UUID) -> list[Category]:
    """Populate the initial two-level category tree for a newly registered user."""
    existing_stmt: Select[uuid.UUID] = (
        select(Category.id).where(Category.user_id == user_id).limit(1)
    )
    if db.scalar(existing_stmt) is not None:
        return []

    parents: list[Category] = []
    parent_specs: list[tuple[Category, DefaultCategorySpec]] = []

    for spec in DEFAULT_CATEGORIES:
        parent: Category = Category(
            user_id=user_id,
            parent_id=None,
            name=spec.name,
            kind=spec.kind,
            is_default=True,
        )
        parents.append(parent)
        parent_specs.append((parent, spec))

    db.add_all(parents)
    db.flush()

    children: list[Category] = []
    for parent, spec in parent_specs:
        for child_name in spec.subcategories:
            children.append(
                Category(
                    user_id=user_id,
                    parent_id=parent.id,
                    name=child_name,
                    kind=spec.kind,
                    is_default=True,
                ),
            )

    if children:
        db.add_all(children)
        db.flush()

    return [*parents, *children]
