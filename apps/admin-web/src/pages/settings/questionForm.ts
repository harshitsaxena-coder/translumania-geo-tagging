import type { components } from "@geo/api-client";

type ExtraField = components["schemas"]["ExtraField"];

export const MAX_QUESTIONS = 15;

export const TYPE_OPTIONS = [
  { value: "text", label: "Text" },
  { value: "number", label: "Number" },
  { value: "yes_no", label: "Yes / no" },
  { value: "choice", label: "Choice from a list" },
];

export const WHERE_OPTIONS = [
  { value: "both", label: "Registration and verification" },
  { value: "registration", label: "Registration only" },
  { value: "verification", label: "Verification only" },
];

/** A new question's stable key (answers are stored under it; never reused). */
export const newKey = () => `q${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`;

/** Sends only what each type uses, so changing a question's type never leaves stale settings. */
export function prepareExtraFields(values: Record<string, unknown>): Record<string, unknown> {
  const section = values.extra_fields as { fields?: Partial<ExtraField>[] } | undefined;
  const fields = (section?.fields ?? []).map((f) => ({
    key: f.key,
    label: f.label,
    type: f.type,
    where: f.where,
    required: Boolean(f.required),
    active: f.active ?? true,
    options: f.type === "choice" ? (f.options ?? []) : [],
    min: f.type === "number" ? (f.min ?? null) : null,
    max: f.type === "number" ? (f.max ?? null) : null,
  }));
  return { extra_fields: { fields } };
}
