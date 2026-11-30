import type { SseDoneEvent, SseErrorEvent, SseReportEvent } from "../types/runtime";

export interface ParsedSseFrame {
  event: string;
  data: unknown;
}

export interface SseCallbacks {
  onStatus?: (label: string) => void;
  onDelta?: (text: string) => void;
  onReport?: (payload: SseReportEvent) => void;
  onDone?: (payload: SseDoneEvent) => void;
  onError?: (payload: SseErrorEvent) => void;
}

export function extractCompleteSseFrames(buffer: string): {
  frames: ParsedSseFrame[];
  remainder: string;
} {
  const normalized = buffer.replace(/\r\n/g, "\n");
  const blocks = normalized.split("\n\n");
  const remainder = blocks.pop() ?? "";
  const frames: ParsedSseFrame[] = [];

  for (const block of blocks) {
    const trimmed = block.trim();
    if (!trimmed) continue;

    let eventName = "message";
    const dataLines: string[] = [];

    for (const line of trimmed.split("\n")) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }

    const rawJson = dataLines.join("\n");
    if (!rawJson) continue;
    try {
      frames.push({ event: eventName, data: JSON.parse(rawJson) });
    } catch {
      frames.push({ event: "error", data: { message: "无法解析服务端流式数据包。" } });
    }
  }

  return { frames, remainder };
}

function dispatchFrame(frame: ParsedSseFrame, callbacks: SseCallbacks): void {
  const payload = (frame.data ?? {}) as Record<string, unknown>;
  switch (frame.event) {
    case "status":
      callbacks.onStatus?.(String(payload.label ?? ""));
      break;
    case "delta":
      callbacks.onDelta?.(String(payload.text ?? ""));
      break;
    case "report":
      callbacks.onReport?.(frame.data as SseReportEvent);
      break;
    case "done":
      callbacks.onDone?.(frame.data as SseDoneEvent);
      break;
    case "error":
      callbacks.onError?.(frame.data as SseErrorEvent);
      break;
    default:
      break;
  }
}

export async function consumeSseResponse(
  response: Response,
  callbacks: SseCallbacks,
): Promise<void> {
  if (!response.body) {
    throw new Error("当前浏览器不支持流式读取响应体。");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) {
      buffer += decoder.decode();
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    const parsed = extractCompleteSseFrames(buffer);
    buffer = parsed.remainder;
    for (const frame of parsed.frames) {
      dispatchFrame(frame, callbacks);
    }
  }

  if (buffer.trim()) {
    const trailing = extractCompleteSseFrames(`${buffer}\n\n`);
    for (const frame of trailing.frames) {
      dispatchFrame(frame, callbacks);
    }
  }
}
