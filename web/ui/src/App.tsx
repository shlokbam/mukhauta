import { useState } from "react";
import { chat, newChat } from "./api";
import { Chat, type Turn } from "./Chat";
import { Composer } from "./Composer";
import { MyData } from "./MyData";
import { Pointed } from "./Text";

type Status = { live: boolean | null; text: string; problem?: boolean };
const READY: Status = { live: null, text: "" };

export function App() {
  const [page, setPage] = useState<"chat" | "data">("chat");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState(READY);
  const [label, point] = useState<string | null>(null);

  async function send(text: string) {
    const id = Date.now();
    setBusy(true);
    setTurns((all) => [...all, { id, text }]);
    try {
      const answer = await chat(text);
      setTurns((all) => all.map((turn) => (turn.id === id ? { ...turn, answer } : turn)));
      setStatus(answer.live ? { live: true, text: "Live AI reply" } : { live: false, text: `Scripted reply. ${answer.why_scripted}` });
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
        <a className="brand" href="/" aria-label="Mukhauta, home"><img src="/assets/icon.svg" alt="" /><span lang="hi">मुखौटा</span><span>Mukhauta</span></a>
        <nav aria-label="Pages">
          <button aria-current={page === "chat" ? "page" : undefined} onClick={() => setPage("chat")}>Chat</button>
          <button aria-current={page === "data" ? "page" : undefined} onClick={() => setPage("data")}>My data</button>
          <button className="again" disabled={busy} onClick={startAgain}>New chat</button>
        </nav>
      </header>
      <main>{page === "chat" ? <Chat turns={turns} /> : <MyData onForgotten={clear} />}</main>
      {/* Hidden, not removed, so a half-written message survives a look at My data. */}
      <footer hidden={page !== "chat"}><Composer busy={busy} status={status} onSend={send} /></footer>
    </Pointed>
  );
}
