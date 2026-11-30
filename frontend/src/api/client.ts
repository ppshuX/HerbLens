import type {
  AuthSessionResponse,
  SessionDetailSnapshot,
  SessionSummary,
} from "../types/runtime";
import { consumeSseResponse, type SseCallbacks } from "./sse";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

function writeHeaders(): Record<string, string> {
  const csrf = document.cookie.split("; ").find((cookie) => cookie.startsWith("csrftoken="));
  return {
    "Content-Type": "application/json",
    "X-CSRFToken": csrf?.slice("csrftoken=".length) ?? "",
  };
}

async function parseErrorMessage(resp: Response): Promise<string> {
  try {
    const data = (await resp.json()) as { error?: string; message?: string };
    return data.message || data.error || `请求失败（HTTP ${resp.status}）`;
  } catch {
    return `请求失败（HTTP ${resp.status}）`;
  }
}

export async function fetchAuthSession(): Promise<AuthSessionResponse> {
  const resp = await fetch(apiUrl("/api/auth/session/"), {
    method: "GET",
    credentials: "include",
  });
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp));
  }
  return (await resp.json()) as AuthSessionResponse;
}

export async function loginDevSession(slot = "default"): Promise<AuthSessionResponse> {
  const resp = await fetch(apiUrl("/api/auth/dev-login/"), {
    method: "POST",
    credentials: "include",
    headers: writeHeaders(),
    body: JSON.stringify({ slot }),
  });
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp));
  }
  return (await resp.json()) as AuthSessionResponse;
}

export async function logoutAuthSession(): Promise<void> {
  const resp = await fetch(apiUrl("/api/auth/logout/"), {
    method: "POST",
    credentials: "include",
    headers: writeHeaders(),
  });
  if (!resp.ok) throw new Error(await parseErrorMessage(resp));
}

export async function fetchSessions(): Promise<SessionSummary[]> {
  const resp = await fetch(apiUrl("/api/sessions/"), {
    method: "GET",
    credentials: "include",
  });
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp));
  }
  const data = (await resp.json()) as { sessions: SessionSummary[] };
  return data.sessions ?? [];
}

export async function createFormalSession(params?: {
  title?: string;
  active_skill?: "" | "inquire-tree";
}): Promise<{
  session_id: string;
  title: string;
  active_skill: string;
  stage: string;
  active_consultation_seq: number;
}> {
  const resp = await fetch(apiUrl("/api/sessions/"), {
    method: "POST",
    credentials: "include",
    headers: writeHeaders(),
    body: JSON.stringify(params ?? {}),
  });
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp));
  }
  return await resp.json();
}

export async function fetchSessionDetail(sessionId: string): Promise<SessionDetailSnapshot> {
  const resp = await fetch(apiUrl(`/api/sessions/${encodeURIComponent(sessionId)}/`), {
    method: "GET",
    credentials: "include",
  });
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp));
  }
  return (await resp.json()) as SessionDetailSnapshot;
}

export async function fetchPreferences(): Promise<{ user_instructions: string }> {
  const resp = await fetch(apiUrl("/api/preferences/"), {
    method: "GET",
    credentials: "include",
  });
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp));
  }
  return await resp.json();
}

export async function savePreferences(userInstructions: string): Promise<{ user_instructions: string }> {
  const resp = await fetch(apiUrl("/api/preferences/"), {
    method: "PATCH",
    credentials: "include",
    headers: writeHeaders(),
    body: JSON.stringify({ user_instructions: userInstructions }),
  });
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp));
  }
  return await resp.json();
}

export interface FormalStreamPayload {
  session_id?: string | null;
  message: string;
  start_skill?: "" | "inquire-tree";
  confirm_skill_offer?: boolean;
  request_convergence?: boolean;
  generate_report?: boolean;
  stop_consultation?: boolean;
  force_report?: boolean;
}

export async function streamFormalChat(
  payload: FormalStreamPayload,
  callbacks: SseCallbacks,
  signal?: AbortSignal,
): Promise<{ sessionIdHeader: string | null }> {
  const body: Record<string, unknown> = { message: payload.message };
  if (payload.session_id) body.session_id = payload.session_id;
  if (payload.start_skill) body.start_skill = payload.start_skill;
  if (typeof payload.confirm_skill_offer === "boolean") {
    body.confirm_skill_offer = payload.confirm_skill_offer;
  }
  if (payload.request_convergence) body.request_convergence = true;
  if (payload.generate_report) body.generate_report = true;
  if (payload.stop_consultation) body.stop_consultation = true;
  if (payload.force_report) body.force_report = true;

  const resp = await fetch(apiUrl("/api/chat/stream/"), {
    method: "POST",
    credentials: "include",
    headers: writeHeaders(),
    body: JSON.stringify(body),
    signal,
  });

  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp));
  }

  const sessionIdHeader = resp.headers.get("X-HerbLens-Session-Id");
  await consumeSseResponse(resp, callbacks);
  return { sessionIdHeader };
}

export interface TemporaryStreamPayload {
  message: string;
  ephemeral_token?: string | null;
  start_skill?: "" | "inquire-tree";
  confirm_skill_offer?: boolean;
  request_convergence?: boolean;
  generate_report?: boolean;
  stop_consultation?: boolean;
  force_report?: boolean;
}

export async function streamTemporaryChat(
  payload: TemporaryStreamPayload,
  callbacks: SseCallbacks,
  signal?: AbortSignal,
): Promise<void> {
  const body: Record<string, unknown> = { message: payload.message };
  if (payload.ephemeral_token) body.ephemeral_token = payload.ephemeral_token;
  if (payload.start_skill) body.start_skill = payload.start_skill;
  if (typeof payload.confirm_skill_offer === "boolean") {
    body.confirm_skill_offer = payload.confirm_skill_offer;
  }
  if (payload.request_convergence) body.request_convergence = true;
  if (payload.generate_report) body.generate_report = true;
  if (payload.stop_consultation) body.stop_consultation = true;
  if (payload.force_report) body.force_report = true;

  const resp = await fetch(apiUrl("/api/chat/temporary/stream/"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });

  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp));
  }

  await consumeSseResponse(resp, callbacks);
}
