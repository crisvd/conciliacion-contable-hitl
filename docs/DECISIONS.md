# Design decisions

Each entry: what was decided, why, what was rejected, and what would change it. Entries marked *(measured)* rest on a number in `reports/`; the rest are judgement.

## D1. A rule-based matcher, with the model (if any) behind an interface
**Why.** The money rules (amounts, balances, IVA, RUT check digit) are exact and must be auditable; a model is useful for fuzzy glosas but cannot be the thing that decides to post. `Matcher` is a seam; the policy is not.
**Rejected.** An LLM that "reads the statement and returns the matches": not reproducible, not testable offline, and a wrong answer posts silently.
**Would change it.** Real statements whose glosas defeat the rules *and* a measured gain from a model on held-out data.

## D2. Judge by wrong automatic postings first, automation second *(measured)*
**Why.** The cost is lopsided: a wrong auto-post is silent and propagates; a pending row costs minutes. The baseline (amount-only, post everything) shows the price of ignoring that: 23 % of its postings wrong on both splits.
**Rejected.** Reporting accuracy on all rows (it hides which errors are silent).
**Would change it.** A business where reviewing is the scarce resource and errors are cheap to reverse.

## D3. Confidence is a sum of named evidence, not a probability
**Why.** A reviewer can read "folio cited + RUT matches + exact amount". A calibrated probability would need real labelled data this project does not have, and would give a false sense of precision.
**Rejected.** Presenting the number as a probability.
**Would change it.** Enough real, labelled history to fit and check calibration.

## D4. The threshold is 0.75: never post on a single piece of evidence *(measured: flat sweep)*
**Why.** On dev the sweep shows 0 wrong at every threshold from 0.50 to 0.99, so the data cannot pick it. Reasoning picks it: 0.70 lets a folio alone, or a name plus a unique amount, post; 0.75 requires two independent pieces. Cost: recall 0.84 -> 0.76 on dev.
**Rejected.** The lowest threshold that keeps 0 wrong on dev (a number tuned to a set that cannot discriminate).
**Would change it.** A dataset where the sweep is not flat; then choose where wrong postings start.

## D5. Hard limit on amount, independent of confidence
**Why.** Confidence measures evidence, not exposure. Above 5.000.000 CLP a mistake costs more than a reviewer's minutes regardless of how sure the matcher is; the held-out run has high-confidence rows held back only by this.
**Rejected.** Scaling the threshold with the amount (harder to explain and audit).

## D6. Blocking flags *and* a threshold: two layers *(measured)*
**Why.** Removing the flags alone changes nothing on dev (the threshold still holds those rows); removing both lets wrong rows post. Either layer alone would look sufficient on this data and fail on data where confidence and flags disagree.
**Would change it.** Never collapse them into one score.

## D7. Several things always go to a human
Partial payments, ambiguous matches, duplicated rows, cancelled invoices, a folio of another customer, over-payments, a payment dated before the invoice was issued, unknown charges. (The date rule was added after the held-out run. It changes no row's status on either split: the four rows it flags were already pending.) **Why.** Each needs information the statement does not contain (did the customer mean to short-pay? which of two identical invoices?). The system's job there is to make the human's decision cheap: the right answer is in the top 3 shown for 87-91 % of those rows *(measured)*.

## D8. Residuals go to a named account, never absorbed
**Why.** A balanced entry that hides a 480 CLP difference is still a hidden difference. Up to 5 CLP is rounding (5390), a larger short-pay within tolerance is a bank charge (5301), an over-payment is a customer advance (2101); anything beyond tolerance needs a human and an explicit `--accept-residual`.

## D9. Money is an integer number of CLP
**Why.** CLP has no minor unit and floats corrupt sums. IVA is `round-half-up(net * 19 / 100)`.

## D10. An entry that does not balance cannot exist
**Why.** The check is in the constructor path, in `save`-time use and in `approve`, and a property test with thousands of random cases guards it. A control that only runs in one of those places can be bypassed from another.

## D11. A payment depends on the pending partial payment before it
**Why.** If the first half of an invoice is waiting for approval and the second half is auto-posted, rejecting the first leaves the books wrong. The second is held (`depende_de_pendiente`) until a person decides. Cost: partials block follow-ups by design.
**Rejected.** Letting both post (wrong if the first is rejected) or locking the whole customer (too blunt).

## D12. SQLite + a hash-chained audit log
**Why.** Zero-dependency persistence with real transactions and SQL for the queue; the chain makes edits and deletions detectable. **Limit.** It is evidence, not prevention: whoever owns the file can rebuild it. A real system needs an append-only store and authenticated reviewers.

## D13. Synthetic data with ground truth, dev/held-out split, held-out scored once
**Why.** Without labels there is nothing to score; the split guards against tuning to one seed. **Limit.** Same generator, same author: it guards against tuning, not against reality. The run-once rule is enforced by a refusal in the CLI and by git history, and can be defeated by deleting a file.

## D14. Static HTML panel, decisions through the CLI
**Why.** A read-only page has no write surface to secure, and every decision still passes through the code that checks actor, note, state and free balance. A web UI with writes would be the next step and needs authentication first.

## D15. Standard library only
**Why.** The reviewer can run it anywhere, CI is trivial, and the whole thing reads in an afternoon. The cost is writing a small amount of CSV/SQL plumbing that pandas would shorten.
