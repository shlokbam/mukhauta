"""Score Mukhauta and Presidio on test sets that other people made.

    python eval/public.py find mukhauta     # slow: run the finder, keep its answers in .data/public
    python eval/public.py find presidio
    python eval/public.py score [-v]        # fast: read the answers and print the tables

Add a set's name to use only that one: obscura, indic or indic-dev.

- obscura: huggingface.co/datasets/swaggerlatino/hinglish-pii-benchmark, Apache-2.0, all 300 messages
- indic: huggingface.co/datasets/CobuildX-AI/IndicPIIDetX, CC BY 4.0, the test split in Hindi and Indian English

The rule is obscura's own: a value leaks if any of its letters or digits is not covered, by a finding of any type.
"""
import json
import random
import sys
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "src")]
DATA = ROOT / ".data/public"
HUB = "https://huggingface.co/datasets/"
SOURCES = {
    "obscura": "swaggerlatino/hinglish-pii-benchmark/resolve/8441ad905b98ad859e7761fc18569edb5e73f0f9/data/test.jsonl",
    "indic": "CobuildX-AI/IndicPIIDetX/resolve/a7d99d195af917c885a9ba01da98a2427b8c7fdc/data/test.jsonl",
    # For studying mistakes. The test split above must only be scored, never studied.
    "indic-dev": "CobuildX-AI/IndicPIIDetX/resolve/a7d99d195af917c885a9ba01da98a2427b8c7fdc/data/dev.jsonl",
}
# Types that Mukhauta's India pack says it finds, in the words of each set. Fixed before the first run.
OURS = {
    "obscura": {"NAME", "PHONE", "AADHAAR", "PAN", "ACCOUNT", "EMAIL", "UPI", "OTP", "CARD", "CVV"},
    "indic": {"PERSON", "PHONE", "AADHAAR", "PAN", "BANK_ACCOUNT", "EMAIL", "UPI_ID", "SECRET", "PAYMENT_CARD", "PASSPORT"},
}
OURS["indic-dev"] = OURS["indic"]


def load(name):
    file = DATA / f"{name}.jsonl"
    if not file.is_file():
        DATA.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(HUB + SOURCES[name], file)
    rows = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
    if name == "obscura":
        return [{"id": r["id"], "group": r["slice"], "text": r["text"], "decoys": r["decoys"],
                 "values": [(e["type"], e["start"], e["end"]) for e in r["entities"]]} for r in rows]
    return [{"id": r["id"], "group": f"{r['language']} {r['style']}", "text": r["text"], "decoys": [],
             "values": [(s["label"], s["start"], s["end"]) for s in r["spans"]]} for r in rows if r["language"] in ("hi", "en")]


def finder(system):
    if system == "mukhauta":
        from mukhauta import Guard

        guard, count = Guard(), iter(range(10**9))
        return lambda text: [(f.type, f.start, f.end) for f in guard.mask(text, user="eval", chat=str(next(count))).findings]
    from presidio_analyzer import AnalyzerEngine
    from presidio_analyzer import predefined_recognizers as known

    engine = AnalyzerEngine()
    for name in ("InAadhaarRecognizer", "InPanRecognizer", "InPassportRecognizer"):
        if hasattr(known, name):
            engine.registry.add_recognizer(getattr(known, name)())
    # Not asked for dates, places and links: Mukhauta does not look for them either.
    kinds = [k for k in engine.get_supported_entities() if k not in ("DATE_TIME", "LOCATION", "NRP", "URL", "ORGANIZATION")]
    return lambda text: [(r.entity_type, r.start, r.end) for r in engine.analyze(text, "en", entities=kinds)]


def answers(system, name):
    file = DATA / f"{name}.{system}.jsonl"
    if not file.is_file():
        return {}
    return {a["id"]: a for a in map(json.loads, file.read_text(encoding="utf-8").splitlines())}


def find(system, names):
    detect = None
    for name in names:
        rows, done = load(name), answers(system, name)
        with (DATA / f"{name}.{system}.jsonl").open("a", encoding="utf-8") as out:
            for i, row in enumerate(rows):
                if row["id"] in done:
                    continue
                if detect is None:
                    detect = finder(system)
                    detect("warm up, अनीता")
                start = time.perf_counter()
                found = detect(row["text"])
                out.write(json.dumps({"id": row["id"], "ms": (time.perf_counter() - start) * 1000, "found": found}) + "\n")
                if i % 200 == 0:
                    out.flush()
                    print(system, name, i, "of", len(rows), flush=True)
    print("done", system, flush=True)


