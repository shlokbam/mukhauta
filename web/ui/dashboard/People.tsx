import { useState, type FormEvent } from "react";
import { call, type Item, type Receipt } from "../src/api";
import { Label } from "../src/Text";
import { TYPES } from "../src/names";

export type Person = { code: string; values: number; last_seen: string | null };
type Props = { people: Person[]; when: (time: string) => string; onChange: () => void };

export function People({ people, when, onChange }: Props) {
  const [user, setUser] = useState("");
  const [found, setFound] = useState<string | null>(null);
  const [message, setMessage] = useState("");

  async function find(event: FormEvent) {
    event.preventDefault();
    setFound(null);
    try {
      const { person } = await call<{ person: string | null }>("/api/find", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ user }),
      });
      setFound(person);
      setMessage(person ? "" : "Nothing is stored for that user ID.");
    } catch (error) {
      setMessage((error as Error).message);
    }
  }

  const shown = found ? people.filter((p) => p.code === found) : people.slice(0, 50);
  return (
    <>
      <h2>People</h2>
      <p>User IDs are not stored in readable form, so each person has a code.</p>
      <form className="find" onSubmit={find}>
        <label className="hide" htmlFor="user">User ID from your app</label>
        <input id="user" value={user} placeholder="Find by your app's user ID" onChange={(e) => { setUser(e.target.value); setFound(null); setMessage(""); }} />
        <button className="plain" disabled={!user}>Find</button>
      </form>
      <p role="status" className="receipt">{message}</p>
      <ul>
        {shown.map((person) => (
          <One key={person.code} person={person} when={when} onDeleted={(text) => { setFound(null); setMessage(text); onChange(); }} />
        ))}
      </ul>
      {!found && people.length > shown.length && <p>{people.length - shown.length} more. Use Find to reach them.</p>}
    </>
  );
}

function One({ person, when, onDeleted }: { person: Person; when: Props["when"]; onDeleted: (message: string) => void }) {
  const [data, setData] = useState<Item[]>();
  const [asking, setAsking] = useState(false);
  const [history, setHistory] = useState(false);
  const [problem, setProblem] = useState("");
  const name = person.code.slice(0, 6);
  const fail = (error: Error) => setProblem(error.message);

  const show = () => (data ? setData(undefined) : call<{ data: Item[] }>(`/api/people/${person.code}`).then((r) => setData(r.data), fail));
  const forget = () =>
    call<Receipt>(`/api/people/${person.code}?history=${history}`, { method: "DELETE" }).then(
      (r) => onDeleted(`Deleted person ${name}: ${r.values} values${history ? ` and ${r.log_entries} history lines` : ""}.`), fail);

  return (
    <li className="person">
      <span className="value">Person {name}</span>
      <span className="type">{person.values} {person.values === 1 ? "value" : "values"}{person.last_seen && `, last seen ${when(person.last_seen)}`}</span>
      <span className="actions">
        <button className="plain" aria-expanded={!!data} onClick={show}>{data ? "Hide values" : "Show values"}</button>
        <button className="plain" onClick={() => setAsking(!asking)}>Delete</button>
      </span>
      {problem && <p className="problem">{problem}</p>}
      {data && (
        <dl className="held">
          {data.map((item, i) => <div key={i}><dt><Label name={item.label} /></dt><dd>{item.value} <small>{TYPES[item.type] ?? item.type}</small></dd></div>)}
        </dl>
      )}
      {asking && (
        <div className="ask">
          <p>This destroys the person's key, so their values can never be read again. It cannot be undone.</p>
          <label><input type="checkbox" checked={history} onChange={(e) => setHistory(e.target.checked)} /> Also remove their history. It has labels only, and some laws ask you to keep it.</label>
          <button className="primary" onClick={forget}>Delete person {name}</button>
          <button className="plain" autoFocus onClick={() => setAsking(false)}>Keep</button>
        </div>
      )}
    </li>
  );
}
