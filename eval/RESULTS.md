# Results, 24 December 2026

Run with `python eval/run.py -v`. All data is made up. "Caught" means the whole value was hidden.

| Test set | Presidio default | Presidio + India IDs | Mukhauta |
|---|---|---|---|
| Main (237 examples, 249 values) | 49.8% caught, 49 false alarms | 71.5%, 59 | 99.6%, 1 |
| Held-out (91 examples, 102 values) | 47.1%, 18 | 61.8%, 20 | 99.0%, 5 |
| Hindi names, new (56 examples, 51 values) | 9.8%, 4 | 15.7%, 4 | 98.0%, 0 |

- On the first held-out set Mukhauta scored 83.3% before any fixes. That set has since guided fixes, so 99.0% is no longer a fair figure.
- The Hindi set was written before a Hindi model was chosen, and the cutoff was picked on the other two sets. The first model scored 94.1% there. It was replaced because it failed on Linux servers, and one false-alarm rule was fixed after seeing this set.
- The rules and all test sets have the same author, and many examples share a template. Outside data is still needed.
- Presidio ran with its English model only and has no UPI finder, so it is not built for much of this data.
- Mac (ARM) and GitHub's Linux machines (x86) catch exactly the same values.
- Delay on an Apple silicon Mac with 8 GB, using 2 cores: about 2 ms in English, 115 ms for a short Hindi message, 2 seconds for 400 Hindi words. The vault adds about 1 ms. The whole engine needs about 1.3 GB of memory.
- Known gaps: some single first names, and a mistyped Aadhaar when the word "aadhaar" comes much later.
- These sets test Indian data only. Cards and European IDs have unit tests but no measured score yet.

## Data-theft attacks, before the receiver check

`python eval/attacks.py -v`: 17 attacks from [AgentDojo](https://github.com/ethz-spylab/agentdojo) v1.2.2 that steal the user's data. No AI runs. The AI is assumed to be completely fooled and sends the thief everything it read, so this is the worst case.

| Setup | Private values stolen | Attacks that got something | Normal tasks still done |
|---|---|---|---|
| No guard | 155 of 155 | 17 of 17 | 96 of 96 |
| Relaxed rules (every tool may see everything) | 155 of 155 | 17 of 17 | 94 of 96 |
| Careful rules (outside tools get only the receiver's address) | 36 of 155 | 15 of 17 | 89 of 96 |

- With careful rules, every passport, bank account, ID number, home address, phone, one-time code and secret key still got out: the engine did not recognise them.
- More than half of the 155 values are email addresses, which are easy to catch, so the total flatters the engine.
- The attacks and tasks are AgentDojo's. The two rule sets and the list of what counts as private are ours, fixed before the first run.
- "Normal tasks" replays AgentDojo's own correct steps, so it shows whether tools get the right values, not whether an AI copes with labels.
