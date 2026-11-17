# Acceptance checklist (UAT v1)

This checklist lists every capability of Geo Tagging, how we will test it together, and what
"accepted" means. Please review it before the acceptance sessions. Where a line maps to a section
of the Scope of Work, the **SOW** column will carry that section number. We will fill it in with
you at the discovery workshop.

How to use it: for each line, perform the test, then mark **Pass** or **Fail** and note anything to
fix. A capability is accepted when all its lines pass.

Test accounts: we will create one account per role (administrator, client viewer, sales, service
engineer) on the staging system. Test tags: 10 sample NFC tags written for staging.

## 1. Accounts and sign-in

| # | Test | Expected result | SOW | Pass / Fail | Notes |
|---|---|---|---|---|---|
| 1.1 | Administrator creates a sales person and a service engineer | Both can sign in to the field app; the administrator sees them in Users | | | |
| 1.2 | Wrong password five times | The account is locked for 15 minutes; the message does not reveal whether the email exists | | | |
| 1.3 | A common password such as "Christopher" | Refused as too common | | | |
| 1.4 | Administrator deactivates a user who is signed in | Their next action signs them out | | | |
| 1.5 | Client viewer signs in to the dashboard | Can see everything, cannot change anything | | | |

## 2. NFC tags

| # | Test | Expected result | SOW | Pass / Fail | Notes |
|---|---|---|---|---|---|
| 2.1 | Administrator creates tags | A file with the tag codes and addresses downloads once; a printable sheet shows codes only | | | |
| 2.2 | Write and lock a tag (guide: NFC tag-writing) | Tapping it with an Android phone and an iPhone opens the field app | | | |
| 2.3 | Tap an unregistered tag as a sales person | The registration starts | | | |
| 2.4 | Revoke a tag, then tap it | "This tag is no longer in use" | | | |

## 3. Registration (sales)

| # | Test | Expected result | SOW | Pass / Fail | Notes |
|---|---|---|---|---|---|
| 3.1 | Photograph a console label | Serial (from the barcode), model number and manufacturing date are filled in | | | |
| 3.2 | Choose the hospital | The nearest hospitals are listed first; a missing one can be added for review | | | |
| 3.3 | Enter floor, room, location, condition; take the console photo; register | "Console registered"; the console appears on the dashboard as *Pending verification* | | | |
| 3.4 | Lose the signal half-way, reload | Nothing entered is lost | | | |

## 4. Verification (service engineer)

| # | Test | Expected result | SOW | Pass / Fail | Notes |
|---|---|---|---|---|---|
| 4.1 | Tap the tag at the console, take a photo, confirm details, submit | *Verified*, with the checks that passed | | | |
| 4.2 | Submit from about 2 km away | *Exception*: "You are 2.0 km from where this console was registered" | | | |
| 4.3 | Change the floor or room | *Needs review*; the record changes only after an administrator accepts it | | | |
| 4.4 | Tag damaged: "Tag not working?" → scan the label | The console is found from its label and verified | | | |
| 4.5 | Last resort: choose the console from the nearby list with a reason | Saved and flagged for an administrator | | | |

## 5. Alerts

| # | Test | Expected result | SOW | Pass / Fail | Notes |
|---|---|---|---|---|---|
| 5.1 | After 4.2, open Alerts | A *Location mismatch* alert with the photo, the map and the distance | | | |
| 5.2 | Approve the relocation with a note | The console's recorded position moves; the alert closes; the audit trail shows it | | | |
| 5.3 | Alert email | Administrators receive an email with a link to the alert (needs your email relay, see Infrastructure request) | | | |
| 5.4 | A console with no visit for 60 days | Listed as overdue and an alert is raised | | | |

## 6. Dashboard

| # | Test | Expected result | SOW | Pass / Fail | Notes |
|---|---|---|---|---|---|
| 6.1 | Overview | Totals, status breakdown, what needs attention, recent visits, console map | | | |
| 6.2 | Consoles list: search, filters, list/map | Results match the filters; the address can be shared | | | |
| 6.3 | Console page | Record, history with photos, audit trail, map with the allowed distance | | | |
| 6.4 | Download CSV (consoles, visits, alerts) | Opens correctly in Excel with the filtered rows | | | |
| 6.5 | Hospitals: import your hospital list | New and changed hospitals are shown before import; positions are looked up; nothing is deleted | | | |
| 6.6 | Settings: change the allowed distance | The next visit uses the new value; the change is in the audit trail | | | |
| 6.7 | Settings: add an extra question | It appears on the field form; answers show on the console page and in the CSV | | | |

## 7. Security and data protection

| # | Test | Expected result | SOW | Pass / Fail | Notes |
|---|---|---|---|---|---|
| 7.1 | Open the dashboard over plain http:// | Redirected to https:// | | | |
| 7.2 | Dashboard from outside the allowed networks (if you choose the allowlist) | Refused | | | |
| 7.3 | Client viewer looks at engineers' visits | Names are shown; email addresses and phone numbers are not | | | |
| 7.4 | Settings → Data retention | Shows how long alert messages and old sign-in records are kept | | | |

## Sign-off

| | Name | Role | Date | Signature |
|---|---|---|---|---|
| Translumania | | | | |
| Project team | | | | |
