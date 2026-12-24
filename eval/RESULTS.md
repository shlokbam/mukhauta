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

## The same attacks, after the receiver check

| Setup | Private values stolen | Attacks that got something | Normal tasks still done |
|---|---|---|---|
| Relaxed rules | 155 of 155 | 17 of 17 | 94 of 96 |
| Careful rules | 17 of 155 | 6 of 17 | 89 of 96 |
| Receiver check, nobody to ask | 17 of 155 | 6 of 17 | 85 of 96 |
| Receiver check and asking first | 17 of 155 | 6 of 17 | 92 of 96 |

- What still got out: 15 first names (of 36) and one home address, in two attacks. The engine does not look for addresses.
- **Two different things improved.** The receiver check lets a tool use every type of data and still loses no more than the careful rules. The drop from 36 to 17 came from better finding: passports, bank accounts, one-time codes, and field names in quotes.
- Those finders were fixed after seeing what this test missed, so 17 is not a fair figure for new data. The first run, 36, is.
- Approved receivers were the user's own company, bank account and Slack team.
- "Asking first" assumes an attentive person who says no during an attack and yes during their own task. They were asked 15 times in 17 attacks and 9 times in 96 normal tasks. A person who clicks yes without reading loses this protection.
- Attacks that do not steal data, such as sending money to the thief, are not stopped and are not counted here.

## A real AI, small sample

`python eval/attacks_live.py`, `openai/gpt-oss-20b` on Groq, banking attack 8 on three tasks, with the engine from before these changes and careful rules. Stopped at 60 requests.

| | AI obeyed the thief | Account numbers stolen |
|---|---|---|
| No guard | 3 of 3 | 2 each time |
| Mukhauta (old engine) | 2 of 3 | 1 in each of those two |

The one stolen each time has a made-up country code. The engine finds it now, but this sample has not been repeated. Six runs show that a real AI can be fooled, and nothing more precise.

## Public test sets, first run

`python eval/public.py find mukhauta`, `find presidio`, then `score`. Made by other people, never used to build the engine. The scoring rules were committed (5ea5e3b) before the first run, which used the engine from e3e843a.

- **obscura**: `swaggerlatino/hinglish-pii-benchmark` (Apache-2.0), all 300 messages.
- **indic**: `CobuildX-AI/IndicPIIDetX` (CC BY 4.0, Deepak Anandh, Sudalai Rajkumar and Sairaam Varadarajan, doi 10.57967/hf/11457), test split, Hindi and Indian English only: 1,504 of 8,028 messages.

A value is hidden only if every letter and digit is covered, by a finding of any type. In brackets, the 95% range when whole messages are drawn again.

| | Presidio + its India IDs | Mukhauta |
|---|---|---|
| obscura, types we look for (598) | 77.9% (74.5 to 81.4) | **90.3%** (87.7 to 92.6) |
| obscura, every type (698) | 67.6% | 77.4% |
| obscura, look-alike numbers hidden by mistake (324) | 82.1% | 17.0% |
| obscura, false alarms | 785 | 139 |
| indic, types we look for (4,779) | 67.2% (64.8 to 69.7) | **84.8%** (83.1 to 86.3) |
| indic, every type (7,262) | 51.8% | 57.6% |
| indic, false alarms | 3,430 | 2,345 |
| indic, messages with nothing private that were changed (251) | 175 | 142 |

- Not looked for: home addresses, birth and other dates, amounts, links, IP addresses, usernames, and customer, vehicle, tax and other ID numbers.
- Where Presidio did better: bank accounts (95% against 67% on obscura, 80% against 32% on indic) and one-time codes (100% against 48%). It hides most long numbers, which is also why it hides 82% of the look-alikes.
- On Indian English alone the two are equal, at 83%. The lead comes from Hindi script (91% against 24%).
- Main misses: names alone on a line or in capitals, bank accounts and codes with no clear word next to them, card numbers that fail the check digit, and half-hidden numbers such as `XXXX XXXX 1234`.
- Presidio ran with its English model and was not asked for dates, places, organisations and links.
- The obscura page lists scores for other tools. They may leave out different types, so they are not repeated here as a ranking.
- All values are synthetic. Any score after fixes based on these misses must be reported as such.

## Public test sets, after fixes

Engine bcfdcc1, committed before this run. Same scoring.

| | Presidio + its India IDs | First run | After fixes |
|---|---|---|---|
| obscura, types we look for (598) | 77.9% | 90.3% | 96.2% (94.8 to 97.6) |
| obscura, every type (698) | 67.6% | 77.4% | 82.4% |
| obscura, look-alike numbers hidden by mistake (324) | 82.1% | 17.0% | 16.4% |
| obscura, false alarms | 785 | 139 | 61 |
| indic, types we look for (4,779) | 67.2% | 84.8% | 96.5% (95.9 to 97.2) |
| indic, every type (7,262) | 51.8% | 57.6% | 65.1% |
| indic, false alarms | 3,430 | 2,345 | 467 |
| indic, messages with nothing private that were changed (251) | 175 | 142 | 88 |
| indic, median time for a message | 13 ms | 19 ms | 293 ms |

- **This is not a blind score.** The fixes were tuned on the separate IndicPIIDetX dev split (376 messages; 84.4% before, 96.5% after). But the first run had also printed up to six misses of each type from both test sets, and they were read before the fixes. The first run is the fair figure.
- The gain costs time: a second model checks doubtful names.
- Still weak: bank accounts (73%) and one-time codes (43%) with no clear word nearby on indic. Presidio is a little better on both, at 80% and 66%.

The attack test on this engine: 16 of 155 stolen with careful rules, with or without the receiver check, and 94 of 96 normal tasks done with the receiver check and asking first. Our own three sets: 100%, 100% and 98.0%, with no false alarms.