def _shown(text, start, end, covered):
    """Is any letter or digit of this part still visible?"""
    return any(text[i].isalnum() and i not in covered for i in range(start, end))


def judge(name, rows, found):
    """One line of counts for every message."""
    out = []
    for row in rows:
        spans, text = found[row["id"]]["found"], row["text"]
        covered = {i for _, s, e in spans for i in range(s, e)}
        out.append({
            "row": row, "leaks": [(kind, s, e) for kind, s, e in row["values"] if _shown(text, s, e, covered)],
            "decoys_hidden": sum(any(i in covered and text[i].isalnum() for i in range(d["start"], d["end"])) for d in row["decoys"]),
            "false": [(k, text[s:e]) for k, s, e in spans if not any(s < b and a < e for _, a, b in row["values"])],
        })
    return out


def rate(judged, kinds):
    values = sum(kind in kinds for j in judged for kind, *_ in j["row"]["values"])
    return sum(kind in kinds for j in judged for kind, *_ in j["leaks"]), values


def interval(judged, kinds, rounds=1000):
    """95% range when whole messages are drawn again."""
    pairs = [rate([j], kinds) for j in judged]
    pick = random.Random(7)
    shares = sorted(1 - sum(a for a, _ in s) / max(1, sum(b for _, b in s))
                    for s in (pick.choices(pairs, k=len(pairs)) for _ in range(rounds)))
    return f"{shares[25]:.1%} to {shares[-26]:.1%}"


def score(show, names):
    for name in names:
        rows = load(name)
        everything = {kind for r in rows for kind, *_ in r["values"]}
        print(f"\n== {name}: {len(rows)} messages, {sum(len(r['values']) for r in rows)} private values")
        for system in ("mukhauta", "presidio"):
            found = answers(system, name)
            if any(r["id"] not in found for r in rows):
                print(f"{system}: not finished")
                continue
            judged = judge(name, rows, found)
            (a, b), (c, d) = rate(judged, OURS[name]), rate(judged, everything)
            clean = [j for j in judged if not j["row"]["values"]]
            ms = sorted(found[r["id"]]["ms"] for r in rows)
            print(f"{system}: hidden, types we look for {1 - a / b:.1%} ({b - a}/{b}, {interval(judged, OURS[name])}); every type {1 - c / d:.1%} ({d - c}/{d})")
            decoys = sum(len(r["decoys"]) for r in rows)
            if decoys:
                print(f"   look-alike numbers hidden by mistake {sum(j['decoys_hidden'] for j in judged) / decoys:.1%} of {decoys}")
            print(f"   false alarms {sum(len(j['false']) for j in judged)}; messages with nothing private that were changed "
                  f"{sum(bool(j['false']) for j in clean)}/{len(clean)}; median {ms[len(ms) // 2]:.0f} ms, p95 {ms[int(len(ms) * .95)]:.0f} ms")
            by_kind, by_group = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
            for j in judged:
                for i, part in enumerate((j["row"]["values"], j["leaks"])):
                    for kind, *_ in part:
                        by_kind[kind][i] += 1
                        if kind in OURS[name]:
                            by_group[j["row"]["group"]][i] += 1
            for title, table in (("by type", by_kind), ("by kind of text", by_group)):
                print(f"   {title}: " + ", ".join(f"{k}{'' if title != 'by type' or k in OURS[name] else '*'} {1 - miss / n:.0%} of {n}"
                                                   for k, (n, miss) in sorted(table.items(), key=lambda x: -x[1][0])))
            if show and system == "mukhauta":
                seen = defaultdict(int)
                for j in judged:
                    for kind, s, e in j["leaks"]:
                        seen[kind] += 1
                        if kind in OURS[name] and seen[kind] <= 6:
                            t = j["row"]["text"]
                            print(f"     MISS {kind}: ...{t[max(0, s - 45):s]}[[{t[s:e]}]]{t[e:e + 20]}".replace("\n", " / "))


if __name__ == "__main__":
    chosen = [name for name in SOURCES if name in sys.argv] or ["obscura", "indic"]
    if sys.argv[1:2] == ["find"] and sys.argv[2:3] in (["mukhauta"], ["presidio"]):
        find(sys.argv[2], chosen)
    elif sys.argv[1:2] == ["score"]:
        score("-v" in sys.argv, chosen)
    else:
        sys.exit(__doc__)
