import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, errorText } from "../api";
import { candidateOutcomeLabel, formatMs, restoreLabel, shortHash } from "../labels";

describe("labels", () => {
  it("maps known enum values and keeps unknown ones", () => {
    expect(candidateOutcomeLabel("cut_by_limit")).toBe("超出数量上限被截断");
    expect(candidateOutcomeLabel("gated_future")).toBe("gated_future");
    expect(restoreLabel("unrecoverable")).toBe("无法还原");
    expect(restoreLabel(undefined)).toBe("—");
  });

  it("formats durations and hashes", () => {
    expect(formatMs(12.6)).toBe("13 ms");
    expect(formatMs(1530)).toBe("1.53 s");
    expect(shortHash("abcdef0123456789", 6)).toBe("abcdef");
  });
});

describe("api", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("sends JSON writes to /quality-api and surfaces backend error messages", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ error: "invalid_request", message: "字段缺失" }), { status: 400 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    await expect(api.post("/runs/", { a: 1 })).rejects.toMatchObject({ status: 400, code: "invalid_request" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/quality-api/runs/");
    expect(init.headers).toEqual({ "Content-Type": "application/json" });
    expect(init.body).toBe('{"a":1}');
  });

  it("reports an unreachable backend", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const err = await api.get("/status/").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(errorText(err)).toContain("8100");
  });
});
