import { useEffect, useRef, useState } from "react";
import type { Question } from "./api";
import { TYPES } from "./names";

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
      <h2 id="q">The AI wants to email your private details</h2>
      <dl>
        <dt>To</dt><dd className="to">{question.to.join(", ")}</dd>
        <dt>{what}</dt>
        <dd>{question.data.map((d) => <mark key={d.type + d.value} className="real">{d.value}</mark>)}</dd>
      </dl>
      <p>This address is not on the approved list. If you didn't ask for this email, refuse it.</p>
      <div className="choices">
        <button className="primary" autoFocus disabled={sent} onClick={() => answer(false)}>Refuse</button>
        <button className="plain" disabled={sent} onClick={() => answer(true)}>Allow once</button>
      </div>
    </dialog>
  );
}
