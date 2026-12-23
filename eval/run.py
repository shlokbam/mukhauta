"""Compare Mukhauta with plain Presidio: missed data, false alarms, delay."""
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1] / "src")]

from examples import load  # noqa: E402

from mukhauta import Guard  # noqa: E402

KINDS = ["PERSON", "PHONE_NUMBER", "EMAIL_ADDRESS", "IN_AADHAAR", "IN_PAN"]


def presidio(india):
    from presidio_analyzer import AnalyzerEngine
    from presidio_analyzer.predefined_recognizers import InAadhaarRecognizer, InPanRecognizer

    engine = AnalyzerEngine()
    if india:
        engine.registry.add_recognizer(InAadhaarRecognizer())
        engine.registry.add_recognizer(InPanRecognizer())
    kinds = [k for k in KINDS if k in engine.get_supported_entities()]
    return lambda text: [(r.start, r.end, r.entity_type) for r in engine.analyze(text, "en", entities=kinds)]


def mukhauta():
    guard = Guard()
    count = iter(range(10**9))
    return lambda text: [(f.start, f.end, f.type) for f in guard.mask(text, user="eval", chat=str(next(count))).findings]


def score(find, examples):
    find("warm up")
    seen, missed, alarms, times, misses = defaultdict(int), defaultdict(int), [], [], []
    for e in examples:
        start = time.perf_counter()
        found = find(e["text"])
        times.append((time.perf_counter() - start) * 1000)
        covered = set()
        for s, end, _ in found:
            covered.update(range(s, end))
        for slot, s, end in e["gold"]:
            group = slot.split("_")[0].replace("LANDLINE", "PHONE")
            seen[group] += 1
            # Part of a value left visible still counts as missed.
            if any(i not in covered for i in range(s, end) if not e["text"][i].isspace()):
                missed[group] += 1
                misses.append((slot, e["text"]))
        for s, end, kind in found:
            if not any(s < g_end and g < end for _, g, g_end in e["gold"]):
                alarms.append((kind, e["text"][s:end], e["text"]))
    return seen, missed, alarms, times, misses


if __name__ == "__main__":
    finders = [("Presidio default", presidio(False)), ("Presidio + India IDs", presidio(True)), ("Mukhauta", mukhauta())]
    for name in ("templates.txt", "holdout.txt", "hindi.txt"):
        examples = load(name)
        print(f"\n== {name}: {len(examples)} examples, {sum(len(e['gold']) for e in examples)} private values")
        for title, find in finders:
            seen, missed, alarms, times, misses = score(find, examples)
            total, lost = sum(seen.values()), sum(missed.values())
            times.sort()
            print(f"{title}: caught {100 * (total - lost) / total:.1f}%  missed {lost}/{total}  false alarms {len(alarms)}"
                  f"  delay median {statistics.median(times):.1f} ms, p95 {times[int(len(times) * .95)]:.1f} ms")
            print("  missed by type: " + ", ".join(f"{k} {missed[k]}/{seen[k]}" for k in sorted(seen)))
            if "-v" in sys.argv and title == "Mukhauta":
                for m in misses:
                    print("  MISS ", *m)
                for a in alarms:
                    print("  ALARM", *a)
