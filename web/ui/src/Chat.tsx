import { useEffect, useRef, type ReactNode } from "react";
import type { Answer, Step } from "./api";
import { Face } from "./Face";
import { Masked, Real } from "./Text";

export type Turn = { id: number; text: string; answer?: Answer };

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

/** One card across the seam: what the tool was given, and what came back to the AI. */
function ToolCard({ step }: { step: Step }) {
  return (
    <div className={`tool ${step.got_real ? "open" : "shut"}`}>
      <div className="tool-side">
        <h3>{step.title}</h3>
        <p className="verdict">{step.got_real ? "Allowed. It got the real value." : "Not allowed. It got no real value."}</p>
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
      <Face className="face" />
      <div className="side mine"><h1>You type private details.</h1><p>Name, PAN, phone. In English, Hinglish or हिंदी.</p></div>
      <div className="side theirs"><h1>The AI gets labels.</h1><p>It still answers, checks your loan and searches the web.</p></div>
    </section>
  );
}

export function Chat({ turns }: { turns: Turn[] }) {
  const last = useRef<HTMLElement>(null);
  const done = turns.at(-1)?.answer !== undefined;
  useEffect(() => {
    last.current?.scrollIntoView({ block: done ? "start" : "nearest" });
  }, [turns.length, done]);

  if (!turns.length) return <Welcome />;
  return (
    <div className="turns" role="log" aria-live="polite">
      {turns.map(({ id, text, answer }, i) => (
        <article key={id} ref={i === turns.length - 1 ? last : null} className={answer ? "" : "waiting"}>
          <Pair
            who="you"
            name={["You", "What the AI sees"]}
            left={answer ? <Real segments={answer.you_typed} /> : text}
            right={answer ? <Masked text={answer.ai_sees} /> : "Putting the mask on…"}
          />
          {answer?.steps.map((step, n) => <ToolCard key={n} step={step} />)}
          {answer && (
            <Pair who="ai" name={["AI", "What the AI wrote"]} left={<Real segments={answer.you_see} />} right={<Masked text={answer.ai_said} />} />
          )}
        </article>
      ))}
    </div>
  );
}
