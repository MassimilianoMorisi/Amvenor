const ZERO_DECIMAL_CURRENCIES: ReadonlySet<string> = new Set(["JPY", "KRW"]);
const DECIMAL_INPUT_PATTERN = /^(-)?(\d+)(?:\.(\d+))?$/;

export function getCurrencyScale(currency: string): number {
  return ZERO_DECIMAL_CURRENCIES.has(currency) ? 0 : 2;
}

export function getAmountPlaceholder(currency: string): string {
  return getCurrencyScale(currency) === 0 ? "0" : "0.00";
}

export function parseMoneyToMinorUnits(
  amount: string,
  currency: string,
): bigint | null {
  const trimmed: string = amount.trim();
  if (!trimmed) {
    return null;
  }

  const match: RegExpExecArray | null = DECIMAL_INPUT_PATTERN.exec(trimmed);
  if (match === null) {
    return null;
  }

  const isNegative: boolean = match[1] === "-";
  const integerPart: string = match[2] ?? "0";
  const fractionPart: string = match[3] ?? "";
  const scale: number = getCurrencyScale(currency);

  if (fractionPart.length > scale) {
    return null;
  }

  const paddedFraction: string = fractionPart.padEnd(scale, "0");
  const magnitude: bigint = BigInt(`${integerPart}${paddedFraction}`);
  return isNegative && magnitude !== BigInt(0) ? -magnitude : magnitude;
}

export function formatMinorUnits(minorUnits: bigint, currency: string): string {
  const scale: number = getCurrencyScale(currency);
  const isNegative: boolean = minorUnits < BigInt(0);
  const absUnits: bigint = isNegative ? -minorUnits : minorUnits;
  const digits: string = absUnits.toString();

  if (scale === 0) {
    return `${isNegative ? "-" : ""}${digits}`;
  }

  const padded: string = digits.padStart(scale + 1, "0");
  const splitIndex: number = padded.length - scale;
  const integerPart: string = padded.slice(0, splitIndex);
  const fractionPart: string = padded.slice(splitIndex);
  return `${isNegative ? "-" : ""}${integerPart}.${fractionPart}`;
}

export function isNegativeAmount(amount: string): boolean {
  return amount.trim().startsWith("-");
}

export function isZeroAmount(amount: string): boolean {
  const trimmed: string = amount.trim();
  const unsigned: string = trimmed.startsWith("-") ? trimmed.slice(1) : trimmed;
  return /^0+(?:\.0+)?$/.test(unsigned);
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

export function getCurrentIsoMonth(): string {
  const now: Date = new Date();
  const year: number = now.getFullYear();
  const month: string = String(now.getMonth() + 1).padStart(2, "0");
  return `${year}-${month}`;
}

export function shiftIsoMonth(isoMonth: string, deltaMonths: number): string {
  const parts: string[] = isoMonth.split("-");
  const year: number = Number(parts[0]);
  const month: number = Number(parts[1]);
  if (!Number.isInteger(year) || !Number.isInteger(month)) {
    return getCurrentIsoMonth();
  }

  const shifted: Date = new Date(Date.UTC(year, month - 1 + deltaMonths, 1));
  const nextYear: number = shifted.getUTCFullYear();
  const nextMonth: string = String(shifted.getUTCMonth() + 1).padStart(2, "0");
  return `${nextYear}-${nextMonth}`;
}

export function formatMonthLabel(isoMonth: string): string {
  const parts: string[] = isoMonth.split("-");
  const year: number = Number(parts[0]);
  const month: number = Number(parts[1]);
  if (!Number.isInteger(year) || !Number.isInteger(month)) {
    return isoMonth;
  }

  const utcDate: Date = new Date(Date.UTC(year, month - 1, 1));
  return new Intl.DateTimeFormat("en-US", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(utcDate);
}
