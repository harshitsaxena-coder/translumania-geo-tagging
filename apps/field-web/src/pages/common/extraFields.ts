/**
 * Admin-defined extra questions on the field forms (E12-15). The questions come from the server;
 * the last copy is kept on the phone (no personal data in it) so the forms still show them
 * offline. Answers are saved in the form's draft and checked again by the server.
 */
import { unwrap, type components, type GeoApi } from "@geo/api-client";
import { useEffect, useState } from "react";

export type ExtraField = components["schemas"]["ExtraField"];
export type Answer = string | number | boolean;
export type Answers = Record<string, Answer>;
type Form = "registration" | "verification";

const cacheKey = (form: Form) => `geo.extraFields.${form}`;

function cached(form: Form): ExtraField[] {
  try {
    const raw = localStorage.getItem(cacheKey(form));
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? (parsed as ExtraField[]) : [];
  } catch {
    return [];
  }
}

/** The active questions for this form (cached copy while offline). */
export function useExtraFields(geo: GeoApi, form: Form): ExtraField[] {
  const [fields, setFields] = useState<ExtraField[]>(() => cached(form));
  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const fresh = unwrap(
          await geo.api.GET("/api/v1/settings/extra-fields", {
            params: { query: { form } },
            signal: controller.signal,
          }),
        );
        setFields(fresh);
        try {
          localStorage.setItem(cacheKey(form), JSON.stringify(fresh));
        } catch {
          // Storage full or blocked: the questions still show this time.
        }
      } catch {
        // Offline or server busy: keep the cached questions.
      }
    })();
    return () => {
      controller.abort();
    };
  }, [geo, form]);
  return fields;
}

const answered = (value: Answer | undefined): value is Answer =>
  value !== undefined && value !== "" && !(typeof value === "string" && !value.trim());

/** What still needs an answer or a fix (empty = ready). */
export function extraProblems(fields: ExtraField[], answers: Answers = {}): string[] {
  const problems: string[] = [];
  for (const field of fields) {
    const value = answers[field.key];
    if (!answered(value)) {
      if (field.required) problems.push(`Answer "${field.label}".`);
      continue;
    }
    if (field.type === "number" && typeof value === "number") {
      const { min, max } = field;
      if ((min != null && value < min) || (max != null && value > max))
        problems.push(`"${field.label}" should be between ${min ?? "…"} and ${max ?? "…"}.`);
    }
  }
  return problems;
}

/** The answers to send: only the questions on this form, empty ones left out. */
export function cleanAnswers(fields: ExtraField[], answers: Answers = {}): Record<string, Answer> {
  const out: Record<string, Answer> = {};
  for (const field of fields) {
    const value = answers[field.key];
    if (answered(value)) out[field.key] = typeof value === "string" ? value.trim() : value;
  }
  return out;
}
