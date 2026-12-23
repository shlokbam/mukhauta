# Results, 23 December 2026

Run with `python eval/run.py -v`. All data is made up. "Caught" means the whole value was hidden.

| Test set | Presidio default | Presidio + India IDs | Mukhauta |
|---|---|---|---|
| Main (237 examples, 249 values) | 49.8% caught, 49 false alarms | 71.5%, 59 | 98.4%, 1 |
| Held-out (91 examples, 102 values) | 47.1%, 18 | 61.8%, 20 | 93.1%, 5 |

- Mukhauta scored **83.3%** on the held-out set before the fixes that followed the first run. That is the fairest number.
- The rules and both test sets have the same author, and many examples share a template. Outside data is still needed.
- Presidio has no UPI finder, so all UPI values count as missed for it.
- Known gaps: names in Hindi script unless introduced ("मेरा नाम ..."), and some single first names.
