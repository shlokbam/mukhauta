import { useCallback, useEffect, useState } from "react";
import { call, type LogLine } from "../src/api";
import { ACTIONS, TYPES } from "../src/names";
import { Label } from "../src/Text";
import { People, type Person } from "./People";

type Line = LogLine & { id: number; person: string; app: string; tool: string };
type Overview = {
  apps: string[];
  hidden: { type: string; times: number }[];
  tools: { tool: string; real: number; labels: number }[];
  people: Person[];
  log: Line[];
};

const PART = 100; // lines in one answer from the server

const when = (time: string) => {
  const date = new Date(time);
  const clock = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return date.toDateString() === new Date().toDateString() ? clock : `${date.toLocaleDateString([], { day: "numeric", month: "short" })}, ${clock}`;
};
const times = (n: number) => `${n.toLocaleString()} ${n === 1 ? "time" : "times"}`;

function what(line: Line) {
  if (line.action === "given to tool") return <>{line.tool} got the real <Label name={line.label} /></>;
  if (line.action === "kept from tool") return <>{line.tool} got only the label <Label name={line.label} /></>;
  return <>{line.action === "unmasked" ? "Shown to the user" : ACTIONS[line.action] ?? line.action} <Label name={line.label} /></>;
}

export function Dashboard() {
  const [app, setApp] = useState("");
  const [seen, setSeen] = useState<Overview>();
  const [lines, setLines] = useState<Line[]>([]);
  const [moreToLoad, setMoreToLoad] = useState(false);
  const [problem, setProblem] = useState("");

  const load = useCallback(async () => {
    try {
      const next = await call<Overview>(`/api/overview?app=${encodeURIComponent(app)}`);
      setSeen(next);
      const oldest = next.log.at(-1)?.id ?? 0;
      setLines((all) => {
        // Join the new lines to the ones already shown, unless so much happened that there is a gap.
        const joined = all.length > 0 && all[0].id >= oldest;
        if (!joined) setMoreToLoad(next.log.length === PART);
        return joined ? [...next.log.filter((line) => line.id > all[0].id), ...all] : next.log;
      });
      setProblem("");
    } catch (error) {
      setProblem((error as Error).message);
    }
  }, [app]);

  useEffect(() => {
    let stopped = false;
    let timer = 0;
    // The next check waits for the last one, and a hidden tab does not ask.
    const again = async () => {
      if (!document.hidden) await load();
      if (!stopped) timer = window.setTimeout(again, 3000);
    };
    again();
    return () => { stopped = true; clearTimeout(timer); };
  }, [load]);

  function pick(name: string) {
    setApp(name);
    setSeen(undefined);
    setLines([]);
  }

  async function more() {
    try {
      const { log } = await call<{ log: Line[] }>(`/api/log?app=${encodeURIComponent(app)}&before=${lines.at(-1)!.id}`);
      setLines((all) => [...all, ...log]);
      setMoreToLoad(log.length === PART);
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  const empty = seen && !seen.log.length && !seen.people.length;
  return (
    <>
      <header>
        <a className="brand" href="/" aria-label="Mukhauta dashboard"><img src="/assets/logo.svg" alt="" />Mukhauta</a>
        <nav aria-label="Apps">
          <button aria-current={app === "" ? "page" : undefined} onClick={() => pick("")}>All apps</button>
          {seen?.apps.map((name) => (
            <button key={name} aria-current={app === name ? "page" : undefined} onClick={() => pick(name)}>{name}</button>
          )) ?? (app && <button aria-current="page">{app}</button>)}
        </nav>
      </header>
      <main>
        <div className="data">
          <section className="mine">
            <p role="status" className="problem">{problem}</p>
            <h1>Hidden from the AI</h1>
            {empty && <p>Nothing yet. Run an agent that uses Guard.local, and it will show up here by itself.</p>}
            <dl>
              {seen?.hidden.map((row) => <div key={row.type}><dt>{TYPES[row.type] ?? row.type}</dt><dd>{times(row.times)}</dd></div>)}
            </dl>
            {!!seen?.tools.length && (
              <>
                <h2>What tools received</h2>
                <table>
                  <thead><tr><th>Tool</th><th>Real value</th><th>Label only</th></tr></thead>
                  <tbody>
                    {seen.tools.map((row) => <tr key={row.tool}><th scope="row">{row.tool}</th><td>{row.real}</td><td>{row.labels}</td></tr>)}
                  </tbody>
                </table>
              </>
            )}
            {!!seen?.people.length && <People people={seen.people} when={when} onChange={load} />}
          </section>
          <section className="theirs">
            <h1>Activity</h1>
            <p>Updates by itself. It never contains a real value.</p>
            <ol>
              {lines.map((line) => (
                <li key={line.id}>
                  <time dateTime={line.time}>{when(line.time)}</time>
                  <span>
                    {what(line)}
                    <small>{line.action === "masked" ? `Why: ${line.why}. ` : ""}{line.app && !app ? `App: ${line.app}. ` : ""}<span className="code">Person {line.person.slice(0, 6)}</span></small>
                  </span>
                </li>
              ))}
            </ol>
            {moreToLoad && <button className="plain more" onClick={more}>Show older activity</button>}
          </section>
        </div>
      </main>
    </>
  );
}
