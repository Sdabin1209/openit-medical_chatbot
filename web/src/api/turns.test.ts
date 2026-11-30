// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
import { expiryHeld, setActivityListener } from "./activity";
import { ApiProblem, setRefusalHandler } from "./client";
import { streamRevisit, streamTurn } from "./turns";
import type { DoneData, ErrorData, TokenData, WaitingData } from "./types";

const encoder = new TextEncoder();

/** The bytes of `text`, one byte per chunk: frames split inside characters and lines. */
function byteByByte(text: string): ReadableStream<Uint8Array> {
  const bytes = encoder.encode(text);
  let i = 0;
  return new ReadableStream({
    pull(controller) {
      if (i < bytes.length) controller.enqueue(bytes.slice(i++, i));
      else controller.close();
    },
  });
}

function stream(text: string, status = 200, headers: Record<string, string> = {}) {
  const fetchMock = vi.fn().mockResolvedValue(
    new Response(byteByByte(text), {
      status,
      headers: { "content-type": "text/event-stream", ...headers },
    }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const frame = (
  event: "waiting" | "token" | "done" | "error",
  data: WaitingData | TokenData | DoneData | ErrorData,
) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;

function handlers() {
  return {
    onWaiting: vi.fn(),
    onToken: vi.fn(),
    onDone: vi.fn(),
    onError: vi.fn(),
  };
}

afterEach(() => {
  setRefusalHandler(null);
  vi.unstubAllGlobals();
});

describe("streamTurn", () => {
  it("rebuilds Korean tokens split in the middle of a character", async () => {
    const tokens = ["안녕", "하세요", " 오늘 어디가 불편하신가요?"];
    stream(
      frame("waiting", {}) +
        tokens.map((text) => frame("token", { text })).join("") +
        frame("done", { reply: tokens.join(""), status: "active" }),
    );
    const h = handlers();

    const result = await streamTurn("s1", "머리가 아파요", 3, "csrf", h);

    expect(result).toBe("done");
    expect(h.onWaiting).toHaveBeenCalledTimes(1);
    expect(h.onToken.mock.calls.map((c) => c[0])).toEqual(tokens);
    expect(h.onDone).toHaveBeenCalledWith({ reply: tokens.join(""), status: "active" });
  });

  it("posts the utterance with the CSRF token to the web turn route", async () => {
    const fetchMock = stream(frame("done", { reply: "", status: "active" }));
    await streamTurn("abc", null, 0, "tok", handlers());
    const [url, init] = fetchMock.mock.calls[0]! as [string, RequestInit];
    expect(url).toBe("/account/sessions/abc/turns");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("same-origin");
    expect(new Headers(init.headers).get("X-CSRF-Token")).toBe("tok");
    expect(init.body).toBe('{"utterance":null,"after_seq":0}');
  });

  it("ignores comment pings", async () => {
    stream(`: ping\n\n${frame("token", { text: "가" })}: ping\n\n${frame("done", { reply: "가", status: "active" })}`);
    const h = handlers();
    expect(await streamTurn("s", "x", 1, "c", h)).toBe("done");
    expect(h.onToken).toHaveBeenCalledTimes(1);
  });

  it("reports an error event", async () => {
    const data: ErrorData = {
      kind: "timeout_after_first_token",
      counted: true,
      retryable: true,
      failure_streak: 1,
      status: "active",
    };
    stream(frame("token", { text: "가" }) + frame("error", data));
    const h = handlers();
    expect(await streamTurn("s", "x", 1, "c", h)).toBe("error");
    expect(h.onError).toHaveBeenCalledWith(data);
    expect(h.onDone).not.toHaveBeenCalled();
  });

  it("lets a handler's own error through instead of calling the stream broken", async () => {
    stream(frame("token", { text: "가" }));
    const h = handlers();
    h.onToken.mockImplementation(() => {
      throw new Error("handler bug");
    });
    await expect(streamTurn("s", "x", 1, "c", h)).rejects.toThrow("handler bug");
  });

  it("is broken when the body ends without done or error", async () => {
    stream(frame("token", { text: "가" }));
    expect(await streamTurn("s", "x", 1, "c", handlers())).toBe("broken");
  });

  it("is broken when the connection fails while reading", async () => {
    const failing = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode(frame("token", { text: "가" })));
        controller.error(new TypeError("network"));
      },
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(failing, { status: 200 })));
    expect(await streamTurn("s", "x", 1, "c", handlers())).toBe("broken");
  });

  it("throws an ApiProblem before the stream on a non-2xx answer, and 401 calls the handler", async () => {
    const handler = vi.fn();
    setRefusalHandler(handler);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ type: "/problems/not-authenticated", detail: "d" }), {
          status: 401,
          headers: { "content-type": "application/problem+json" },
        }),
      ),
    );
    const error = await streamTurn("s", "x", 1, "c", handlers()).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiProblem);
    expect(error).toMatchObject({ status: 401, type: "/problems/not-authenticated" });
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("throws a 409 problem without the handler", async () => {
    const handler = vi.fn();
    setRefusalHandler(handler);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ type: "/problems/session-busy" }), {
          status: 409,
          headers: { "content-type": "application/problem+json" },
        }),
      ),
    );
    await expect(streamTurn("s", "x", 1, "c", handlers())).rejects.toMatchObject({ status: 409 });
    expect(handler).not.toHaveBeenCalled();
  });
});

