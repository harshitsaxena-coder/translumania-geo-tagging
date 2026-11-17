# Discovery workshop: agenda and sign-off sheet

Purpose: walk through Geo Tagging as built, confirm it matches how Translumania works, and agree
the open points. About 2 hours, with someone from operations (sales and service) and someone from
IT.

## Agenda

| Time | Topic |
|---|---|
| 15 min | Live demo: tag tap → registration → verification → alert → dashboard |
| 20 min | Roles and who gets which account (section 1) |
| 20 min | Information collected at registration and verification (section 2) |
| 20 min | Statuses and alert rules, including the numbers in Settings (sections 3–4) |
| 15 min | Hospital list, NFC tags, label photos (see [Open questions](open-questions.md)) |
| 15 min | Infrastructure, email, network restriction (see the other documents) |
| 15 min | Acceptance checklist and dates |

## 1. Roles

| Role | Uses | Can do | Agreed? |
|---|---|---|---|
| Sales | Field app | Register new consoles (photo of the label, hospital, location, condition) | ☐ |
| Service engineer | Field app | Verify consoles on each visit | ☐ |
| Administrator | Dashboard | Everything: users, tags, hospitals, settings, resolving alerts | ☐ |
| Client viewer | Dashboard | See everything, change nothing | ☐ |

Who should be administrators and viewers at Translumania? _______________________________

## 2. Information collected

| At registration (sales) | At verification (engineer) | Agreed? |
|---|---|---|
| Serial number (read from the label's barcode), model number (REF), manufacturing date | — | ☐ |
| Hospital (from your hospital list; missing ones added for review) | Hospital from the record | ☐ |
| Floor, room, exact location | Confirmed or changed | ☐ |
| Condition: Good / Needs service / Damaged | Condition today | ☐ |
| Console photo (taken live, never from the gallery), GPS position and accuracy | Same | ☐ |
| — | Observations (optional) | ☐ |
| Extra questions you define in Settings (optional) | Same | ☐ |

Anything missing? _______________________________

## 3. Statuses

| Console status | Meaning | Agreed? |
|---|---|---|
| Pending verification | Registered, not yet verified by an engineer | ☐ |
| Verified | Last visit passed every check | ☐ |
| Needs review | Something to check (e.g. floor changed, approximate GPS) | ☐ |
| Exception | Something wrong (e.g. visited far from the recorded position) | ☐ |
| Retired | No longer in service (kept for history) | ☐ |

## 4. Alert rules and their numbers (changeable later in Settings)

| Rule | Current value | Agreed value |
|---|---|---|
| Allowed distance from the recorded position | 100 m | |
| GPS considered approximate above | 50 m | |
| Photo must be taken within | 30 minutes of the visit | |
| Console overdue after no visit for | 60 days | |
| Consoles chosen from the nearby list (no tag, no label) allowed | 2 in 7 days per engineer or console | |
| Exceptions before a "repeated problems" alert | 3 in 7 days | |
| Allowed model numbers (REF) | 825D, 825Dx | |
| Alert emails for | Needs review and exceptions | |
| Alert SMS for | Exceptions only | |
| Keep sent alert emails/SMS | 90 days | |
| Keep expired sign-in records | 30 days | |

Alert types: location mismatch, data mismatch (e.g. floor/room changed), image issue, repeated
problems, overdue visit, tag replacement, condition reported (needs service / damaged).
Agreed? ☐

## Sign-off

| | Name | Role | Date | Signature |
|---|---|---|---|---|
| Translumania | | | | |
| Project team | | | | |
