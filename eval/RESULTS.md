# Results, 24 December 2026

Run with `python eval/run.py -v`. All data is made up. "Caught" means the whole value was hidden.

| Test set | Presidio default | Presidio + India IDs | Mukhauta |
|---|---|---|---|
| Main (237 examples, 249 values) | 49.8% caught, 49 false alarms | 71.5%, 59 | 99.6%, 1 |
| Held-out (91 examples, 102 values) | 47.1%, 18 | 61.8%, 20 | 99.0%, 5 |
| Hindi names, new (56 examples, 51 values) | 9.8%, 4 | 15.7%, 4 | 94.1%, 3 |

- On the first held-out set Mukhauta scored 83.3% before any fixes. That set has since guided fixes, so 99.0% is no longer a fair figure.
- The Hindi set was written before a Hindi model was chosen, and the model's cutoff was picked on the other two sets.
- The rules and all test sets have the same author, and many examples share a template. Outside data is still needed.
- Presidio ran with its English model only and has no UPI finder, so it is not built for much of this data.
- Delay on an Apple silicon Mac with 8 GB: about 2 ms in English, 12 ms for a short Hindi message, 340 ms for 400 Hindi words. The vault adds about 1 ms.
- Known gaps: some single first names, and a mistyped Aadhaar when the word "aadhaar" comes much later.
