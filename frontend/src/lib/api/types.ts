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

export interface TransactionAttachmentResponse {
  readonly id: string;
  readonly transaction_id: string;
  readonly original_filename: string;
  readonly content_type: string;
  readonly size_bytes: number;
  readonly sha256_hex: string;
  readonly created_at: string;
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
  readonly attachments: readonly TransactionAttachmentResponse[];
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

export type BudgetStatus = "on_track" | "warning" | "over_budget";

export interface BudgetItemResponse {
  readonly id: string;
  readonly category_id: string;
  readonly category_name: string;
  readonly parent_category_id: string | null;
  readonly parent_category_name: string | null;
  readonly is_parent_category: boolean;
  readonly category_is_archived: boolean;
  readonly month: string;
  readonly currency: string;
  readonly limit_amount: string;
  readonly spent_amount: string;
  readonly remaining_amount: string;
  readonly percent_used: string;
  readonly status: BudgetStatus;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface MonthlyBudgetsResponse {
  readonly month: string;
  readonly period_start: string;
  readonly period_end: string;
  readonly currency: string;
  readonly total_budgeted: string;
  readonly total_spent: string;
  readonly total_remaining: string;
  readonly percent_used: string;
  readonly over_budget_count: number;
  readonly budgets: readonly BudgetItemResponse[];
}

export interface CreateBudgetPayload {
  readonly category_id: string;
  readonly month: string;
  readonly amount: string;
}

export interface UpdateBudgetPayload {
  readonly amount: string;
}

export interface CopyPreviousBudgetsPayload {
  readonly target_month: string;
}

export interface CopyPreviousBudgetsResponse {
  readonly source_month: string;
  readonly target_month: string;
  readonly created_count: number;
  readonly skipped_count: number;
}

export type GoalStatus = "in_progress" | "completed";

export interface GoalContributionResponse {
  readonly id: string;
  readonly goal_id: string;
  readonly contribution_date: string;
  readonly amount: string;
  readonly currency: string;
  readonly note: string | null;
  readonly created_at: string;
}

export interface SavingsGoalResponse {
  readonly id: string;
  readonly name: string;
  readonly target_amount: string;
  readonly current_amount: string;
  readonly remaining_amount: string;
  readonly percent_complete: string;
  readonly status: GoalStatus;
  readonly currency: string;
  readonly target_date: string | null;
  readonly linked_account_id: string | null;
  readonly linked_account_name: string | null;
  readonly notes: string | null;
  readonly is_archived: boolean;
  readonly contributions_count: number;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface SavingsGoalDetailResponse extends SavingsGoalResponse {
  readonly contributions: readonly GoalContributionResponse[];
}

export interface SavingsGoalListResponse {
  readonly currency: string;
  readonly total_target: string;
  readonly total_saved: string;
  readonly total_remaining: string;
  readonly percent_complete: string;
  readonly active_count: number;
  readonly completed_count: number;
  readonly goals: readonly SavingsGoalResponse[];
}

export interface CreateGoalPayload {
  readonly name: string;
  readonly target_amount: string;
  readonly target_date?: string | null;
  readonly linked_account_id?: string | null;
  readonly notes?: string | null;
}

export interface UpdateGoalPayload {
  readonly name?: string;
  readonly target_amount?: string;
  readonly target_date?: string | null;
  readonly linked_account_id?: string | null;
  readonly notes?: string | null;
  readonly is_archived?: boolean;
}

export interface CreateGoalContributionPayload {
  readonly amount: string;
  readonly contribution_date?: string | null;
  readonly note?: string | null;
}

export interface CategorySpendingItem {
  readonly category_id: string;
  readonly category_name: string;
  readonly parent_category_name: string | null;
  readonly amount: string;
}

export interface DashboardBudgetSummary {
  readonly total_budgeted: string;
  readonly total_spent: string;
  readonly total_remaining: string;
  readonly percent_used: string;
  readonly over_budget_count: number;
  readonly items: readonly BudgetItemResponse[];
}

export interface DashboardGoalsSummary {
  readonly total_target: string;
  readonly total_saved: string;
  readonly total_remaining: string;
  readonly percent_complete: string;
  readonly active_count: number;
  readonly completed_count: number;
  readonly items: readonly SavingsGoalResponse[];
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
  readonly budget_summary: DashboardBudgetSummary;
  readonly goals_summary: DashboardGoalsSummary;
  readonly due_recurring_count: number;
}

export interface CsvExportFilters {
  readonly date_from?: string;
  readonly date_to?: string;
  readonly account_id?: string;
  readonly category_id?: string;
  readonly transaction_type?: TransactionType;
}

export type RecurrenceFrequency = "daily" | "weekly" | "monthly" | "yearly";

export type RecurringOccurrenceStatus = "posted" | "skipped";

export interface RecurringRuleResponse {
  readonly id: string;
  readonly transaction_type: TransactionType;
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
  readonly frequency: RecurrenceFrequency;
  readonly interval: number;
  readonly start_date: string;
  readonly end_date: string | null;
  readonly next_run_date: string | null;
  readonly is_active: boolean;
  readonly is_due: boolean;
  readonly occurrences_count: number;
  readonly last_occurrence_date: string | null;
  readonly last_occurrence_status: RecurringOccurrenceStatus | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface RecurringRuleListResponse {
  readonly as_of_date: string;
  readonly due_count: number;
  readonly rules: readonly RecurringRuleResponse[];
}

export interface CreateRecurringRulePayload {
  readonly transaction_type: TransactionType;
  readonly amount: string;
  readonly description: string;
  readonly notes?: string | null;
  readonly account_id: string;
  readonly destination_account_id?: string | null;
  readonly category_id?: string | null;
  readonly frequency: RecurrenceFrequency;
  readonly interval?: number;
  readonly start_date: string;
  readonly end_date?: string | null;
}

export interface UpdateRecurringRulePayload {
  readonly amount?: string;
  readonly description?: string;
  readonly notes?: string | null;
  readonly account_id?: string;
  readonly destination_account_id?: string | null;
  readonly category_id?: string | null;
  readonly frequency?: RecurrenceFrequency;
  readonly interval?: number;
  readonly end_date?: string | null;
  readonly next_run_date?: string | null;
  readonly is_active?: boolean;
}

export interface ProcessDuePayload {
  readonly as_of_date?: string | null;
}

export interface PostNextOccurrenceResponse {
  readonly rule: RecurringRuleResponse;
  readonly transaction: TransactionResponse;
}

export interface RecurringProcessFailure {
  readonly rule_id: string;
  readonly description: string;
  readonly scheduled_date: string;
  readonly code: string;
  readonly message: string;
}

export interface ProcessDueResponse {
  readonly as_of_date: string;
  readonly posted_count: number;
  readonly skipped_existing_count: number;
  readonly has_more: boolean;
  readonly transactions: readonly TransactionResponse[];
  readonly failed_rules: readonly RecurringProcessFailure[];
}

export type CsvAmountMode = "signed" | "debit_credit" | "type_column";

export type CsvDateFormat =
  "YYYY-MM-DD" | "DD/MM/YYYY" | "MM/DD/YYYY" | "DD.MM.YYYY" | "DD-MM-YYYY";

export type CsvDecimalSeparator = "." | ",";

export type CsvPreviewRowStatus = "ready" | "duplicate" | "skipped" | "error";

export interface CsvColumnMapping {
  readonly date_column: string;
  readonly description_column: string;
  readonly amount_mode: CsvAmountMode;
  readonly amount_column?: string | null;
  readonly debit_column?: string | null;
  readonly credit_column?: string | null;
  readonly type_column?: string | null;
  readonly category_column?: string | null;
  readonly notes_column?: string | null;
  readonly invert_sign?: boolean;
}

export interface CsvImportOptions {
  readonly account_id?: string | null;
  readonly delimiter?: string | null;
  readonly date_format?: CsvDateFormat | null;
  readonly decimal_separator?: CsvDecimalSeparator;
  readonly mapping?: CsvColumnMapping | null;
  readonly default_expense_category_id?: string | null;
  readonly default_income_category_id?: string | null;
}

export interface CsvPreviewRow {
  readonly row_number: number;
  readonly status: CsvPreviewRowStatus;
  readonly selected: boolean;
  readonly transaction_type: TransactionType | null;
  readonly transaction_date: string | null;
  readonly amount: string | null;
  readonly description: string | null;
  readonly notes: string | null;
  readonly raw_category: string | null;
  readonly category_id: string | null;
  readonly category_name: string | null;
  readonly is_in_file_duplicate: boolean;
  readonly errors: readonly string[];
  readonly warnings: readonly string[];
}

export interface CsvPreviewSummary {
  readonly total_rows: number;
  readonly ready_count: number;
  readonly duplicate_count: number;
  readonly skipped_count: number;
  readonly error_count: number;
  readonly in_file_duplicate_count: number;
}

export interface CsvPreviewResponse {
  readonly filename: string;
  readonly detected_delimiter: string;
  readonly detected_date_format: CsvDateFormat;
  readonly decimal_separator: CsvDecimalSeparator;
  readonly headers: readonly string[];
  readonly sample_rows: readonly (readonly string[])[];
  readonly suggested_mapping: CsvColumnMapping | null;
  readonly applied_mapping: CsvColumnMapping | null;
  readonly account_id: string | null;
  readonly currency: string;
  readonly summary: CsvPreviewSummary;
  readonly rows: readonly CsvPreviewRow[];
}

export interface CsvCommitRowInput {
  readonly row_number: number;
  readonly transaction_type: Exclude<TransactionType, "transfer">;
  readonly transaction_date: string;
  readonly amount: string;
  readonly description: string;
  readonly notes?: string | null;
  readonly category_id: string;
}

export interface CsvCommitPayload {
  readonly account_id: string;
  readonly skip_duplicates?: boolean;
  readonly rows: readonly CsvCommitRowInput[];
}

export interface CsvCommitResponse {
  readonly account_id: string;
  readonly currency: string;
  readonly imported_count: number;
  readonly skipped_duplicate_count: number;
  readonly transactions: readonly TransactionResponse[];
}
