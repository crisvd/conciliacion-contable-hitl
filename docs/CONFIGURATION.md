# Configuration

`config/policy.json` (or `--config path`) is the only place where thresholds live. It **fails closed**: an unknown key, a negative limit or an inconsistent pair refuses to load (`tests/test_generator_evals.py::test_config_fails_closed`).

| Key | Default | Effect | Direction of risk |
|---|---|---|---|
| `auto_threshold` | 0.75 | minimum confidence to post without a human | lower = more automation, more wrong postings possible. 0.70 lets a folio alone (no payer evidence) post; 0.75 does not |
| `auto_limit` | 5 000 000 | CLP above which a human always decides | higher = more exposure per mistake |
| `tol_abs` | 500 | max CLP shortfall accepted as fee/rounding when a folio is cited | higher = absorbs real short-payments into bank charges |
| `rounding_max` | 5 | residual up to this goes to 5390 rounding instead of 5301 | must be <= `tol_abs` |
| `subset_max` / `subset_pool` | 5 / 18 | invoices explained by one payment / oldest open items searched | cost grows combinatorially (limits 8 / 24) |
| `name_min_prefix` | 12 | characters of a customer name that must appear in the glosa | lower = more false name hits |
| `name_strong` / `name_weak` / `name_margin` | 0.80 / 0.60 / 0.20 | how much of the name, and how far ahead of the runner-up, counts as strong | |
| `bank_fee_max` | 20 000 | CLP; a known bank charge above it needs a human | |
| `bank_fee_patterns` | COMISION, IMPUESTO LEY, IVA COMISION, MANTENCION | glosa fragments that identify a bank charge | a too-broad pattern would auto-post a supplier payment |

What is **not** configurable on purpose: the blocking flags and which tiers may ever post alone (`engine.py`), and the balanced-entry check (`journal.py`). Weakening those is a code change that tests must justify.

Evaluation gates for CI live in `conciliacion/evals.py` (`GATES`): 0 wrong automatic postings, automation recall >= 0.70, link recall >= 0.85 on the dev split. They were set after looking at dev numbers and guard against regressions; they are not a claim about real data.
