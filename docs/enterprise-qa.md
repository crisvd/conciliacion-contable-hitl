# Questions an accounting lead, an auditor or a security reviewer would ask

**Can it post a wrong entry without anybody seeing it?** On the 605 synthetic rows scored, it did not (0 of 343 automatic postings). That does not prove the real rate is zero: the data is synthetic, written by the same author, and the upper bound on this distribution is about 1 % (rule of three, 95 %). The baseline that matches only on amount posted 23 % wrong on the same rows.

**Who approves, and can one person do everything?** `approve`, `reject` and `reassign` need an actor and a written note, but the actor is a string typed on the command line: there is no authentication and no four-eyes rule. For a real deployment this is the first thing to add.

**Is there an audit trail?** Yes: every proposal, auto-post and decision is a row in a hash chain (`audit`), and `python -m conciliacion audit` verifies it. It detects an edited or deleted row; it does not stop someone who rebuilds the whole chain.

**What stops the same invoice being settled twice?** Each approval re-checks the invoice's free balance against every other live proposal, and a later batch starts from what the earlier ones applied. A second payment for an already covered folio is held (`factura_ya_cubierta`).

**What happens to a partial payment?** It goes to a person, and the next payment to the same invoice waits for that decision.

**Where do small differences go?** To a named account (rounding, bank charges or customer advances), up to a configured tolerance; beyond it a human must accept the residual explicitly.

**Can I change the thresholds?** Yes, in `config/policy.json`, which refuses unknown keys and inconsistent values. The blocking flags and the balanced-entry check are code, not configuration.

**Does it use an AI model?** No. The matcher is rules. A model could be added behind the `Matcher` interface to propose matches; the policy would still decide what posts, and the effect of a model on accuracy has not been measured.

**What data does it touch?** None real. Datasets are generated; nothing leaves the machine.

**Does it handle Chile's specifics?** RUT check digit, IVA 19 %, credit notes, truncated names and folio notations in glosas. It does not talk to the SII, does not read real bank formats and does not handle foreign currency, factoring or intercompany.

**What would I need to run it for real?** Real statement parsers, authentication and separation of duties, an append-only audit store, a review UI, the company's chart of accounts, a pilot over historical statements with a human comparing every automatic posting before any is trusted, and a measurement of reviewer time (not estimated here).
