/**
 * The first number that a pattern gives, to show what it means: {category}-### becomes 1102-001.
 * The server checks patterns and writes the real numbers.
 */
export function example(pattern: string, category = "1102"): string {
  return pattern
    .replace("{category}", category)
    .replace(/#+/, (digits) => "1".padStart(digits.length, "0"));
}