describe("streamTurn and the expiry timer", () => {
  afterEach(() => setActivityListener(null));

  it("holds the timer while the turn streams, and counts the turn as activity", async () => {
    const seen = vi.fn();
    setActivityListener(seen);
    stream(frame("token", { text: "a" }) + frame("done", { reply: "a", status: "active" }));
    const during: boolean[] = [];
    const on = handlers();
    on.onToken.mockImplementation(() => during.push(expiryHeld()));
    const before = Date.now();

    await streamTurn("s1", "말", 1, "tok", on);

    expect(during).toEqual([true]);
    expect(expiryHeld()).toBe(false);
    expect(seen).toHaveBeenCalledTimes(1);
    expect(seen.mock.calls[0]![0]).toBeGreaterThanOrEqual(before);
  });

  it("lets the timer go when the turn is refused or the connection fails", async () => {
    stream("", 503);
    await expect(streamTurn("s1", "말", 1, "tok", handlers())).rejects.toBeInstanceOf(ApiProblem);
    expect(expiryHeld()).toBe(false);
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network")));
    expect(await streamTurn("s1", "말", 1, "tok", handlers())).toBe("broken");
    expect(expiryHeld()).toBe(false);
  });
});

describe("streamRevisit", () => {
  afterEach(() => setActivityListener(null));

  it("posts the item and the last seq with the CSRF token to the web revisit route", async () => {
    const fetchMock = stream(frame("done", { reply: "", status: "active" }));
    await streamRevisit("a/b", "Q1.D01", 4, "tok", handlers());
    const [url, init] = fetchMock.mock.calls[0]! as [string, RequestInit];
    expect(url).toBe("/account/sessions/a%2Fb/revisit");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("same-origin");
    expect(new Headers(init.headers).get("X-CSRF-Token")).toBe("tok");
    expect(new Headers(init.headers).get("Accept")).toBe("text/event-stream");
    expect(init.body).toBe('{"item_id":"Q1.D01","after_seq":4}');
  });

  it("streams the reply like a turn, holding the expiry timer meanwhile", async () => {
    const seen = vi.fn();
    setActivityListener(seen);
    stream(frame("waiting", {}) + frame("token", { text: "다시 " }) + frame("done", { reply: "다시 ", status: "active" }));
    const during: boolean[] = [];
    const on = handlers();
    on.onToken.mockImplementation(() => during.push(expiryHeld()));
    expect(await streamRevisit("s1", "a1", 1, "tok", on)).toBe("done");
    expect(on.onWaiting).toHaveBeenCalledTimes(1);
    expect(on.onDone).toHaveBeenCalledWith({ reply: "다시 ", status: "active" });
    expect(during).toEqual([true]);
    expect(expiryHeld()).toBe(false);
    expect(seen).toHaveBeenCalledTimes(1);
  });

  it("throws the problem when the item cannot be revisited", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ type: "/problems/item-not-revisitable", item_id: "a1" }), {
          status: 409,
          headers: { "content-type": "application/problem+json" },
        }),
      ),
    );
    await expect(streamRevisit("s1", "a1", 1, "tok", handlers())).rejects.toMatchObject({
      status: 409,
      type: "/problems/item-not-revisitable",
    });
    expect(expiryHeld()).toBe(false);
  });
});
