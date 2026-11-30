import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, errorText } from "../api";
import { candidateOutcomeLabel, describeDropped, formatMs, restoreLabel, shortHash } from "../labels";
import { cleanDiagnosis, emptyDiagnosis } from "../diagnosis";

describe("diagnosis form helpers", () => {
  it("drops blank list rows before submitting", () => {
    const d = emptyDiagnosis();
    d.summary = "  摘录不含组合条件 ";
    d.evidence.push({ ref: "", observation: " " }, { ref: "ev-1", observation: "只给了证候段落" });
    d.root_cause_hypotheses.push({ hypothesis: "只取一个段落", verification: "" });
    d.suggestions.push({ action: "", expected_effect: "x" });
    const cleaned = cleanDiagnosis(d);
    expect(cleaned.summary).toBe("摘录不含组合条件");
    expect(cleaned.evidence).toEqual([{ ref: "ev-1", observation: "只给了证候段落" }]);
    expect(cleaned.root_cause_hypotheses).toEqual([]);
    expect(cleaned.suggestions).toEqual([]);
  });
});

describe("labels", () => {
  it("maps known enum values and keeps unknown ones", () => {
    expect(candidateOutcomeLabel("cut_by_limit")).toBe("超出数量上限被截断");
    expect(candidateOutcomeLabel("gated_future")).toBe("gated_future");
    expect(restoreLabel("unrecoverable")).toBe("无法还原");
    expect(restoreLabel(undefined)).toBe("—");
  });

  it("describes dropped citations without exposing real text", () => {
    expect(describeDropped({ chars: 58, doc_ids: ["doc-a"], unknown_doc_id_count: 1 })).toBe(
      "未记录原文（58 字，提及 doc-a，另有 1 个未知文献编号）",
    );
    expect(describeDropped({ chars: 4, doc_ids: [], unknown_doc_id_count: 0, text: "合成引用" })).toBe("合成引用");
    expect(describeDropped("旧格式字符串")).toBe("旧格式字符串");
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
