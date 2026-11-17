/** What people type for the printed code: "TG-0123", "tg 123" or just "123" (as the API). */
export const CODE_INPUT = /^\s*(?:TG)?[\s-]*0*(\d{1,7})\s*$/i;

/** "tg 12" → "TG-0012"; null when it isn't a tag code. */
export function canonicalCode(text: string): string | null {
  const match = CODE_INPUT.exec(text);
  if (!match?.[1]) return null;
  return `TG-${match[1].padStart(4, "0")}`;
}
