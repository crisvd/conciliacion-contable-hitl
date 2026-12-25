## rules + policy (held-out)

| metric | value |
|---|---|
| n_bank_rows | 297 |
| auto_posted | 179 |
| auto_rate | 0.6027 |
| wrong_auto | 0 |
| wrong_auto_rate_of_auto | 0.0 |
| wrong_auto_rate_of_rows | 0.0 |
| escalate_kinds_auto_posted | 0 |
| automatable_rows | 214 |
| automation_recall | 0.8364 |
| link_precision | 0.9716 |
| link_recall | 0.9655 |
| pending_with_link_truth | 91 |
| pending_truth_in_top3 | 83 |
| pending_helpful_rate | 0.9121 |

| kind | rows | auto | auto correct | pending |
|---|---|---|---|---|
| ambiguous_twin | 11 | 0 | 0 | 11 |
| anulada_paid | 6 | 0 | 0 | 6 |
| bank_fee | 12 | 12 | 12 | 0 |
| duplicate | 5 | 0 | 0 | 5 |
| exact_id | 115 | 105 | 105 | 10 |
| exact_name | 29 | 16 | 16 | 13 |
| grouped | 25 | 17 | 17 | 8 |
| nc_grouped | 13 | 11 | 11 | 2 |
| out_of_scope | 7 | 0 | 0 | 7 |
| partial | 28 | 0 | 0 | 28 |
| short_pay | 11 | 0 | 0 | 11 |
| tolerance | 20 | 18 | 18 | 2 |
| unknown_deposit | 9 | 0 | 0 | 9 |
| wrong_folio | 6 | 0 | 0 | 6 |

## baseline (held-out)

| metric | value |
|---|---|
| n_bank_rows | 297 |
| auto_posted | 166 |
| auto_rate | 0.5589 |
| wrong_auto | 39 |
| wrong_auto_rate_of_auto | 0.2349 |
| wrong_auto_rate_of_rows | 0.1313 |
| escalate_kinds_auto_posted | 22 |
| automatable_rows | 214 |
| automation_recall | 0.5935 |
| link_precision | 0.7651 |
| link_recall | 0.3981 |
| pending_with_link_truth | 97 |
| pending_truth_in_top3 | 0 |
| pending_helpful_rate | 0.0 |

| kind | rows | auto | auto correct | pending |
|---|---|---|---|---|
| ambiguous_twin | 11 | 11 | 9 | 0 |
| anulada_paid | 6 | 1 | 0 | 5 |
| bank_fee | 12 | 0 | 0 | 12 |
| duplicate | 5 | 1 | 0 | 4 |
| exact_id | 115 | 115 | 88 | 0 |
| exact_name | 29 | 29 | 24 | 0 |
| grouped | 25 | 0 | 0 | 25 |
| nc_grouped | 13 | 0 | 0 | 13 |
| out_of_scope | 7 | 0 | 0 | 7 |
| partial | 28 | 0 | 0 | 28 |
| short_pay | 11 | 0 | 0 | 11 |
| tolerance | 20 | 0 | 0 | 20 |
| unknown_deposit | 9 | 3 | 0 | 6 |
| wrong_folio | 6 | 6 | 6 | 0 |
