import { describe, expect, it } from "vitest";
import { consumeSseResponse, extractCompleteSseFrames } from "../api/sse";
import { deriveConsultationStatusCard } from "../utils/consultationState";
import { renderSafeMarkdown } from "../utils/markdown";

describe("SSE stream parser", () => {
  it("handles chunk boundaries across event frames and dispatches typed events", async () => {
    const encoder = new TextEncoder();
    const rawChunks = [
      'event: status\ndata: {"label":"正在核对专业',
      '资料……"}\n\nevent: delta\ndata: {"text":"第一段"}\n\n',
      'event: delta\ndata: {"text":"第二段"}\n\nevent: done\ndata: {"session_id":"cs-1","mode":"general_chat","active_skill":"","pending_skill_offer":"inquire-tree","stage":"idle","consultation_seq":0,"emergency_triggered":false,"user_stopped":false,"artifact_id":null,"convergence_decision":null,"citations":[],"loaded_references":[]}\n\n',
    ];

    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        for (const chunk of rawChunks) {
          controller.enqueue(encoder.encode(chunk));
        }
        controller.close();
      },
    });

    const statuses: string[] = [];
    const deltas: string[] = [];
    let pendingOffer = "";

    await consumeSseResponse(new Response(stream), {
      onStatus: (l) => statuses.push(l),
      onDelta: (t) => deltas.push(t),
      onDone: (d) => {
        pendingOffer = d.pending_skill_offer;
      },
    });

    expect(statuses).toEqual(["正在核对专业资料……"]);
    expect(deltas.join("")).toBe("第一段第二段");
    expect(pendingOffer).toBe("inquire-tree");
  });

  it("retains incomplete trailing frame in remainder", () => {
    const res = extractCompleteSseFrames('event: delta\ndata: {"text":"ok"}\n\nevent: delta\ndata: {"tex');
    expect(res.frames).toHaveLength(1);
    expect(res.remainder).toBe('event: delta\ndata: {"tex');
  });
});

describe("Consultation status card state derivation", () => {
  it("maps hidden, inquiring, paused, completed, and emergency states accurately", () => {
    expect(
      deriveConsultationStatusCard({
        activeSkill: "",
        stage: "idle",
        consultationSeq: 0,
        hasReports: false,
      }).kind,
    ).toBe("hidden");

    const inquiring = deriveConsultationStatusCard({
      activeSkill: "inquire-tree",
      stage: "dynamic_inquiry",
      consultationSeq: 1,
      hasReports: false,
    });
    expect(inquiring.kind).toBe("inquiring");
    expect(inquiring.canGenerateReport).toBe(true);
    expect(inquiring.canPauseInquiry).toBe(true);

    const paused = deriveConsultationStatusCard({
      activeSkill: "",
      stage: "stopped_by_user",
      consultationSeq: 1,
      hasReports: false,
    });
    expect(paused.kind).toBe("paused");
    expect(paused.canGenerateReport).toBe(true);
    expect(paused.canPauseInquiry).toBe(false);

    const completed = deriveConsultationStatusCard({
      activeSkill: "",
      stage: "report_generated",
      consultationSeq: 1,
      hasReports: true,
    });
    expect(completed.kind).toBe("completed");
    expect(completed.canOpenReport).toBe(true);

    const emergency = deriveConsultationStatusCard({
      activeSkill: "",
      stage: "emergency_interrupted",
      consultationSeq: 1,
      lastEmergencyReason: "突发剧烈胸痛",
      hasReports: false,
    });
    expect(emergency.kind).toBe("emergency");
    expect(emergency.canGenerateReport).toBe(false);
    expect(emergency.description).toContain("突发剧烈胸痛");
  });
});

describe("Safe Markdown renderer", () => {
  it("renders tables and strips unsafe script/event attributes", () => {
    const html = renderSafeMarkdown(
      "## 主诉\n\n| 维度 | 结果 |\n|---|---|\n| 寒热 | 怕冷 |\n\n<script>alert(1)</script><img src=x onerror=alert(2)>",
    );
    expect(html).toContain("<table>");
    expect(html).not.toContain("<script>");
    expect(html).not.toContain("onerror");
  });
});
