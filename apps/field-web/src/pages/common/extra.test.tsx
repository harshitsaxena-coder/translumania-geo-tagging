import { createGeoApi } from "@geo/api-client";
import { render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ExtraQuestions } from "./ExtraQuestions";
import {
  cleanAnswers,
  extraProblems,
  useExtraFields,
  type Answers,
  type ExtraField,
} from "./extraFields";

const FIELDS: ExtraField[] = [
  { key: "ups", label: "UPS connected", type: "yes_no", where: "both", required: true, active: true, options: [], min: null, max: null },
  { key: "temp", label: "Room temperature", type: "number", where: "both", required: false, active: true, options: [], min: 10, max: 40 },
  { key: "lab", label: "Cath lab", type: "choice", where: "both", required: false, active: true, options: ["Lab 1", "Lab 2"], min: null, max: null },
  { key: "note", label: "Contact", type: "text", where: "both", required: false, active: true, options: [], min: null, max: null },
]; // prettier-ignore

afterEach(() => {
  localStorage.clear();
});

describe("extra questions", () => {
  it("says what still needs an answer and sends only real answers", () => {
    expect(extraProblems(FIELDS, {})).toEqual(['Answer "UPS connected".']);
    expect(extraProblems(FIELDS, { ups: false, temp: 55 })).toEqual([
      '"Room temperature" should be between 10 and 40.',
    ]);
    expect(extraProblems(FIELDS, { ups: true, temp: 22 })).toEqual([]);
    expect(cleanAnswers(FIELDS, { ups: true, temp: "", note: "  Dr Rao ", old: "x" })).toEqual({
      ups: true,
      note: "Dr Rao",
    });
  });

  it("shows each type as a simple input", async () => {
    const seen: Answers[] = [];
    function Harness() {
      const [answers, setAnswers] = useState<Answers>({});
      return (
        <ExtraQuestions
          fields={FIELDS}
          answers={answers}
          onChange={(next) => {
            seen.push(next);
            setAnswers(next);
          }}
        />
      );
    }
    render(<Harness />);
    await userEvent.click(screen.getByLabelText("No"));
    expect(screen.getByLabelText("No").closest("label")).toHaveClass("choice-on"); // visibly chosen
    await userEvent.type(screen.getByLabelText("Room temperature (optional)"), "24.5");
    await userEvent.selectOptions(screen.getByLabelText("Cath lab (optional)"), "Lab 2");
    await userEvent.type(screen.getByLabelText("Contact (optional)"), "Dr Rao");
    expect(seen.at(-1)).toEqual({ ups: false, temp: 24.5, lab: "Lab 2", note: "Dr Rao" });
  });

  it("loads the questions, and keeps showing them offline", async () => {
    const online = vi.fn<typeof fetch>(
      async () =>
        new Response(JSON.stringify(FIELDS.slice(0, 1)), {
          headers: { "content-type": "application/json" },
        }),
    );
    const geo = createGeoApi({ baseUrl: "http://localhost", fetch: online });
    const first = renderHook(() => useExtraFields(geo, "verification"));
    await waitFor(() => {
      expect(first.result.current.map((f) => f.key)).toEqual(["ups"]);
    });
    expect(new URL((online.mock.calls[0]![0] as Request).url).search).toBe("?form=verification");

    const offline = vi.fn<typeof fetch>(async () => {
      throw new TypeError("Failed to fetch");
    });
    const second = renderHook(() =>
      useExtraFields(createGeoApi({ baseUrl: "http://localhost", fetch: offline }), "verification"),
    );
    await waitFor(() => {
      expect(offline).toHaveBeenCalled();
    });
    expect(second.result.current.map((f) => f.key)).toEqual(["ups"]); // the cached copy
  });
});
