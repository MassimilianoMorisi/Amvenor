const ZERO_DECIMAL_CURRENCIES: ReadonlySet<string> = new Set(["JPY", "KRW"]);

export function getCurrencyScale(currency: string): number {
  return ZERO_DECIMAL_CURRENCIES.has(currency) ? 0 : 2;
}

export function getAmountPlaceholder(currency: string): string {
  return getCurrencyScale(currency) === 0 ? "0" : "0.00";
}

export function isNegativeAmount(amount: string): boolean {
  return amount.trim().startsWith("-");
}

export function formatMoneyDisplay(amount: string, currency: string): string {
  const trimmed: string = amount.trim();
  const isNegative: boolean = trimmed.startsWith("-");
  const unsigned: string = isNegative ? trimmed.slice(1) : trimmed;
  const parts: string[] = unsigned.split(".");
  const integerPart: string = parts[0] ?? "0";
  const fractionPart: string | undefined = parts[1];

  const groupedInteger: string = integerPart.replace(
    /\B(?=(\d{3})+(?!\d))/g,
    ",",
  );
  const formattedNumber: string =
    fractionPart !== undefined
      ? `${groupedInteger}.${fractionPart}`
      : groupedInteger;

  return `${isNegative ? "-" : ""}${formattedNumber} ${currency}`;
}

export function getTodayIsoDate(): string {
  const now: Date = new Date();
  const year: number = now.getFullYear();
  const month: string = String(now.getMonth() + 1).padStart(2, "0");
  const day: string = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}
