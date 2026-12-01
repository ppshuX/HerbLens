import { describe, expect, it } from "vitest";
import { createApp } from "vue";
import StackBar, { type BarSegment } from "../components/StackBar.vue";

function mountBar(props: { segments: BarSegment[]; total?: number; legend?: boolean }) {
  const el = document.createElement("div");
  document.body.appendChild(el);
  const app = createApp(StackBar, props);
  app.mount(el);
  return {
    el,
    unmount: () => {
      app.unmount();
      el.remove();
    },
  };
}

describe("StackBar", () => {
  it("shows the legend by default and sizes segments by share", () => {
    const { el, unmount } = mountBar({
      segments: [
        { label: "通过", value: 15, tone: "herb" },
        { label: "部分通过", value: 5, tone: "amber" },
        { label: "失败", value: 0, tone: "danger" },
      ],
      total: 20,
    });
    expect(el.querySelectorAll(".bars__seg").length).toBe(2);
    expect(el.querySelector(".bars__legend")?.textContent).toContain("通过 15");
    expect((el.querySelector(".bars__seg") as HTMLElement).style.width).toBe("75%");
    unmount();
  });

  it("can hide the legend when the numbers are already shown elsewhere", () => {
    const { el, unmount } = mountBar({ segments: [{ label: "不变", value: 20, tone: "muted" }], legend: false });
    expect(el.querySelector(".bars__legend")).toBeNull();
    expect(el.querySelectorAll(".bars__seg").length).toBe(1);
    unmount();
  });
});
