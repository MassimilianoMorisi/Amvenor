# ADR-0001: MVP Scope & Single-Currency Constraint

- **Status:** Accepted
- **Date:** 2026-12-02

## Decision

Limit the MVP to single-currency personal finance management: accounts (cash, bank, credit card) with opening balances, manual transactions (income, expenses, transfers), two-level default and custom categories, ledger-derived balances, a basic monthly dashboard, and CSV + JSON data export.

Each user selects one base currency at onboarding, editable only while no financial records exist. Every account and ledger entry still stores its currency code. Opening balances and transfers are excluded from monthly income and expense totals.

## Rationale

Delivers a usable, financially accurate core product quickly while keeping the database schema ready for multi-currency support in Phase 11 without a breaking migration.

## Deferred

Multi-currency exchange rates and conversions, credit card billing cycles and limits, split transactions, attachments, CSV import, budgets, recurring transactions, and savings goals.
