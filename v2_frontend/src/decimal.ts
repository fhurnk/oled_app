// Preserve partial edits such as "0,00" until validation.
export function decimalValue(raw: string): number {
  const value = raw.trim().replace(",", ".");
  return /^[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(value)
    ? Number(value) : NaN;
}
