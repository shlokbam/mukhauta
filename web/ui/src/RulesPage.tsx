import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { rules as load, saveRules, type Rules, type RulesInfo } from "./api";
import { TYPES } from "./names";

const HIDE = ["AADHAAR", "PAN", "PHONE", "EMAIL", "NAME", "UPI", "CARD", "ACCOUNT", "PASSPORT", "SECRET"];
const same = (a: Rules, b: Rules) => JSON.stringify(a) === JSON.stringify(b);

function Check({ on, set, disabled, children }: { on: boolean; set: (on: boolean) => void; disabled?: boolean; children: ReactNode }) {
  return <label className="check"><input type="checkbox" checked={on} disabled={disabled} onChange={(e) => set(e.target.checked)} />{children}</label>;
}

function Kinds({ from, chosen, set }: { from: string[]; chosen: string[]; set: (kinds: string[]) => void }) {
  return (
    <div className="kinds">
      {from.map((kind) => (
        <Check key={kind} on={chosen.includes(kind)} set={(on) => set(HIDE.filter((k) => (k === kind ? on : chosen.includes(k))))}>{TYPES[kind]}</Check>
      ))}
    </div>
  );
}

function Approved({ list, set }: { list: string[]; set: (list: string[]) => void }) {
  const [text, setText] = useState("");
  function add() {
    const entry = text.trim().toLowerCase();
    if (entry && !list.includes(entry)) set([...list, entry]);
    setText("");
  }
  return (
    <>
      <ul className="approved">
        {list.map((entry) => (
          <li key={entry}>{entry}<button type="button" aria-label={`Remove ${entry}`} onClick={() => set(list.filter((e) => e !== entry))}>Remove</button></li>
        ))}
        {!list.length && <li className="none">Nobody is approved.</li>}
      </ul>
      <div className="add">
        <label className="hide" htmlFor="approve">Address to approve</label>
        <input id="approve" value={text} maxLength={100} placeholder="ca.mehta@example.com or @mybank.example" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} />
        <button type="button" className="plain" disabled={!text.trim() || list.length >= 10} onClick={add}>Add</button>
      </div>
    </>
  );
}

export function RulesPage() {
  const [info, setInfo] = useState<RulesInfo>();
  const [rules, setRules] = useState<Rules>();
  const [problem, setProblem] = useState("");
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    load().then((i) => { setInfo(i); setRules(i.rules); }).catch((e: Error) => setProblem(e.message));
  }, []);
  if (!info || !rules) return <div className="data"><section className="mine"><p role="status">{problem || "Loading…"}</p></section></div>;

  const change = (part: Partial<Rules>) => { setRules({ ...rules, ...part }); setProblem(""); };
  const changed = !same(rules, info.rules);

  async function save(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    try {
      await saveRules(rules!);
      sessionStorage.setItem("saved", "yes");
      location.hash = "";
      location.reload(); // a clean start, so the new rules apply to everything on screen
    } catch (error) {
      setProblem((error as Error).message);
      setSaving(false);
    }
  }

  return (
    <form className="data rules" onSubmit={save}>
      <section className="mine">
        <h1>Your rules</h1>
        <p>Change how Mukhauta behaves. The AI can't change these.</p>

        <fieldset>
          <legend>Hide from the AI</legend>
          <Kinds from={HIDE} chosen={rules.hide} set={(hide) => change({ hide })} />
        </fieldset>

        <fieldset>
          <legend>Loan checker</legend>
          <Check on={rules.loan_gets_pan} set={(loan_gets_pan) => change({ loan_gets_pan })}>May use your real PAN</Check>
        </fieldset>

        <fieldset>
          <legend>Web search</legend>
          <Check on={rules.search_gets_names} set={(search_gets_names) => change({ search_gets_names })}>May search for real names</Check>
        </fieldset>

        <fieldset>
          <legend>Email</legend>
          <p>What it may send</p>
          <Kinds from={HIDE.filter((k) => rules.hide.includes(k))} chosen={rules.email_may_send} set={(email_may_send) => change({ email_may_send })} />
          <p>Approved receivers</p>
          <Approved list={rules.approved} set={(approved) => change({ approved })} />
          <p>For anyone else</p>
          <div className="kinds">
            <label className="check"><input type="radio" name="new" checked={rules.new_receiver === "ask"} onChange={() => change({ new_receiver: "ask" })} />Ask me first</label>
            <label className="check"><input type="radio" name="new" checked={rules.new_receiver === "keep"} onChange={() => change({ new_receiver: "keep" })} />Never send my details</label>
          </div>
        </fieldset>
      </section>

      <section className="theirs">
        <h1>The file behind them</h1>
        <p>A developer writes the same rules in a file like this.{changed && " Save to update it."}</p>
        <pre className={changed ? "old" : ""}>{info.file}</pre>
      </section>

      <div className="savebar">
        <p role="status" className={problem ? "problem" : ""}>
          {problem || (changed ? "You have changes that are not saved. Saving starts a new chat." : "These rules are in use.")}
        </p>
        <button type="button" className="plain" disabled={saving || same(rules, info.defaults)} onClick={() => change(info.defaults)}>Use the defaults</button>
        <button className="primary" disabled={saving || !changed}>{saving ? "Saving…" : "Save and refresh"}</button>
      </div>
    </form>
  );
}
