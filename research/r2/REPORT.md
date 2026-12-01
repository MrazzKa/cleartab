# R2 pilot: can a language model check a medical bill? (2026-11-02, exploratory)

**Status:** the pilot (Groq, 2026-11-02) and the Jetstream2 rerun of its cases are exploratory. The confirmatory run
(new seed 20261111, plan committed before the cases were generated) is below: **H4 not supported** on detection.

## Design
- **Cases** (`python -m research.r2.cases`, seed 20261102): 100 synthetic pairs of an explanation of benefits (EOB)
  and a hospital statement for an in-network outpatient visit at Banner - University Medical Center Tucson with
  Blue Cross Blue Shield of Arizona. Allowed amounts are drawn inside the rates the hospital published for that
  insurer. 20 cases are clean; 80 carry one planted error, 10 of each kind: payment not subtracted, balance
  billing, duplicate charge, charge not on the EOB, units above the CMS medically unlikely edit (73721, limit 3),
  NCCI code pair (45380 with 45378, modifier indicator 0), EOB arithmetic error, allowed amount above the published
  rate. Every statement adds up (charges - insurance - contractual adjustment - patient payments = amount due), as
  real statements do. No real patient data.
- **Conditions** (`python -m research.r2.run`):
  - A: the ClearTab rule engine on the exact structured case, with the published prices from the database.
  - B: a language model reads both documents as text and answers in JSON (error or not, which kinds, the correct
    amount due). The prompt gives the published rates for the four services and the MUE limit, so the models have
    the same reference facts as the rules (they are not told the NCCI pair). Models: `openai/gpt-oss-120b`,
    `openai/gpt-oss-20b`, `qwen/qwen3.8-27b` (open weights, Groq, temperature 0; qwen with reasoning off and 600
    output tokens because of the free tier's output limit).
  - C: `qwen/qwen3.8-27b` reads rendered images of the two documents (`node research/r2/render.cjs`) into fields
    with the ClearTab reader (billcheck/reader.py), then the rule engine checks them. 40 cases (4 per error kind,
    8 clean) because of the free tier's limits.
  - D (added 2026-11-10): ClearTab's local reader (billcheck/local_reader.py) reads the EOB image and the bill
    image separately with text recognition on the same machine (RapidOCR, PP-OCRv4 detection + PP-OCRv6
    recognition, ONNX on CPU) and fixed layout rules (money columns from rows with the same number of amounts,
    headers from the text above each column, the same column rules as the model reader); the rule engine then
    checks what was copied. No language model and no outside service. All 100 cases.
- **Scores**: errors caught (sensitivity), clean bills passed (specificity), the main error kind named, and the
  correct amount due within $1.

## Results
| Condition | Errors caught | Clean passed | Kind named | Amount due right |
|---|---|---|---|---|
| A ClearTab rules | 100% (80/80) | 100% (20/20) | 100% | 100% |
| B gpt-oss-120b | 84% | 95% | 83% | 71% |
| B gpt-oss-20b | 63% | 85% | 64% | 69% |
| B qwen3.8-27b | 43% | 100% | 54% | 58% |
| C qwen3.8-27b reads images + rules, **12 of 40 so far** | 10 of 10 | 2 of 2 | 10 of 12 | 12 of 12 |
| D local text recognition + rules (no model) | 100% (80/80) | 100% (20/20) | 100% | 100% |

By error kind (caught and named; of 10, clean of 20):

| Error | gpt-oss-120b | gpt-oss-20b | qwen3.8-27b |
|---|---|---|---|
| Payment not subtracted | 1 | 0 | 0 |
| Balance billing | 9 | 8 | 7 |
| Duplicate charge | 10 | 9 | 10 |
| Charge not on the EOB | 9 | 8 | 6 |
| Units above MUE | 10 | 9 | 6 |
| NCCI code pair | 7 | 0 | 0 |
| EOB arithmetic | 8 | 4 | 0 |
| Allowed above published rate | 10 | 9 | 5 |
| Clean (no false alarm) | 19 of 20 | 17 of 20 | 20 of 20 |

Condition C stopped at 12 of 40 cases on 2026-11-02: the free tier allows 200,000 qwen tokens per day and each
image pair uses about 3,500. Rerun `python -m research.r2.run --conditions A,C` the next day to complete it (cached
reads are kept). In the 12 cases read so far the totals on both documents were read exactly in all 12; both missed
kinds are NCCI pairs, where a misread line changed which codes the rules saw.

Condition D read every total on both documents exactly in all 100 cases (`read_totals_exact` 1.0) and found all
eight error kinds, 10 of 10 each, including units above the MUE limit (the units column is located by its header).
A first run that did not read the units column missed all 10 MUE cases (90% overall); the result above is after
that fix, so D is also exploratory until the confirmatory run on new cases.

## Jetstream2 rerun on the pilot cases (2026-11-11, exploratory)
Same 100 cases, same prompt, temperature 0, through Jetstream2 Inference (Indiana University, ACCESS allocation;
`python -m research.r2.run --provider jetstream --conditions A,B,C`). Default model settings: no reasoning cap and
no output limit, unlike the Groq free tier. Condition C ran on all 100 cases with `gemma-4-31b-it` reading the
images. All 400 model answers parsed; no request failed.

| Condition | Errors caught | Clean passed | Kind named | Amount due right |
|---|---|---|---|---|
| A ClearTab rules | 100% (80/80) | 100% (20/20) | 100% | 100% |
| B gpt-oss-120b | 84% (67/80) | 95% (19/20) | 84% | 82% |
| B gemma-4-31b-it | 88% (70/80) | 65% (13/20) | 73% | 94% |
| B qwen-3.8-27b | 99% (79/80) | 100% (20/20) | 98% | 86% |
| C gemma-4-31b-it reads images + rules | 100% (80/80) | 100% (20/20) | 100% | 100% |

By error kind (caught and named; of 10, clean of 20):

| Error | gpt-oss-120b | gemma-4-31b-it | qwen-3.8-27b |
|---|---|---|---|
| Payment not subtracted | 3 | 9 | 8 |
| Balance billing | 10 | 8 | 10 |
| Duplicate charge | 10 | 10 | 10 |
| Charge not on the EOB | 10 | 10 | 10 |
| Units above MUE | 10 | 10 | 10 |
| NCCI code pair | 7 | 0 | 10 |
| EOB arithmetic | 5 | 4 | 10 |
| Allowed above published rate | 10 | 9 | 10 |
| Clean (no false alarm) | 19 of 20 | 13 of 20 | 20 of 20 |

What changed against the Groq pilot:
- qwen went from 43% to 99% of errors caught. The pilot ran it with reasoning off and 600 output tokens to stay
  inside the free tier; with default settings it catches almost every planted error. The pilot understated it, as
  the limits section warned.
- gpt-oss-120b is stable (84% both times); its amount due improved from 71% to 82%.
- "Payment not subtracted" is no longer missed by every model: qwen 8 of 10, gemma 9 of 10, gpt-oss-120b 3 of 10.
  The pilot statement below ("caught once in 30 model answers") holds for the Groq settings only.
- Even the best model gives the wrong amount due in 14 of 100 cases; rules and the hybrid give it in all 100.
- C on all 100 cases: gemma read every total on both images exactly (`read_totals_exact` 1.0), so the hybrid's
  result equals the rules' upper bound. gemma alone, as a checker, raised 7 false alarms in 20 clean bills.

This rerun uses the pilot cases, which were seen while the rules and the prompt were written, so it is exploratory.
For H4, the best model alone (qwen, 98.8% sensitivity, 100% specificity) is within 5 percentage points of the hybrid
(100%, 100%) on these cases; whether that holds is decided on the confirmatory set (new seed), as fixed in
docs/PROPOSAL_V2_CHANGES.md. H4's rule looks at detection only; the amount due is reported next to it.

## Confirmatory run plan (written 2026-11-11, before the confirmatory cases were generated)
- Cases: `R2_DATA=data_confirm python -m research.r2.cases --seed 20261111`, the same generator and error mix
  (100 cases: 20 clean, 10 of each of the eight error kinds). Images: `R2_DATA=data_confirm node research/r2/render.cjs`.
- Run once, nothing changed after the cases are seen: `R2_DATA=data_confirm python -m research.r2.run --provider
  jetstream --conditions A,B,C,D`. Rules, prompt, readers and models are frozen at this commit.
- Conditions: A rules; B gpt-oss-120b, gemma-4-31b-it, qwen-3.8-27b (Jetstream2, the prompt above, temperature 0);
  C hybrid, gemma-4-31b-it reads the two images and the rules check; D local text recognition + rules.
- H4 (docs/PROPOSAL_V2_CHANGES.md): "best model" is the B model with the highest sensitivity (ties: higher
  specificity). If it is within 5 percentage points of C on both sensitivity and specificity, the product may use
  the model as the checker with the rules as a verifier; otherwise the rules stay the only source of findings.
  Amount due right and kind named are reported next to it but are not part of the rule.
- Every result is reported, including failed requests (counted as misses).

## Confirmatory run (2026-11-11, seed 20261111)
Run exactly as planned above, once, on 100 new cases. All 500 model answers parsed; no request failed.

| Condition | Errors caught | Clean passed | Kind named | Amount due right |
|---|---|---|---|---|
| A ClearTab rules | 100% (80/80) | 100% (20/20) | 100% | 100% |
| B gpt-oss-120b | 82.5% (66/80) | 90% (18/20) | 81% | 76% |
| B gemma-4-31b-it | 92.5% (74/80) | 70% (14/20) | 77% | 94% |
| B qwen-3.8-27b | 100% (80/80) | 100% (20/20) | 100% | 88% |
| C gemma-4-31b-it reads images + rules | 100% (80/80) | 100% (20/20) | 100% | 100% |
| D local text recognition + rules (no model) | 100% (80/80) | 100% (20/20) | 100% | 100% |

By error kind (caught and named; of 10, clean of 20):

| Error | gpt-oss-120b | gemma-4-31b-it | qwen-3.8-27b |
|---|---|---|---|
| Payment not subtracted | 2 | 10 | 10 |
| Balance billing | 9 | 10 | 10 |
| Duplicate charge | 10 | 10 | 10 |
| Charge not on the EOB | 10 | 10 | 10 |
| Units above MUE | 10 | 10 | 10 |
| NCCI code pair | 7 | 0 | 10 |
| EOB arithmetic | 6 | 4 | 10 |
| Allowed above published rate | 9 | 9 | 10 |
| Clean (no false alarm) | 18 of 20 | 14 of 20 | 20 of 20 |

**H4 decision (rule fixed before the run): not supported.** The best model alone, qwen-3.8-27b, matched the hybrid
on both sensitivity (100% vs 100%) and specificity (100% vs 100%), so it is within 5 percentage points. By the
rule, the product may use the model as the checker with the rules as a verifier.

What the rule does not cover, reported next to it:
- Amount due: qwen gave the benchmark's amount in 88 of 100 cases. 9 of its 12 differences are "allowed above
  published rate" cases, where it answered what the patient would owe if the allowed amount were cut to the
  published maximum; the benchmark counts the amount owed on the current EOB until the insurer reprocesses the
  claim. Both readings are defensible; the other 90 cases had 3 differences (96.7%).
- The other two models fall well short: gpt-oss-120b misses 8 of 10 unsubtracted payments; gemma raises false
  alarms on 6 of 20 clean bills and never names an NCCI pair.
- D (local reader + rules, no model, no outside service) repeated its 100% on new cases, so the pilot's D result
  was not an artifact of tuning on the pilot set; it is still one rendered template, not real bills.

What this means for the product: on clean synthetic bills a strong open model alone checks as well as the rules.
The product still keeps the rules as the source of findings, for reasons outside H4: real bills may only be read by
a model on our own server (advisor), which rules out the hosted models, and the rules give a fixed answer with a
source for every finding. The paper result is the comparison itself: which errors each approach catches or misses,
and that model choice and serving limits change the answer (qwen: 43% on the Groq free tier, 100% here).

Limits of the confirmatory set: same generator and one template, one hospital and insurer, one error per case,
the prompt names the error kinds and gives the published rates, so it measures checking with a list, not finding
unknown problems. Real bills (R3, phone photos) are the next test.

## Reading the results (Groq pilot, 2026-11-02)
- The rule engine was built for these eight kinds of error, so its 100% is an upper bound on these cases, not an
  accuracy claim for real bills.
- The models catch errors that show on the page (duplicates, a units number, a price above a given range) and miss
  errors that need a relation between the two documents. A payment that was not subtracted, the problem the Campus
  Health insurance office described first, was caught once in 30 model answers: the statement adds up, the amount
  due equals the EOB's "what you owe", and the models conclude it is correct without subtracting the copay already
  paid.
- The amount the patient should pay was right in 58-71% of model answers; the rules give it in every case.
- Implication for the product, pending the confirmatory run: models are useful for reading documents; findings and
  amounts stay with the rules. The Jetstream2 rerun above narrows the gap on detection but not on the amount due.
- Condition D suggests that, at least for clearly printed documents, a model is not needed even for reading: text
  recognition plus layout rules copied every amount. This matters for privacy, because real bills can then be read
  without sending them to any outside service (the public site uses this reader). On four real, anonymized insurer
  EOBs (kept outside the repository), the local reader matched the checked values on all 19 service lines and all
  four totals, both from the PDF text layer and from the PDF pages rendered as images. Phone photos (angle, light,
  folds) are not tested yet and are the next test.

## Limits
- Conditions C and D read clean rendered images from one template; real bills vary far more in layout. D's layout
  rules were written by the same team that rendered the images.
Synthetic cases from one hospital and one insurer; one error per case; text versions are cleaner than real bills;
free-tier settings (qwen without reasoning) understated qwen (see the Jetstream2 rerun); a single prompt; no human baseline yet (R3 adds
one).

## R2 v2: field extraction on clean and phone-style images (2026-12-01, exploratory)
Framing agreed with the advisor on Nov 17: the reader extracts structured fields and the fixed rules check them. Same
100 confirmatory cases (seed 20261111). Fields scored: EOB "you owe" total, bill balance and payments, line counts,
and per line billed, allowed, copay, deductible, coinsurance, plan paid, you owe, codes, bill amounts and units
(3,497 fields in all; `python -m research.r2.extraction`). Phone-style copies: `python -m research.r2.degrade`
(level "phone": up to 4 degrees tilt, 4% perspective, side shadow, blur 0.4-1.2 px, noise, JPEG quality 55-80;
level "hard": up to 8 degrees, 8%, blur 1-2 px, JPEG 35-55; seeds 20261201 and 20261202).

| Images | Reader | Fields right | Cases with every field right | Errors caught (of 80) | Clean passed (of 20) | Amount due right (of 100) |
|---|---|---|---|---|---|---|
| clean | gemma-4-31b-it (Jetstream2) | 100% (3,497) | 100 | 80 | 20 | 100 |
| clean | ClearTab local reader (text recognition + layout rules, no AI) | 100% (3,497) | 100 | 80 | 20 | 100 |
| phone | gemma-4-31b-it | 97.1% (3,396) | 65 | 69 | 20 | 71 |
| phone | local reader | 43.9% (1,536) | 3 | 47 | 7 | 12 |
| hard | gemma-4-31b-it | 72.6% (2,537) | 25 | 58 | 10 | 54 |
| hard | local reader | 9.8% (342) | 0 | 18 | 13 | 1 |

(Errors caught and clean passed are the rule engine's results on each reader's fields: sensitivity 0.863 / 0.588 /
0.725 / 0.225 times 80, specificity times 20. Unreadable cases count as failures: 1, 28, 22 and 3 cases.)

Reading: clean renders do not separate the readers; photos do. The language model keeps most fields on ordinary
phone-style photos, while our layout rules, which group text into rows by position, break when the page is tilted
or warped. This is the gap the paper can measure, and it is a product problem: the public site reads documents with
the local reader for privacy, so phone photos need straightening before text recognition (deskew and perspective
correction), and the app should keep asking people to confirm every line and prefer the insurer's PDF. These are
synthetic distortions of one template, not real photos; a set of real phone photos of printed samples is next.
