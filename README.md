# conciliacion-contable-hitl

[![ci](https://github.com/crisvd/conciliacion-contable-hitl/actions/workflows/ci.yml/badge.svg)](https://github.com/crisvd/conciliacion-contable-hitl/actions/workflows/ci.yml)

Bank-statement to invoice reconciliation for a Chilean company, **with a human in the loop**: deterministic rules *propose* matches and journal entries, a small policy decides what may post alone, and everything else lands in an exception queue where a person approves, rejects or reassigns it, leaving an audit trail.

> Spanish summary: [README.es.md](README.es.md). Everything is **synthetic and offline**: no real bank data, no model, no network, no cost. Standard library only (Python 3.10+).

## The point of the project

Reconciliation is a good test of "AI plus a human" because the costs are lopsided: a wrong **automatic posting** is expensive (it is silent, it propagates into the books), while a **row sent to a person** only costs a few minutes. So the system is judged on one number above the others: **how many wrong entries post without a human**, and then on how much work it still takes off the humans.

On a seeded synthetic dataset with known ground truth (`data/`):

| | dev split (tuned on) | held-out split (scored once) |
|---|---|---|
| bank rows | 308 | 297 |
| posted without a human | 164 (53.2 %) | 179 (60.3 %) |
| **posted wrong** | **0** | **0** |
| automatable rows that posted alone (recall) | 76.3 % | 83.6 % |
| link precision / recall (every proposal's first choice) | 94.2 % / 92.4 % | 97.2 % / 96.6 % |
| pending rows where the right answer was in the top 3 shown to the reviewer | 87.5 % | 91.2 % |
| **baseline** (amount-only, posts everything it finds): wrong postings / posted | 37 / 161 (23.0 %) | 39 / 166 (23.5 %) |

Read these numbers with the limits section in mind: the dataset and the matcher have the same author, the held-out split comes from the same generator with another seed, and "0 wrong of 179" only bounds the true rate on *this* synthetic distribution at roughly 1.7 % (rule of three, 95 %), not on real statements. The baseline is not a straw man for effect: it shows what the obvious script does on the same rows, namely 1 in 4 postings wrong, mostly invoices of *other* customers with the same total (round list prices), but also twin invoices, a payment to a cancelled invoice, a duplicated export row and unidentified deposits.

## Quick start

```bash
python -m unittest discover -s tests -t .        # 70 tests, ~6 s
python -m conciliacion eval                       # dev scores, sweep of the threshold, CI gate
python -m conciliacion run                        # propose over data/dev into work/recon.db
python -m conciliacion review list                # the exception queue
python -m conciliacion review show P-T0025        # candidates, reason, the journal entry it would post
python -m conciliacion review approve P-T0010 --actor ana --note "checked invoice and statement"
python -m conciliacion review reassign P-T0041 --actor ana --note "customer confirmed" --lines <folio>:<amount> <folio>:<amount>
python -m conciliacion review reject P-T0003 --actor ana --note "cheque with no owner"
python -m conciliacion panel                      # static HTML at reports/panel.html (a sample is committed)
python -m conciliacion audit                      # verify the hash chain
python -m conciliacion generate                   # regenerate both datasets (they are committed and CI checks them)
```

`python -m conciliacion eval --split heldout` scores the held-out split **once**: the result is stored in `reports/heldout.json` and a second run is refused. That is a discipline, not a lock; deleting the file defeats it, and the repository history shows it was run once.

## How it works

```
cartola (bank rows) ──┐
                      ├─► parse glosa ─► tiered matcher ─► proposal (confidence, reason, flags, entry)
facturas (open items) ┘     RUT, folio,      exact_folio                  │
                            fuzzy name       tolerance                    ▼
                                             customer_amount        POLICY (fail closed)
                                             subset                  ├─ auto_posted  ─► journal + audit
                                             amount_only (suggestion)└─ pending ─► exception queue
                                             partial                                 approve / reject / reassign
                                                                                     (actor + note, audited)
```

**Evidence and confidence.** Confidence is not a model's opinion; it is a sum of named evidence, so a reviewer can see why a row scored what it did:

| piece | points |
|---|---|
| base: folio cited and exact amount / customer + unique amount / subset of invoices / tolerance / partial / amount only | .70 / .55 / .50 / .60 / .50 / .30 |
| RUT in the glosa matches the invoice owner | +.20 |
| customer name (banks truncate it, so the longest prefix found) strong / weak | +.15 / +.06 |
| the match is ambiguous (several equally good explanations) | ×0.5 |
| known bank fee under the limit | .97 |

**Policy (the part that matters).** A row posts alone only if *all* of these hold, otherwise it goes to a person with the reasons spelled out:

1. confidence ≥ `auto_threshold` (0.75, i.e. never on a single piece of evidence);
2. amount ≤ `auto_limit` (5.000.000 CLP; above it a human always decides);
3. tier is one that may ever post alone (not `partial`, not `amount_only`, not `none`);
4. none of the blocking flags: `ambiguo`, `duplicado`, `factura_anulada`, `factura_ya_cubierta`, `folio_de_otro_cliente`, `rut_desconocido`, `pago_en_exceso`, `pago_parcial`, `monto_no_calza`, `sin_identidad`, `cliente_ambiguo`, `depende_de_pendiente`, `pago_anterior_a_factura`, `cargo_fuera_de_alcance`, `folio_inexistente`;
5. the residual (what the customer short-paid or over-paid) is within tolerance and goes to a named account: `5390` rounding up to 5 CLP, `5301` bank charges, `2101` customer advances for an over-payment. It is never silently absorbed.

**Journal entries cannot be unbalanced.** `journal.py` refuses to build, store or approve an entry whose debits differ from its credits (a property test throws thousands of random settlements, credit notes and residuals at it).

**Human in the loop.** `approve`, `reject` and `reassign` need an actor and a written note, refuse anything not pending, re-check that the invoices still have free balance (a payment cannot be applied twice), and write a hash-chained audit row. `reassign` lets the reviewer say which invoices the payment settles; the entry is rebuilt and re-validated, and a residual beyond tolerance needs an explicit `--accept-residual`.

## Cases it is built around (Chile)

CLP integers only (no floats for money), IVA 19 %, RUT with modulo-11 check digit, bank glosas that truncate names and carry folios in many shapes (`FACT 14234`, `F13873`, `FAC 1234, 1235 Y 1236`), payment of several invoices at once (found even when the glosa cites no folio, by subset search over the customer's open items), credit notes pulled in with the invoice they reference, small differences (rounding, a bank fee deducted by the payer), partial payments (the second payment depends on the first being approved), duplicated export rows, payments for cancelled invoices, a folio that belongs to another customer, customers with confusable names (one name is a prefix of another), deposits nobody can identify, bank charges.

## Results by kind (held-out)

| kind | rows | posted alone | wrong | to a human |
|---|---|---|---|---|
| exact_id (folio in the glosa) | 115 | 105 | 0 | 10 |
| exact_name (no folio) | 29 | 16 | 0 | 13 |
| grouped payments | 25 | 17 | 0 | 8 |
| credit note + invoice | 13 | 11 | 0 | 2 |
| tolerance (≤ 500 CLP) | 20 | 18 | 0 | 2 |
| bank fees | 12 | 12 | 0 | 0 |
| partial / short pay / twin invoices / wrong folio / cancelled / duplicate / unknown deposit / out of scope | 83 | 0 | 0 | 83 |

The last row is intentional: those cases are *supposed* to reach a person, and none posted alone. Full tables, the threshold sweep and the baseline are in `reports/dev.md` and `reports/heldout.md`.

## What was learned (including what went wrong)

- **The first run posted only about half of what it could.** 53 % of the automatable dev rows. The causes were all parsing: `F13873` (a folio glued to its keyword), folios separated by spaces, the name `X SUR` shadowing `X`, and a "name is ambiguous" penalty applied to rows that already had a folio. Fixing them lifted recall without touching the policy.
- **The threshold was not tuned for a good-looking number.** On dev the sweep is flat (0 wrong at every threshold from 0.50 to 0.99), so the data cannot choose it. It is 0.75 because that is the smallest value that stops a *single* piece of evidence (a folio alone, or a name plus a unique amount) from posting; the cost is visible in the sweep (recall 0.84 at 0.70 vs 0.76 at 0.75).
- **The blocking flags are a second layer, not the only one.** Removing them alone does not produce a wrong posting on dev (the threshold still stops those rows); removing them *and* lowering the threshold does (see `tests/test_engine.py`). That is defense in depth, and also a warning that dev cannot tell which layer is doing the work.
- **A held-out split that comes from the same generator is a weak test.** It guards against tuning to one seed, not against reality. The honest claim is "the policy did not post a wrong row on 605 synthetic rows from two seeds", nothing more.
- **Some "automatable" rows are truly ambiguous.** An `exact_name` payment from a customer who has two open invoices of the same total cannot be resolved by evidence; it is counted as automatable in the recall figure and correctly goes to a human, so recall is slightly pessimistic.

## Limits (read before trusting any number)

- **Synthetic data only.** Real cartolas have formats, encodings, reversals, FX, multi-currency, third-party payers, factoring and payments that cite nothing. None of that is here.
- Same author for generator and matcher: the dataset is as hard as the author imagined.
- Matching is rule-based. A language model could be plugged behind the `Matcher` interface to propose; it would not change who decides, but its effect on accuracy was **not measured**.
- Receivables only (money in against invoices issued). Supplier payments, payroll, taxes and intercompany are out of scope and escalate.
- One bank account, one currency, one batch at a time; no real SII integration; accounts are a fixed illustrative chart.
- SQLite, single user. The audit chain makes tampering **detectable**, not impossible: whoever owns the file can rebuild it. There is no authentication of the reviewer, no four-eyes rule, no separation of duties.
- The panel is read-only HTML; decisions go through the CLI.
- A partial payment holds the invoice's balance while it waits; a long-pending partial blocks later payments to that invoice by design (they escalate).
- Subset search is capped (5 invoices out of the 18 oldest open items per customer): a payment that settles 6+ invoices will not be found.
- Not legal or accounting advice; the chart of accounts and the IVA treatment are simplified.

## Repository map

```
conciliacion/   rut.py text.py models.py config.py journal.py engine.py store.py generator.py evals.py panel.py cli.py
config/         policy.json (every threshold, fails closed on unknown keys)
data/           dev/ (seed 11) and heldout/ (seed 2027): invoices.csv, bank.csv, truth.json - regenerated by CI
reports/        dev.md, heldout.md/.json (scored once), panel.html (sample)
tests/          70 tests: parsing, journal property tests, tiers, holds, invariants, guards, store, audit, CLI, evals
docs/           DECISIONS.md, CONFIGURATION.md, enterprise-qa.md, risk-matrix.md
```

See [docs/DECISIONS.md](docs/DECISIONS.md) for the why of each design choice, [docs/risk-matrix.md](docs/risk-matrix.md) for what can go wrong, and [AI-USAGE.md](AI-USAGE.md) for how AI was used to build it.

MIT licence.
