## rules + policy (dev)

| metric | value |
|---|---|
| n_bank_rows | 308 |
| auto_posted | 164 |
| auto_rate | 0.5325 |
| wrong_auto | 0 |
| wrong_auto_rate_of_auto | 0.0 |
| wrong_auto_rate_of_rows | 0.0 |
| escalate_kinds_auto_posted | 0 |
| automatable_rows | 215 |
| automation_recall | 0.7628 |
| link_precision | 0.9423 |
| link_recall | 0.9245 |
| pending_with_link_truth | 104 |
| pending_truth_in_top3 | 91 |
| pending_helpful_rate | 0.875 |

| kind | rows | auto | auto correct | pending |
|---|---|---|---|---|
| ambiguous_twin | 13 | 0 | 0 | 13 |
| anulada_paid | 4 | 0 | 0 | 4 |
| bank_fee | 12 | 12 | 12 | 0 |
| duplicate | 10 | 0 | 0 | 10 |
| exact_id | 111 | 98 | 98 | 13 |
| exact_name | 25 | 4 | 4 | 21 |
| grouped | 27 | 14 | 14 | 13 |
| nc_grouped | 11 | 10 | 10 | 1 |
| out_of_scope | 7 | 0 | 0 | 7 |
| partial | 24 | 0 | 0 | 24 |
| short_pay | 7 | 0 | 0 | 7 |
| tolerance | 29 | 26 | 26 | 3 |
| unknown_deposit | 19 | 0 | 0 | 19 |
| wrong_folio | 9 | 0 | 0 | 9 |

## baseline: amount-only, auto-post everything (dev)

| metric | value |
|---|---|
| n_bank_rows | 308 |
| auto_posted | 161 |
| auto_rate | 0.5227 |
| wrong_auto | 37 |
| wrong_auto_rate_of_auto | 0.2298 |
| wrong_auto_rate_of_rows | 0.1201 |
| escalate_kinds_auto_posted | 25 |
| automatable_rows | 215 |
| automation_recall | 0.5767 |
| link_precision | 0.7702 |
| link_recall | 0.3899 |
| pending_with_link_truth | 98 |
| pending_truth_in_top3 | 0 |
| pending_helpful_rate | 0.0 |

| kind | rows | auto | auto correct | pending |
|---|---|---|---|---|
| ambiguous_twin | 13 | 13 | 6 | 0 |
| anulada_paid | 4 | 0 | 0 | 4 |
| bank_fee | 12 | 0 | 0 | 12 |
| duplicate | 10 | 0 | 0 | 10 |
| exact_id | 111 | 111 | 91 | 0 |
| exact_name | 25 | 25 | 20 | 0 |
| grouped | 27 | 0 | 0 | 27 |
| nc_grouped | 11 | 0 | 0 | 11 |
| out_of_scope | 7 | 0 | 0 | 7 |
| partial | 24 | 0 | 0 | 24 |
| short_pay | 7 | 0 | 0 | 7 |
| tolerance | 29 | 0 | 0 | 29 |
| unknown_deposit | 19 | 3 | 0 | 16 |
| wrong_folio | 9 | 9 | 7 | 0 |

| threshold | auto_rate | wrong_auto | automation_recall |
|---|---|---|---|
| 0.5 | 0.5877 | 0 | 0.8419 |
| 0.6 | 0.5877 | 0 | 0.8419 |
| 0.7 | 0.5812 | 0 | 0.8326 |
| 0.75 | 0.5325 | 0 | 0.7628 |
| 0.8 | 0.4643 | 0 | 0.6651 |
| 0.85 | 0.461 | 0 | 0.6605 |
| 0.9 | 0.2208 | 0 | 0.3163 |
| 0.95 | 0.2013 | 0 | 0.2884 |
| 0.99 | 0.1266 | 0 | 0.1814 |
