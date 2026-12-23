import { useEffect, useState } from "react";
import { forgetMe, mine, type Mine } from "./api";
import { Label } from "./Text";

const TYPES: Record<string, string> = {
  AADHAAR: "Aadhaar", PAN: "PAN", PHONE: "Phone", UPI: "UPI", EMAIL: "Email", NAME: "Name", CARD: "Card", SECRET: "Password or key",
  TEXT: "A label someone wrote, not your data",
};
const ACTIONS: Record<string, string> = {
  masked: "Hidden from the AI", unmasked: "Shown to you", "given to tool": "Given to a tool", "kept from tool": "Kept from a tool",
};
const clock = (time: string) => new Date(time).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

export function MyData({ onForgotten }: { onForgotten: () => void }) {
  const [held, setHeld] = useState<Mine>();
  const [asking, setAsking] = useState(false);
  const [message, setMessage] = useState("");
  const load = () => mine().then(setHeld, (error: Error) => setMessage(error.message));
  useEffect(() => { load(); }, []);

  async function forget() {
    try {
      const receipt = await forgetMe();
      setMessage(`Deleted ${receipt.values} details and ${receipt.log_entries} history lines at ${clock(receipt.deleted_at)}.`);
      onForgotten();
    } catch (error) {
      setMessage((error as Error).message);
    }
    setAsking(false);
    load();
  }

  return (
    <div className="data">
      <section className="mine">
        <h1>What we hold about you</h1>
        <p role="status" className="receipt">{message}</p>
        {held && !held.data.length && !message && <p>Nothing yet. Send a message in Chat and your details will be listed here.</p>}
        <ul>
          {held?.data.map((item, i) => (
            <li key={i}><span className="value">{item.value}</span><Label name={item.label} /><span className="type">{TYPES[item.type] ?? item.type}</span></li>
          ))}
        </ul>
        {!!held?.data.length && (asking ? (
          <div className="ask">
            <p>This removes your details, your chat and this history. It cannot be undone.</p>
            <button className="primary" onClick={forget}>Yes, delete my data</button>
            <button className="plain" autoFocus onClick={() => setAsking(false)}>Keep my data</button>
          </div>
        ) : (
          <div className="ask">
            <a className="plain" href="/api/me/export" download="my-data.json">Download my data</a>
            <button className="primary" onClick={() => setAsking(true)}>Delete my data</button>
          </div>
        ))}
      </section>
      <section className="theirs">
        <h1>What was done with it</h1>
        <p>This history never contains a real value.</p>
        <ol>
          {held?.history.toReversed().map((line, i) => (
            <li key={i}>
              <time dateTime={line.time}>{clock(line.time)}</time>
              <span>{ACTIONS[line.action] ?? line.action} <Label name={line.label} />{line.action !== "unmasked" && <small>Why: {line.why}</small>}</span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
