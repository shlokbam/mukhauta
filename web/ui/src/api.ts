export type Segment = { text: string; type?: string; label?: string };
export type Step = {
  tool: string; title: string; got_real: boolean; received: Segment[]; result: string;
  decision: "allowed" | "refused" | "approved" | "hidden" | "nothing private" | null;
};
export type Question = { id: string; to: string[]; data: { type: string; value: string }[]; body: string; real: boolean };
export type Rules = {
  hide: string[]; loan_gets_pan: boolean; search_gets_names: boolean; email_may_send: string[]; approved: string[]; new_receiver: "ask" | "keep";
};
export type RulesInfo = { rules: Rules; defaults: Rules; file: string; real_email: boolean };
/** ai_said and you_see are missing while a question is open. */
export type Reply = {
  live: boolean;
  why_scripted: string | null;
  steps: Step[];
  ai_said: string | null;
  you_see: Segment[] | null;
  question: Question | null;
};
export type Answer = Reply & { you_typed: Segment[]; ai_sees: string };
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

const send = <T,>(method: string, path: string, body: unknown) =>
  call<T>(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const chat = (text: string, fooled: boolean) => send<Answer>("POST", "/api/chat", { text, fooled });
export const reply = (id: string, allow: boolean) => send<Reply>("POST", "/api/answer", { id, allow });
export const newChat = () => call("/api/new", { method: "POST" });
export const rules = () => call<RulesInfo>("/api/rules");
export const saveRules = (rules: Rules) => send("PUT", "/api/rules", rules);
export const mine = () => call<Mine>("/api/me");
export const forgetMe = () => call<Receipt>("/api/me", { method: "DELETE" });
