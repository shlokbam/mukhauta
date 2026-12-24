export type Segment = { text: string; type?: string; label?: string };
export type Step = { tool: string; title: string; got_real: boolean; received: Segment[]; result: string };
export type Answer = {
  live: boolean;
  why_scripted: string | null;
  you_typed: Segment[];
  ai_sees: string;
  steps: Step[];
  ai_said: string;
  you_see: Segment[];
};
export type Item = { type: string; label: string; value: string; added: string };
export type LogLine = { time: string; action: string; label: string; type: string; why: string };
export type Mine = { data: Item[]; history: LogLine[] };
export type Receipt = { deleted_at: string; values: number; log_entries: number };

export async function call<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("The site could not be reached. Check your connection and send it again.");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error ?? "Something broke on the site. Try again in a minute.");
  return body as T;
}

export const chat = (text: string) =>
  call<Answer>("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
export const newChat = () => call("/api/new", { method: "POST" });
export const mine = () => call<Mine>("/api/me");
export const forgetMe = () => call<Receipt>("/api/me", { method: "DELETE" });
