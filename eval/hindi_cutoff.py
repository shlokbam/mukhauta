"""Choose the Hindi model's cutoff on the older sets, then show it on hindi.txt."""
import platform
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1] / "src")]

from examples import load  # noqa: E402

from mukhauta.names import HindiNames  # noqa: E402

finder = HindiNames()
finder._CUTOFF = 0.05
sets = {"choose on": [e for n in ("templates.txt", "holdout.txt") for e in load(n) if e["language"] == "hi"],
        "check on": load("hindi.txt")}
print(platform.machine())
found_in = {title: [finder(e["text"]) for e in examples] for title, examples in sets.items()}
for cutoff in (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6):
    for title, examples in sets.items():
        missed = alarms = total = 0
        for e, found in zip(examples, found_in[title]):
            found = [f for f in found if f.score >= cutoff]
            people = [(s, end) for slot, s, end in e["gold"] if slot.startswith("NAME")]
            total += len(people)
            missed += sum(not any(f.start <= s and end <= f.end for f in found) for s, end in people)
            alarms += sum(not any(f.start < end and s < f.end for _, s, end in e["gold"]) for f in found)
        print(f"  cutoff {cutoff}: {title}: missed {missed}/{total}, false alarms {alarms}")
