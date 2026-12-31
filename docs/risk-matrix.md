# Risk matrix

Likelihood and impact are the author's judgement, not measurements. "Control" says what exists in the code; "Residual" says what remains.

| ID | Risk | L | I | Control | Residual |
|---|---|---|---|---|---|
| R1 | A wrong match posts without a human | M | H | policy: threshold, limit, tiers, blocking flags; 0 wrong in 605 synthetic rows | real data may differ; unmeasured on real statements |
| R2 | The same invoice is settled twice | M | H | free-balance check on approve; batches start from applied amounts; `factura_ya_cubierta` | two reviewers racing on SQLite are serialised, but there is no locking story across machines |
| R3 | An unbalanced entry reaches the ledger | L | H | built, checked and approved only through `check_balanced`; property test | none in code; the chart of accounts is illustrative |
| R4 | A duplicated bank export row is matched twice | M | M | `duplicado` flag (same date, amount and glosa) | two genuine identical payments with identical glosa are flagged too (a human decides) |
| R5 | Payment for a cancelled invoice is settled | L | M | `factura_anulada` blocks; reassign refuses cancelled folios | depends on the invoice master being right |
| R6 | A folio typed wrongly points at another customer | M | M | owner-vs-payer check (`folio_de_otro_cliente`) | needs some payer evidence (RUT or name) to detect it |
| R7 | Confusable customer names (one is a prefix of another) | M | M | truncated glosas stay ambiguous; `cliente_ambiguo` blocks | a full-length glosa is trusted |
| R8 | A partial payment is posted and the first half is later rejected | L | M | the second payment waits (`depende_de_pendiente`) | partials block follow-ups |
| R9 | Tolerance absorbs a real short-payment as a bank charge | M | L | `tol_abs` 500 CLP, only with a cited folio; residual shown in the entry | the amount is small by construction, but repeated cases add up |
| R10 | A reviewer approves everything (rubber-stamping) | H | H | a written note is mandatory; reasons are shown | none: an actor string is not an identity; no sampling of approvals, no four-eyes |
| R11 | The audit log is edited | L | H | hash chain, `audit` command | whoever owns the file can rebuild the chain |
| R12 | The policy is loosened by mistake | M | H | config fails closed; guard tests show each layer matters; dev gate in CI | a config in production is not under CI |
| R13 | Results are over-read | H | M | README states synthetic data, same author, held-out from the same generator | readers may skip it |
| R14 | PII or bank data in a glosa is logged or exported | M | M | none beyond "the data is synthetic"; the panel escapes HTML | a real deployment needs retention and masking rules |
| R15 | Subset search misses a payment of 6+ invoices | L | L | capped on purpose (cost); falls to a human | such payments are not auto-resolved |
| R16 | A payment is matched to an invoice issued after it (advance, or wrong invoice) | L | M | `pago_anterior_a_factura` blocks | real advances always need a person |
