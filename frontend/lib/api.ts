export type Helpline = { name: string; contact: string; href: string; note: string };
export type User = {
  email: string;
  name: string;
  pronouns: string;
  country: string;
  reason: string;
  remember: boolean;
};
export type Health = { agent: string; groq: boolean; deepgram: boolean; mongodb: boolean };
export type StepState = "open" | "done" | "skipped";
export type Step = {
  title: string;
  why: string;
  how: string;
  minutes: number;
  state: StepState;
  source: { title: string; url: string } | null;
};
export type Day = {
  date: string;
  mood: number | null;
  note: string;
  plan: { opening: string; general?: boolean; steps: Step[] } | null;
  plans_left: number;
  helplines: Helpline[] | null;
};
export type Conversation = {
  id: string;
  started_at: string;
  updated_at: string;
  messages: number;
  title: string | null;
  summary: string | null;
  themes: string[];
  mood: number | null;
  today: string | null;
  /** Notes on it are still to be written. */
  pending: boolean;
};
export type FullConversation = Conversation & { lines: { role: "user" | "assistant"; at: string; text: string }[] };
export type Progress = {
  today: string;
  days: { date: string; mood: number | null; notes: string[] }[];
  steps_done: { date: string; title: string }[];
  steps_offered: number;
  themes: [string, number][];
  conversations: Conversation[];
};
export type Overview = { mood: number | null; text: string | null; helplines: Helpline[] | null };
export type Memory = { id: string; at: string; kind: string; text: string };

const OLD_TOKEN = "psychology-agent-token"; // from the first version, before accounts

/** The backend itself, for the conversation socket. Other calls go through this site (see next.config.ts). */
export const socketUrl = () =>
  (process.env.NEXT_PUBLIC_API_URL || `http://${location.hostname}:8000`).replace(/^http/, "ws") + "/ws/talk";
export const timeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, `Can’t connect. Check your internet and try again.`);
  }
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({ detail: null }));
    throw new ApiError(
      response.status,
      typeof detail === "string"
        ? detail
        : response.status >= 500 || response.status === 404
          ? "Mira’s server can’t be reached right now. Try again in a minute."
          : "Something in the form isn’t right. Check it and try again.",
    );
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export const getHealth = () => call<Health>("/api/health");
export const getHelplines = (country: string) =>
  call<Helpline[]>(`/api/helplines?country=${encodeURIComponent(country)}`);

export const getTicket = () => call<{ ticket: string }>("/api/talk", "POST");
export const getMe = () => call<User>("/api/me");
export const updateMe = (fields: Partial<User>) => call<User>("/api/me", "PATCH", fields);
export const logIn = (email: string, password: string) => call<void>("/api/login", "POST", { email, password });
/** Asks for a code by email that allows a new password. */
export const forgotPassword = (email: string) =>
  call<{ ticket: string; emailed: boolean }>("/api/password/forgot", "POST", { email });
export const resetPassword = (ticket: string, code: string, next: string) =>
  call<void>("/api/password/reset", "POST", { ticket, code, new: next });
export const logOut = () => call<void>("/api/logout", "POST");
export const changePassword = (current: string, next: string) =>
  call<void>("/api/me/password", "POST", { current, new: next });
export const deleteMe = (password: string) => call<void>("/api/me/delete", "POST", { password });

export type NewAccount = {
  email: string;
  password: string;
  name: string;
  country: string;
  remember: boolean;
  is_adult: boolean;
  understands_ai: boolean;
};

/** Asks for a code by email. The account exists once verifyEmail succeeds. */
export function signUp(fields: NewAccount) {
  return call<{ ticket: string; emailed: boolean }>("/api/signup", "POST", {
    ...fields,
    old_token: localStorage.getItem(OLD_TOKEN) ?? "",
  });
}

export async function verifyEmail(ticket: string, code: string) {
  await call<User>("/api/signup/verify", "POST", { ticket, code });
  localStorage.removeItem(OLD_TOKEN);
}

const tz = () => `tz=${encodeURIComponent(timeZone())}`;
export const getToday = () => call<Day>(`/api/today?${tz()}`);
export const planToday = (checkIn: { mood?: number; note?: string } = {}) =>
  call<Day>("/api/today", "POST", { ...checkIn, tz: timeZone() });
export const setStep = (index: number, state: StepState) =>
  call<Day>(`/api/today/steps/${index}`, "PATCH", { state, tz: timeZone() });

export const getProgress = () => call<Progress>(`/api/progress?${tz()}`);
export const getOverview = () => call<Overview>(`/api/overview?${tz()}`);
export const olderConversations = (before: string) =>
  call<Conversation[]>(`/api/conversations?before=${encodeURIComponent(before)}`);
export const getConversation = (id: string) => call<FullConversation>(`/api/conversations/${encodeURIComponent(id)}`);
export const deleteConversation = (id: string) =>
  call<void>(`/api/conversations/${encodeURIComponent(id)}`, "DELETE");
export const getMemories = () => call<Memory[]>("/api/memories");
export const deleteMemory = (id: string) => call<void>(`/api/memories/${encodeURIComponent(id)}`, "DELETE");
export const exportAll = () => call<unknown>("/api/export");
