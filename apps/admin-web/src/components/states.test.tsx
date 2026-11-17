import { ApiError } from "@geo/api-client";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { EmptyText, LoadError } from "./states";

describe("page states", () => {
  it("explains a failed load and tries again", async () => {
    const retry = vi.fn();
    render(
      <LoadError
        error={new ApiError(503, "unavailable", "The service is busy", null)}
        onRetry={retry}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("The service is busy");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it("says when filters hide everything, and clears them", async () => {
    const clear = vi.fn();
    const { rerender } = render(
      <EmptyText filtered onClear={clear} filteredText="No consoles match" emptyText="None yet" />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(clear).toHaveBeenCalledOnce();
    rerender(
      <EmptyText
        filtered={false}
        onClear={clear}
        filteredText="No consoles match"
        emptyText="None yet"
      />,
    );
    expect(screen.getByText("None yet")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
