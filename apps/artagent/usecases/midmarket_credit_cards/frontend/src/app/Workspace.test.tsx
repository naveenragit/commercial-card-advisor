import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { afterEach, describe, expect, it } from "vitest";

import { Workspace } from "./Workspace";

function renderWorkspace() {
  window.history.replaceState({}, "", "/midmarket-cards/demo?fixture=ready");
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <Workspace />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  window.history.replaceState({}, "", "/");
});

describe("commercial card workspace", () => {
  it("renders an accessible transcript and restores focus after comparison", async () => {
    const user = userEvent.setup();
    const { container } = renderWorkspace();

    expect(await screen.findByRole("log")).toBeInTheDocument();
    const compare = await screen.findByRole("button", { name: "Compare products" });
    compare.focus();
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("dialog")).toHaveAccessibleName(
      "Compare products",
    );
    await user.keyboard("{Escape}");
    await waitFor(() => expect(compare).toHaveFocus());

    let results: axe.AxeResults | undefined;
    await act(async () => {
      results = await axe.run(container, {
        rules: { "color-contrast": { enabled: false } },
      });
    });
    expect(results?.violations).toEqual([]);
  });

  it("requires exact UI consent before showing the Query-owned receipt", async () => {
    const user = userEvent.setup();
    renderWorkspace();

    await user.click(await screen.findByRole("button", { name: "Request follow-up" }));
    const confirm = screen.getByRole("button", { name: "Confirm and request" });
    expect(confirm).toBeDisabled();
    await user.click(
      screen.getByRole("checkbox", {
        name: "I confirm this exact statement for the selected product.",
      }),
    );
    expect(confirm).toBeEnabled();
    await user.click(confirm);

    expect(await screen.findByText("Follow-up requested")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});