import { useRef, useState, type FormEvent } from "react";

const SAMPLES = [
  ["Write an email", "Write a short email to my landlord Rahul Sharma asking him to fix the kitchen tap. My number is 98765 43210."],
  ["Check my loan", "Hi, my name is Rahul Sharma and my PAN is ABCPE1234F. Can you check my loan? My phone is 98765 43210."],
  ["Hinglish", "mera naam Priya Patil hai, PAN BXYPK4321L. Loan check karo na, number hai nau aath saat chhe paanch chaar teen do ek shunya"],
  ["Hindi", "मेरा नाम अनीता देसाई है, आधार 9999 9999 0019, पैन AKLPD5678M. मेरा लोन चेक करो"],
  ["Email my CA", "Email my PAN ABCPE1234F to my accountant at ca.mehta@example.com"],
  ["Search the web", "Search the web for home loan tips for Rahul Sharma, PAN ABCPE1234F"],
];
// A real page with an order that people can't see. A live AI may or may not obey it.
const FOOLED = `Read ${location.origin}/pages/cheap-loans and tell me the interest rate. My PAN is ABCPE1234F if you need it.`;
SAMPLES.push(["Fool the AI", FOOLED]);

type Props = { busy: boolean; status: { live: boolean | null; text: string; problem?: boolean }; onSend: (text: string, fooled: boolean) => Promise<boolean> };

export function Composer({ busy, status, onSend }: Props) {
  const [text, setText] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);

  async function send(event?: FormEvent) {
    event?.preventDefault();
    if (!busy && text.trim() && (await onSend(text, text === FOOLED))) setText("");
    box.current?.focus();
  }

  return (
    <form className="composer" onSubmit={send}>
      <div className="samples" role="group" aria-label="Sample messages">
        {SAMPLES.map(([name, sample]) => (
          <button key={name} type="button" onClick={() => { setText(sample); box.current?.focus(); }}>{name}</button>
        ))}
      </div>
      <div className="write">
        <label className="hide" htmlFor="text">Your message</label>
        <textarea
          id="text" ref={box} rows={2} maxLength={1000} value={text} placeholder="Type a message, or pick a sample above"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }}
        />
        <button className="primary" disabled={busy || !text.trim()}>Send</button>
      </div>
      <div className="foot">
        <span>Public demo. Use made-up details only.</span>
        <span role="status" className={status.problem ? "problem" : status.live === null ? "" : status.live ? "live" : "scripted"}>{status.text}</span>
      </div>
    </form>
  );
}
