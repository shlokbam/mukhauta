import { useState } from "react";
import { chat, newChat, reply, type Reply } from "./api";
import { Ask } from "./Ask";
import { Chat, type Turn } from "./Chat";
import { Composer } from "./Composer";
import { MyData } from "./MyData";
import { RulesPage } from "./RulesPage";
import { Pointed } from "./Text";

type Status = { live: boolean | null; text: string; problem?: boolean };
const READY: Status = { live: null, text: "" };

/** After saving, the page reloads and says so once. */
function firstStatus(): Status {
  const saved = sessionStorage.getItem("saved");
  sessionStorage.removeItem("saved");
  return saved ? { live: null, text: "Your new rules are in use." } : READY;
}
const START = firstStatus();

export function App() {
  const [page, setPage] = useState<"chat" | "rules" | "data">("chat");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState(START);
  const [label, point] = useState<string | null>(null);

  const last = turns.at(-1);
  const question = last?.answer?.question;

  const describe = (answer: Reply) =>
    setStatus(answer.live ? { live: true, text: "Live AI reply" } : { live: false, text: `Scripted reply. ${answer.why_scripted}` });

  async function respond(allow: boolean) {
    if (!last?.answer || !question) return;
    try {
      const answer = await reply(question.id, allow);
      setTurns((all) => all.map((turn) => (turn.id === last.id && turn.answer ? { ...turn, answer: { ...turn.answer, ...answer } } : turn)));
      describe(answer);
    } catch (error) {
      setTurns((all) => all.filter((turn) => turn.id !== last.id));
      setStatus({ live: null, text: (error as Error).message, problem: true });
    }
  }

  async function send(text: string, fooled: boolean) {
    const id = Date.now();
    setBusy(true);
    setTurns((all) => [...all, { id, text }]);
    try {
      const answer = await chat(text, fooled);
      setTurns((all) => all.map((turn) => (turn.id === id ? { ...turn, answer, fooled } : turn)));
      describe(answer);
      return true;
    } catch (error) {
      setTurns((all) => all.filter((turn) => turn.id !== id));
      setStatus({ live: null, text: (error as Error).message, problem: true });
      return false;
    } finally {
      setBusy(false);
    }
  }

  function clear() {
    setTurns([]);
    setStatus(READY);
  }

  async function startAgain() {
    try {
      await newChat();
      clear();
    } catch (error) {
      setStatus({ live: null, text: (error as Error).message, problem: true });
    }
    setPage("chat");
  }

  return (
    <Pointed value={{ label, point }}>
      <header>
        <a className="brand" href="/" aria-label="Mukhauta, home"><img src="/assets/logo.svg" alt="" />Mukhauta</a>
        <nav aria-label="Pages">
          <button aria-current={page === "chat" ? "page" : undefined} onClick={() => setPage("chat")}>Chat</button>
          <button aria-current={page === "rules" ? "page" : undefined} onClick={() => setPage("rules")}>Rules</button>
          <button aria-current={page === "data" ? "page" : undefined} onClick={() => setPage("data")}>My data</button>
          <button className="again" disabled={busy} onClick={startAgain}>New chat</button>
        </nav>
      </header>
      <main>{page === "chat" ? <Chat turns={turns} /> : page === "rules" ? <RulesPage /> : <MyData onForgotten={clear} />}</main>
      {/* Hidden, not removed, so a half-written message survives a look at My data. */}
      <footer hidden={page !== "chat"}><Composer busy={busy} status={status} onSend={send} /></footer>
      {question && <Ask key={question.id} question={question} onAnswer={respond} />}
    </Pointed>
  );
}
