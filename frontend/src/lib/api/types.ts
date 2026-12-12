export type AppEnvironment = "development" | "test" | "production";

export interface ValidationErrorItem {
  readonly field: string;
  readonly message: string;
  readonly type: string;
}

export type ApiErrorDetails =
  readonly ValidationErrorItem[] | Readonly<Record<string, unknown>>;

export interface ApiErrorDetail {
  readonly code: string;
  readonly message: string;
  readonly details?: ApiErrorDetails;
}

export interface ApiErrorResponse {
  readonly error: ApiErrorDetail;
}

export interface HealthResponse {
  readonly status: "ok";
  readonly service: string;
  readonly environment: AppEnvironment;
}

export interface ReadinessResponse {
  readonly status: "ok";
  readonly service: string;
  readonly environment: AppEnvironment;
  readonly database: "ok";
}

export interface UserResponse {
  readonly id: string;
  readonly email: string;
  readonly display_name: string | null;
  readonly base_currency: string | null;
  readonly onboarding_completed: boolean;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface RegisterPayload {
  readonly email: string;
  readonly password: string;
  readonly display_name?: string | null;
}

export interface LoginPayload {
  readonly email: string;
  readonly password: string;
}

export interface UpdateProfilePayload {
  readonly display_name?: string | null;
  readonly base_currency?: string;
}

export type AccountType = "cash" | "bank" | "credit_card";

export interface AccountResponse {
  readonly id: string;
  readonly name: string;
  readonly account_type: AccountType;
  readonly currency: string;
  readonly balance: string;
  readonly is_archived: boolean;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface CreateAccountPayload {
  readonly name: string;
  readonly account_type: AccountType;
  readonly opening_balance?: string;
  readonly opening_balance_date?: string | null;
  readonly currency?: string | null;
}

export interface UpdateAccountPayload {
  readonly name?: string;
  readonly is_archived?: boolean;
}

export type CategoryKind = "income" | "expense";

export interface CategoryResponse {
  readonly id: string;
  readonly parent_id: string | null;
  readonly name: string;
  readonly kind: CategoryKind;
  readonly is_default: boolean;
  readonly is_archived: boolean;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface CreateCategoryPayload {
  readonly name: string;
  readonly kind: CategoryKind;
  readonly parent_id?: string | null;
}

export interface UpdateCategoryPayload {
  readonly name?: string;
  readonly parent_id?: string | null;
  readonly is_archived?: boolean;
}

export type TransactionType = "income" | "expense" | "transfer";

export interface TransactionSplitInput {
  readonly category_id: string;
  readonly amount: string;
  readonly memo?: string | null;
}

export interface TransactionSplitResponse {
  readonly id: string;
  readonly category_id: string;
  readonly category_name: string;
  readonly amount: string;
  readonly memo: string | null;
}

export interface TransactionPayload {
  readonly transaction_type: TransactionType;
  readonly transaction_date: string;
  readonly amount: string;
  readonly description: string;
  readonly notes?: string | null;
  readonly account_id: string;
  readonly destination_account_id?: string | null;
  readonly category_id?: string | null;
  readonly splits?: readonly TransactionSplitInput[] | null;
}

export interface TransactionResponse {
  readonly id: string;
  readonly transaction_type: TransactionType;
  readonly transaction_date: string;
  readonly amount: string;
  readonly currency: string;
  readonly description: string;
  readonly notes: string | null;
  readonly account_id: string;
  readonly account_name: string;
  readonly destination_account_id: string | null;
  readonly destination_account_name: string | null;
  readonly category_id: string | null;
  readonly category_name: string | null;
  readonly is_split: boolean;
  readonly splits: readonly TransactionSplitResponse[];
  readonly supersedes_entry_id: string | null;
  readonly created_at: string;
}

export interface TransactionListFilters {
  readonly date_from?: string;
  readonly date_to?: string;
  readonly account_id?: string;
  readonly category_id?: string;
  readonly transaction_type?: TransactionType;
  readonly limit?: number;
  readonly offset?: number;
}

export interface CategorySpendingItem {
  readonly category_id: string;
  readonly category_name: string;
  readonly parent_category_name: string | null;
  readonly amount: string;
}

export interface DashboardSummaryResponse {
  readonly month: string;
  readonly period_start: string;
  readonly period_end: string;
  readonly currency: string;
  readonly monthly_income: string;
  readonly monthly_expense: string;
  readonly net_cashflow: string;
  readonly total_balance: string;
  readonly accounts: readonly AccountResponse[];
  readonly expense_by_category: readonly CategorySpendingItem[];
  readonly recent_transactions: readonly TransactionResponse[];
}

export interface CsvExportFilters {
  readonly date_from?: string;
  readonly date_to?: string;
  readonly account_id?: string;
  readonly category_id?: string;
  readonly transaction_type?: TransactionType;
}
