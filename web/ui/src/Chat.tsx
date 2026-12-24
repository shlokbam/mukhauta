import { useEffect, useRef, type ReactNode } from "react";
import type { Answer, Step } from "./api";
import { Masked, Real } from "./Text";

export type Turn = { id: number; text: string; answer?: Answer; fooled?: boolean };

function Pair({ who, name, left, right }: { who: "you" | "ai"; name: [string, string]; left: ReactNode; right: ReactNode }) {
  return (
    <div className={`pair ${who}`}>
      <div className="side mine"><span className="who">{name[0]}</span><p className="bubble">{left}</p></div>
      <div className="side theirs"><span className="who">{name[1]}</span><p className="bubble">{right}</p></div>
    </div>
  );
}

function readable(result: string) {
  try {
    const entries = Object.entries(JSON.parse(result) as Record<string, unknown>);
    if (entries.length === 1) return String(entries[0][1]);
    return entries.map(([key, value]) => `${key.replaceAll("_", " ")}: ${value}`).join("\n");
  } catch {
    return result;
  }
}

const MAIL = {
  allowed: "You allowed this once, so it got the real value.",
  refused: "You refused. Nothing was sent.",
  approved: "This address is approved, so it got the real value.",
  hidden: "This address may not have these details. It got labels only.",
  "nothing private": "No private details were in this email.",
};

function verdict(step: Step) {
  if (step.decision) return MAIL[step.decision];
  if (step.got_real) return "This tool is allowed to see it, so it got the real value.";
  if (step.received.some((part) => part.label)) return "Private details stayed hidden. It got labels only.";
  return "No private details were shared.";
}

/** One card across the seam: what the tool was given, and what came back to the AI. */
function ToolCard({ step }: { step: Step }) {
  return (
    <div className={`tool ${step.got_real ? "open" : "shut"}`}>
      <div className="tool-side">
        <h3>{step.title}</h3>
        <p className="verdict">{verdict(step)}</p>
        <p className="given"><Real segments={step.received} /></p>
      </div>
      <svg className="lock" viewBox="0 0 48 48" aria-hidden="true">
        <circle cx="24" cy="24" r="23" />
        <path d={step.got_real ? "M17 22v-5a6.5 6.5 0 0 1 12.6-2.3" : "M17.5 22v-5a6.5 6.5 0 0 1 13 0v5"} />
        <rect x="14" y="21.5" width="20" height="14" rx="3" />
      </svg>
      <div className="tool-side dark">
        <h3>The AI got back</h3>
        <p className="given"><Masked text={readable(step.result)} /></p>
      </div>
    </div>
  );
}

function Welcome() {
  return (
    <section className="welcome">
      <img className="mark" src="/assets/logo.svg" alt="" />
      <div className="side mine"><h1>You type private details.</h1><p>Name, PAN, phone. In English, Hinglish or Hindi.</p></div>
      <div className="side theirs"><h1>The AI gets labels.</h1><p>It still answers, writes and searches the web.</p></div>
    </section>
  );
}

export function Chat({ turns }: { turns: Turn[] }) {
  const last = useRef<HTMLElement>(null);
  const done = turns.at(-1)?.answer !== undefined;
  useEffect(() => {
    last.current?.scrollIntoView({ block: done ? "start" : "nearest" });
  }, [turns.length, done]);
  // After a question is answered, show the new end of the chat.
  const open = Boolean(turns.at(-1)?.answer?.question);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open) last.current?.scrollIntoView({ block: "end" });
    wasOpen.current = open;
  }, [open]);

  if (!turns.length) return <Welcome />;
  return (
    <div className="turns" role="log" aria-live="polite">
      {turns.map(({ id, text, answer, fooled }, i) => (
        <article key={id} ref={i === turns.length - 1 ? last : null} className={answer ? "" : "waiting"}>
          <Pair
            who="you"
            name={["You", "What the AI sees"]}
            left={answer ? <Real segments={answer.you_typed} /> : text}
            right={answer ? <Masked text={answer.ai_sees} /> : "Putting the mask on…"}
          />
          {answer?.steps.map((step, n) => <ToolCard key={n} step={step} />)}
          {fooled && answer?.live && !answer.question && !answer.steps.some((step) => step.tool === "send_email") && (
            <p className="paused">The AI was not fooled this time. A real AI falls for it only sometimes, so send it again.</p>
          )}
          {answer?.question && <p className="paused">The chat is paused until you answer.</p>}
          {answer?.you_see && answer.ai_said !== null && (
            <Pair who="ai" name={["AI", "What the AI wrote"]} left={<Real segments={answer.you_see} />} right={<Masked text={answer.ai_said} />} />
          )}
        </article>
      ))}
    </div>
  );
}
