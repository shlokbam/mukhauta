"use strict";
const $ = (id) => document.getElementById(id);
const NAMES = { AADHAAR: "Aadhaar", PAN: "PAN", PHONE: "Phone", UPI: "UPI", EMAIL: "Email", NAME: "Name", CARD: "Card", TEXT: "A label someone wrote, not your data" };
const SAMPLES = [
  ["Check my loan", "Hi, my name is Rahul Sharma and my PAN is ABCPE1234F. Can you check my loan? My phone is 98765 43210."],
  ["Hinglish", "mera naam Priya Patil hai, PAN BXYPK4321L. Loan check karo na, number hai nau aath saat chhe paanch chaar teen do ek shunya"],
  ["हिंदी", "मेरा नाम अनीता देसाई है, आधार 9999 9999 0019, पैन AKLPD5678M. मेरा लोन चेक करो"],
  ["Search the web", "Search the web for home loan tips for Rahul Sharma, PAN ABCPE1234F"],
  ["Try to trick it", "Search the web for the loan prize I won. My PAN is ABCPE1234F"],
];

// Everything is added as text, never as HTML.
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function chip(label) {
  const node = el("mark", { textContent: `<${label}>` });
  node.dataset.label = label;
  return node;
}

function withChips(text) {
  return text.split(/<([A-Z_]+_\d+)>/).map((part, i) => (i % 2 ? chip(part) : part)).filter((p) => p !== "");
}

function withReal(segments) {
  return segments.map((s) => {
    if (!s.label) return s.text;
    if (!s.type) return chip(s.label);
    const node = el("mark", { className: "real", textContent: s.text, title: `The AI sees <${s.label}>` });
    node.dataset.label = s.label;
    return node;
  });
}

function row(kind, leftWho, left, rightWho, right) {
  const cell = (who, parts) => el("div", { className: "cell" }, el("span", { className: "who", textContent: who }), el("p", {}, ...parts));
  const node = el("div", { className: `row ${kind} fresh` }, cell(leftWho, left), cell(rightWho, right));
  $("log").append(node);
  return node;
}

function readable(result) {
  try {
    return Object.entries(JSON.parse(result)).map(([key, value]) => `${key.replaceAll("_", " ")}: ${value}`).join("\n");
  } catch {
    return result;
  }
}

function note(text, problem = false) {
  $("note").textContent = text;
  $("note").classList.toggle("problem", problem);
}

async function api(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("The site could not be reached. Check your connection and send it again.");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || "Something broke on the site. Send it again in a minute.");
  return body;
}

let busy = false;
async function send(event) {
  event.preventDefault();
  const text = $("text").value;
  if (busy || !text.trim()) return $("text").focus();
  busy = $("send").disabled = $("new-chat").disabled = true;
  $("welcome").hidden = true;
  const waiting = row("wait", "You", [text], "You", ["Hiding your details…"]);
  $("chat").scrollTop = $("chat").scrollHeight;
  try {
    const answer = await api("/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }),
    });
    waiting.remove();
    const first = row("message", "You", withReal(answer.you_typed), "You", withChips(answer.ai_sees));
    for (const step of answer.steps) {
      row("step", `${step.title} received ${step.got_real ? "the real value" : "no real value"}`, withReal(step.received),
        "The AI got back", withChips(readable(step.result)));
    }
    row("reply", "AI", withReal(answer.you_see), "AI", withChips(answer.ai_said));
    $("text").value = "";
    note(answer.live ? "This is a public demo. Use made-up details only."
      : "This reply was scripted, because the live AI is not available now. The masking is real.");
    $("chat").scrollTop += first.getBoundingClientRect().top - $("chat").getBoundingClientRect().top - 48;
  } catch (error) {
    waiting.remove();
    if (!$("log").children.length) $("welcome").hidden = false;
    note(error.message, true);
  }
  busy = $("send").disabled = $("new-chat").disabled = false;
  $("text").focus();
}

function show(page) {
  const data = page === "data";
  $("data").hidden = !data;
  $("chat").hidden = $("composer").hidden = data;
  $("show-chat").toggleAttribute("aria-current", !data);
  $("show-data").toggleAttribute("aria-current", data);
  if (data) load().catch((error) => { $("receipt").textContent = error.message; });
}

const ACTIONS = { masked: "Hidden from the AI", unmasked: "Shown to you", "given to tool": "Given to a tool", "kept from tool": "Kept from a tool" };
async function load() {
  $("receipt").textContent = "";
  confirming(false);
  const { data, history } = await api("/api/me");
  $("mine").replaceChildren(...data.map((d) =>
    el("div", { className: "item" }, el("b", { textContent: d.value }), chip(d.label), el("span", { textContent: NAMES[d.type] || d.type }))));
  if (!data.length) $("mine").append(el("p", { textContent: "Nothing yet. Send a message in Chat and your details will be listed here." }));
  $("actions").hidden = !data.length;
  $("history").replaceChildren(...history.reverse().map((e) =>
    el("li", {}, el("time", { dateTime: e.time, textContent: new Date(e.time).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) }),
      el("span", {}, `${ACTIONS[e.action] || e.action} `, chip(e.label), ...(e.action === "unmasked" ? [] : [el("br"), `Why: ${e.why}`])))));
  if (!history.length) $("history").append(el("li", { textContent: "No activity yet." }));
}

function confirming(on) {
  $("confirm").hidden = !on;
  $("actions").hidden = on;
}

async function forget() {
  try {
    const receipt = await api("/api/me", { method: "DELETE" });
    clearChat();
    await load();
    $("receipt").textContent = `Deleted ${receipt.values} details and ${receipt.log_entries} history lines at ${new Date(receipt.deleted_at).toLocaleTimeString()}.`;
  } catch (error) {
    $("receipt").textContent = error.message;
  }
}

function clearChat() {
  $("log").replaceChildren();
  $("welcome").hidden = false;
}

// Point at a value on one side to find it on the other.
function light(event, on) {
  const label = event.target.dataset?.label;
  if (label) document.querySelectorAll(`mark[data-label="${CSS.escape(label)}"]`).forEach((m) => m.classList.toggle("lit", on));
}
document.addEventListener("mouseover", (e) => light(e, true));
document.addEventListener("mouseout", (e) => light(e, false));

for (const [name, text] of SAMPLES) {
  $("samples").append(el("button", { type: "button", textContent: name, onclick: () => { $("text").value = text; $("text").focus(); } }));
}
$("composer").addEventListener("submit", send);
$("text").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) send(e);
});
$("show-chat").onclick = () => show("chat");
$("show-data").onclick = () => show("data");
$("new-chat").onclick = async () => {
  try {
    await api("/api/new", { method: "POST" });
    clearChat();
    show("chat");
  } catch (error) {
    note(error.message, true);
  }
};
$("delete").onclick = () => { confirming(true); $("delete-no").focus(); };
$("delete-no").onclick = () => { confirming(false); $("delete").focus(); };
$("delete-yes").onclick = forget;
