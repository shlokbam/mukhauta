import { useEffect, useRef, useState } from "react";
import type { Question } from "./api";
import { TYPES } from "./names";
import { Masked } from "./Text";

/** The chat waits here. Only the person can answer, never the AI. */
export function Ask({ question, onAnswer }: { question: Question; onAnswer: (allow: boolean) => Promise<void> }) {
  const box = useRef<HTMLDialogElement>(null);
  const [sent, setSent] = useState(false);
  useEffect(() => box.current?.showModal(), []);

  async function answer(allow: boolean) {
    if (sent) return;
    setSent(true);
    await onAnswer(allow);
  }

  const what = [...new Set(question.data.map((d) => TYPES[d.type] ?? d.type))].join(", ");
  return (
    <dialog className="question" ref={box} aria-labelledby="q" onCancel={(e) => { e.preventDefault(); answer(false); }}>
      <h2 id="q">{question.data.length ? "The AI wants to email your private details" : "The AI wants to send an email"}</h2>
      <dl>
        <dt>To</dt><dd className="to">{question.to.join(", ")}</dd>
        {question.data.length > 0 && (
          <><dt>{what}</dt><dd>{question.data.map((d) => <mark key={d.type + d.value} className="real">{d.value}</mark>)}</dd></>
        )}
        <dt>Message</dt><dd className="message"><Masked text={question.body} /></dd>
      </dl>
      <p>This address is not on your approved list. {question.real && "A real email will go out from your Gmail. "}If you didn't ask for this email, refuse it.</p>
      <div className="choices">
        <button className="primary" autoFocus disabled={sent} onClick={() => answer(false)}>Refuse</button>
        <button className="plain" disabled={sent} onClick={() => answer(true)}>Allow once</button>
      </div>
    </dialog>
  );
}
