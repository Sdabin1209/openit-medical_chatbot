import { render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import madeUp from "../questionnaire/fixtures/made-up.json";
import { FormPage } from "./FormPage";

afterEach(() => vi.unstubAllGlobals());

function renderAt(fetchMock: ReturnType<typeof vi.fn>) {
  vi.stubGlobal("fetch", fetchMock);
  const router = createMemoryRouter([{ path: "/sessions/:sessionId/form", element: <FormPage /> }], {
    initialEntries: ["/sessions/abc/form"],
  });
  return render(<RouterProvider router={router} />);
}

describe("FormPage", () => {
  it("says the questionnaire is not there on a 404", async () => {
    const body = JSON.stringify({ type: "/problems/session-not-found" });
    renderAt(
      vi.fn().mockResolvedValue(
        new Response(body, { status: 404, headers: { "content-type": "application/problem+json" } }),
      ),
    );
    expect(await screen.findByRole("heading", { name: "이 문진은 없습니다" })).toBeVisible();
    expect(screen.queryByText(/다시 시도/)).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "문진 목록으로" })).toHaveAttribute("href", "/");
  });

  it("shows the form and the session's status, and no conversation", async () => {
    const body = { ...madeUp, status: "ended" };
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } }),
    );
    renderAt(fetchMock);

    expect(await screen.findByRole("heading", { name: "Made-up form" })).toBeVisible();
    expect(fetchMock.mock.calls[0]![0]).toBe("/account/sessions/abc/questionnaire");
    expect(screen.getByText("끝남")).toBeVisible();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("main")).not.toBeInTheDocument();
  });

  it.each(["ended", "active"] as const)(
    "links a %s session to its conversation when an item can be answered again",
    async (status) => {
      const body = {
        ...madeUp,
        status,
        items: madeUp.items.map((item) => (item.id === "a1" ? { ...item, revisitable: true } : item)),
      };
      renderAt(vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 200 })));
      expect(await screen.findByRole("link", { name: "대화 보기·다시 답하기" })).toHaveAttribute(
        "href",
        "/sessions/abc",
      );
    },
  );

  it("has no such link when nothing can be answered again", async () => {
    const body = { ...madeUp, status: "ended" };
    renderAt(vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 200 })));
    expect(await screen.findByRole("heading", { name: "Made-up form" })).toBeVisible();
    expect(screen.queryByRole("link", { name: /다시 답하기/ })).not.toBeInTheDocument();
  });

  it("says so when the form cannot be read", async () => {
    renderAt(vi.fn().mockResolvedValue(new Response("nope", { status: 500 })));
    expect(await screen.findByRole("alert")).toBeVisible();
  });
});
