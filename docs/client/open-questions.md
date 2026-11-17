# Open questions for Translumania

Everything we need from you before go-live, in one place. Items marked **blocking** hold up the
next step.

| # | Topic | What we need | Why | Status |
|---|---|---|---|---|
| 1 | **NFC tag address** (blocking) | The permanent address to write on every tag, e.g. `https://tag.<your-domain>` | It cannot change once tags are written; we need it before writing the real tags | Open |
| 2 | **NFC tags** (blocking) | Order 385 tags (350 + 10% spare): NXP **NTAG213** adhesive stickers, at least 25 mm; **on-metal** (ferrite-backed) versions if the mounting spot on the console is metal. **10 samples first** | We test writing, locking and tapping on Android and iPhone with the samples before writing all tags | Open |
| 3 | **Staging server** (blocking) | A server and two addresses, or approval for us to arrange one (see [Infrastructure request](infrastructure-request.md)) | Your team tests on staging before production | Open |
| 4 | Hospital list | Your list of hospitals as a spreadsheet (CSV): name, city; optional state, PIN code, address, region, latitude, longitude | Sales pick the hospital from it; the import checks and locates each hospital | Open |
| 5 | Label photos | 30–50 photos of real console labels taken with phones in the field: some with glare, at an angle, in dim light | We measure how reliably labels are read and tune it | Open |
| 6 | Email relay | An alerts mailbox on your email service (SMTP with TLS) and its settings | Alert emails to administrators | Open |
| 7 | SMS (optional) | Whether you want SMS alerts, and which route: a phone running SMS Gateway, or a DLT-registered provider | SMS alerts for exceptions | Open |
| 8 | Dashboard network restriction | Option A, B or C, and your office/VPN address ranges (see [Network restriction](network-restriction.md)) | Who can reach the dashboard | Open |
| 9 | How long to keep visits and photos | A retention period (e.g. the life of the console, or N years) | India's DPDP Act: keep personal data only as long as needed. Alert messages and old sign-in records are already cleaned up automatically | Open |
| 10 | Extra questions | Any questions you want sales or engineers to answer (e.g. "UPS connected?") | Configured in Settings, no development needed | Open |
| 11 | Accounts | Names and emails of administrators and client viewers; the sales and engineer list | We create accounts for staging and production | Open |
| 12 | Acceptance | Who signs off the [acceptance checklist](uat-checklist.md), and the target dates | Planning the acceptance sessions | Open |
| 13 | Google Maps on the dashboard | Agree that the dashboard uses Google Maps (Google sees the map area viewed and the viewer's IP address, not your console list), and which Google Cloud account pays (free tier with a daily cap) | Mention in your privacy notice; we switch to our own OpenStreetMap maps if you prefer | Open |

## Hospital list format (item 4)

A CSV file (Excel → Save As → CSV UTF-8) with a header row. Required columns: `name`, `city`.
Optional: `state`, `pincode` (6 digits), `address`, `region`, `latitude`, `longitude`. Up to 2,000
hospitals per file. Hospitals without coordinates are located automatically and can be checked on
a map before import. Example:

```
name,city,state,pincode,address,region,latitude,longitude
Ruby Hall Clinic,Pune,Maharashtra,411001,"40, Sassoon Road",West,18.5312,73.8772
Jehangir Hospital,Pune,Maharashtra,411001,32 Sassoon Road,West,,
```

## Label photos (item 5)

Please send the photos as taken by the phone (no editing, no screenshots). Include, if possible:
labels in good light; with reflections or glare; photographed at an angle; in dim rooms; partly
dirty or scratched labels. Tell us the console's real serial number for each photo so we can check
the result.
