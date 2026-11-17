import type { Answer, Answers, ExtraField } from "./extraFields";

/** The questions as form inputs. */
export function ExtraQuestions({
  fields,
  answers = {},
  onChange,
}: {
  fields: ExtraField[];
  answers?: Answers;
  onChange: (answers: Answers) => void;
}) {
  if (fields.length === 0) return null;
  const set = (key: string, value: Answer) => {
    onChange({ ...answers, [key]: value });
  };
  return (
    <div className="extra-questions">
      {fields.map((field) => {
        const value = answers[field.key];
        const label = `${field.label}${field.required ? "" : " (optional)"}`;
        if (field.type === "yes_no")
          return (
            <fieldset key={field.key} className="field choices">
              <legend>{label}</legend>
              {[true, false].map((option) => (
                <label
                  key={String(option)}
                  className={`choice ${value === option ? "choice-on" : ""}`}
                >
                  <input
                    type="radio"
                    name={`extra-${field.key}`}
                    checked={value === option}
                    onChange={() => {
                      set(field.key, option);
                    }}
                  />
                  {option ? "Yes" : "No"}
                </label>
              ))}
            </fieldset>
          );
        if (field.type === "choice")
          return (
            <label key={field.key} className="field">
              {label}
              <select
                value={typeof value === "string" ? value : ""}
                onChange={(e) => {
                  set(field.key, e.target.value);
                }}
              >
                <option value="">Choose…</option>
                {(field.options ?? []).map((option) => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </select>
            </label>
          );
        if (field.type === "number")
          return (
            <label key={field.key} className="field">
              {label}
              <input
                type="number"
                inputMode="decimal"
                step="any"
                min={field.min ?? undefined}
                max={field.max ?? undefined}
                value={typeof value === "number" ? value : ""}
                onChange={(e) => {
                  set(field.key, e.target.value === "" ? "" : Number(e.target.value));
                }}
              />
            </label>
          );
        return (
          <label key={field.key} className="field">
            {label}
            <input
              value={typeof value === "string" ? value : ""}
              maxLength={200}
              onChange={(e) => {
                set(field.key, e.target.value);
              }}
            />
          </label>
        );
      })}
    </div>
  );
}
