# Manual testing guide (baby steps)

For the project owner: how to try every feature that exists today, by hand, on your Mac (and
optionally on a phone). Each step says **what to do** and **what you should see**. Tick the box when
it matches; if it doesn't, note the step number and what you saw.

What exists today: sign-in and sessions, user management, NFC tags (create, resolve, revoke,
replace), the field app's tag screens, offline/error screens, camera/GPS capture, label reading,
console registration (E8) and engineer verification with Verified / Needs review / Exception (E9).
Also built: alerts with the admin inbox and alert emails (Mailpit locally), and the dashboard
data (consoles, console history, visits, Overview numbers). Also built: maps, CSV downloads, the Settings screen and the hospital list with import.

Time needed: about 55 minutes for Parts 1–6b.

---

## Part 0 — One-time setup (skip if already done)

Open the VS Code terminal at the repository root.

0.1 Tools are installed (Python 3.12+, uv, Node 22, pnpm 10, PostgreSQL 16 running):
```bash
python3 --version; uv --version; node --version; pnpm --version
/opt/homebrew/opt/postgresql@16/bin/pg_isready
```
- [ ] Every command prints a version; the last one says `accepting connections`.

0.2 Dependencies and database:
```bash
make install
make migrate
```
- [ ] `make migrate` finishes without an error.

0.3 Local photo storage (Rancher Desktop must be running):
```bash
make storage-up
```
- [ ] Ends with `Bucket geo-images: created` (or `already exists`).

0.4 Browser for automated browser tests (only needed for Part 7):
```bash
pnpm exec playwright install chromium
```

## Part 1 — Start the apps

Your Mac already uses ports **8000** and **5173** for another project, so these commands use
**8010** (API) and **5175** (admin). Open **four terminal tabs** (VS Code: `+` in the terminal panel),
all at the repository root, and run one command per tab. Leave them running.

Tab 1, API:
```bash
cd services/api && GEO_REFRESH_COOKIE_SECURE=false GEO_TAG_BASE_URL=http://localhost:5174 \
  GEO_CORS_ORIGINS='["http://localhost:5175","http://localhost:5174"]' \
  uv run uvicorn app.main:create_app --factory --port 8010
```
Tab 2, vision service:
```bash
cd services/vision && uv run uvicorn app.main:create_app --factory --port 8100
```
Tab 3, admin dashboard:
```bash
GEO_API_PROXY=http://127.0.0.1:8010 pnpm --filter @geo/admin-web exec vite --port 5175
```
Tab 4, field app:
```bash
GEO_API_PROXY=http://127.0.0.1:8010 pnpm --filter @geo/field-web dev
```

1.1 In a fifth tab:
```bash
curl -s http://127.0.0.1:8010/readyz
```
- [ ] Prints `{"status":"ok","database":"up"}`.

If a tab says *port already in use*, something (for example Claude's own test servers) is still
running on it: `lsof -nP -iTCP:<port> -sTCP:LISTEN` shows what; stop it or ask Claude to.

## Part 2 — Create your test accounts

2.1 Your admin account (choose a password: 10+ characters, letters and numbers, not containing
your email name):
```bash
make admin EMAIL=you@example.com NAME="Your Name"
```
- [ ] Prints `Admin created: you@example.com`.

2.2 Demo users, one per field/viewer role (pick one password for all of them, e.g. `Demo-test-2026`):
```bash
make seed-demo
```
- [ ] Prints `Demo data: 5 hospitals and 5 users created`.

You now have: `demo.sales1@example.com` (Sales), `demo.engineer1@example.com` (Service engineer),
`demo.viewer@example.com` (Client viewer), all with the demo password.

## Part 3 — Admin dashboard: sign-in and users

Open **http://localhost:5175** in Chrome.

3.1 Sign in with your admin account.
- [ ] You land on **Overview**; the sidebar shows Overview, NFC tags, Users.

3.2 Reload the page (Cmd+R).
- [ ] You stay signed in (the session survives reloads).

3.3 Open **Users** → **New user**. Fill Email `test.engineer@example.com`, Full name `Test Engineer`,
Role *Service engineer*, Initial password `Field-work-2026` → **Create user**.
- [ ] "User created" appears; the user is in the list.

3.4 Try a weak password: **New user**, any email, Initial password `short`.
- [ ] The form refuses it before sending (10–128 characters, letters and numbers).

3.5 Search: type `engineer` in **Search users**.
- [ ] The list narrows as you type.

3.6 Deactivate: on *Test Engineer* click **•••** → **Deactivate** → confirm.
- [ ] Status becomes *Inactive*. Reactivate it the same way.

3.7 You can't lock yourself out: on your own row, **•••**.
- [ ] *Deactivate* is greyed out.

3.8 Sign out: click your name/avatar at the bottom of the sidebar → **Sign out**.
- [ ] You're on the sign-in page; reloading keeps you signed out.

3.9 Lockout: sign in as `test.engineer@example.com` with a wrong password **5 times**, then once with
the right password (`Field-work-2026`).
- [ ] Every attempt, including the 6th, says *"Invalid email or password. After 5 failed attempts the
      account is locked for 15 minutes."* (Same message whether the account exists, is locked or the
      password is wrong: nobody can probe which emails exist.)

3.10 Unlock: sign in as yourself → Users → *Test Engineer* **•••** → **Reset password** → set
`Field-work-2027` → save.
- [ ] Message says the password was reset; signing in as the engineer with `Field-work-2027` works.
      (This account is for the field app, so the dashboard tells it to use the field app; that's
      correct.)

## Part 4 — Admin dashboard: NFC tags

Signed in as admin at **http://localhost:5175**.

4.1 Open **NFC tags** → **Create tags** → Number of tags `3` → **Create tags**.
- [ ] Title shows *Tags TG-xxxx – TG-yyyy created*.
- [ ] A yellow **Test tags** warning (you're not in production).
- [ ] A red warning: *Save this file now. It is the only copy of the tag URLs.*
- [ ] The CSV is shown in a box: first line `code,url`, then 3 rows with `http://localhost:5174/t/…`.

4.2 Safeguards before saving:
- Press **Esc**, click outside the dialog. → [ ] The dialog stays open.
- **Done** button. → [ ] Greyed out.
- Click **Users** in the sidebar. → [ ] *"Leave without saving the tag file?"* → click **Stay**.
- Press Cmd+R. → [ ] Chrome asks *"Reload site?"* → click **Cancel**.

4.3 **Download CSV**.
- [ ] A file named `geo-tags-TG-xxxx-TG-yyyy-TEST.csv` downloads. Keep it open; Part 5 uses it.

4.4 **Print labels** → look at the print preview → Cancel.
- [ ] Only the TG codes (each marked TEST) in a grid. No URLs, no QR codes, no other page content.

4.5 Tick **I have saved the file** → **Done**.
- [ ] The dialog closes; the 3 tags are listed as *Unassigned*.

4.6 Search and filter: type one TG code in **Search tags**; then set the status filter to *Unassigned*.
- [ ] The list narrows accordingly.

4.7 Revoke the **third** tag: **•••** → **Revoke** → click **Revoke tag** with an empty reason.
- [ ] *"Enter a reason"*. Type `Test: damaged` → **Revoke tag** → status *Revoked*, reason shown.
- [ ] Revoked tags have no **•••** menu (revoking is final).

4.8 Read-only viewer: sign out, sign in as `demo.viewer@example.com`.
- [ ] NFC tags page lists the tags but there is no **Create tags** button and no **•••** menus; there is
      no Users page.

## Part 5 — Field app: tapping tags (on your Mac)

Use Chrome with the phone view: open DevTools (Cmd+Opt+I) → device toolbar (Cmd+Shift+M) → pick
*Pixel 7*. "Tapping a tag" = opening the tag's URL from the CSV.

5.1 Open the URL of the **first** tag from the CSV while signed out.
- [ ] *"Sign in to continue with the tag you tapped."*

5.2 Sign in as `demo.sales1@example.com`.
- [ ] You return to the same tag: **New tag TG-xxxx** with **Register this console**.
- [ ] **Register this console** opens a "coming in the next release" screen (E8).

5.3 Open the **second** tag's URL (still Sales) — same screen. Now sign out (home → your initials at the top right → **Sign out**) and
sign in as `demo.engineer1@example.com`, then open the second tag's URL again.
- [ ] **Not registered yet** (engineers can't use a tag that sales hasn't registered).

5.4 Open the **third** (revoked) tag's URL.
- [ ] **Tag no longer in use**.

5.5 Change one letter in a tag URL's last part and open it.
- [ ] **Tag not recognised**. Open `http://localhost:5174/t/bad` → **Invalid tag link**.

5.6 Server unreachable (simulates no signal; "Offline" mode would block the page itself, so block
only the API): DevTools → **⋮** → More tools → **Network request blocking** → tick *Enable network
request blocking* → **+** → pattern `*/api/*` → Add. Reload the first tag's page.
- [ ] **No connection** (not the sign-in page, and you're still on the tag's URL).
- Untick *Enable network request blocking*, then tap **Try again**.
- [ ] The tag screen appears again without signing in. (On a real phone, coming back online
      continues automatically.)

5.7 Keep me signed in: sign out. On the sign-in page untick **Keep me signed in on this phone**.
- [ ] The text below changes to *"You'll be signed out when you close the browser."*
- Sign in, then DevTools → Application → Cookies → `http://localhost:5174` → `geo_refresh`.
- [ ] *Expires* says **Session** (ticked would show a date ~30 days ahead).

5.8 Admin in the field app: sign out, sign in with your admin account.
- [ ] *"Use the admin dashboard"*.

## Part 5b — Camera, GPS and barcode ("Check camera & GPS")

Works on your Mac (webcam) at `http://localhost:5174`, or on a phone (needs HTTPS for camera and GPS
on a phone; see Part 8). Have one of the console label photos open on your phone's screen (or a
printout) to show to the camera.

5b.1 Sign in as `demo.engineer1@example.com` → on Home tap **Check camera & GPS**. Allow location
and camera when the browser asks.
- [ ] *Location found (accurate to about N m)*. (On a Mac N can be large: Wi-Fi location.)
- [ ] A live camera preview.

5b.2 Hold the label photo in front of the camera, barcode (the small square pattern next to the
serial) inside the frame, steady, 15–25 cm away.
- [ ] *Serial read from barcode: 53941* (or the serial of the label you show) appears within a few
      seconds.

5b.3 **Take a test photo**.
- [ ] A preview of the photo. If it is blurry you see *"The photo looks blurry"* with **Retake** /
      **Use anyway**; otherwise **Use photo**. Try once while moving the camera: the blur warning
      should appear.

5b.4 **Use photo** → **Test upload**.
- [ ] *Uploading… %* then *Checking the photo…*, then *"Upload works. The photo passed the quality
      checks."* Uploading the same scene twice may say *"already uploaded"* (duplicate check).

5b.5 Block access to check the messages: in Chrome's address bar → site settings → set Camera and
Location to *Block* → reload.
- [ ] *"Location is blocked…"* and *"Camera access is blocked…"* with **Try again**. Set them back to
      *Allow*.

## Part 5c — Label reading (vision service, from the terminal)

With Tab 2 (vision) running. Uses the four real label photos in the repository.

5c.1 Read one label:
```bash
curl -s -X POST -H "X-Internal-Token: local-dev-vision-secret-0123456789abcdef" \
  -H "Content-Type: image/jpeg" \
  --data-binary @services/vision/tests/fixtures/labels/label-53941.jpg \
  "http://127.0.0.1:8100/v1/label?allowed_ref=825D&allowed_ref=825Dx" | python3 -m json.tool | head -30
```
- [ ] `"serial": {"value": "53941", "source": "barcode", ..., "match": true}`
- [ ] `"ref": {"value": "825Dx", ..., "allowed": true}` and `"mfg_date": {"value": "2024-08-01", ...}`

5c.2 Repeat with `label-46893.jpg`, `label-47074.jpg`, `label-47878.jpg`.
- [ ] Serial, REF (825D) and date match what is printed on each photo.

5c.3 Your own photo: take a photo of a real console label with your phone, AirDrop it to the Mac and
run 5c.1 with its path.
- [ ] Each field is either correct or `null`, never wrong. Send me any photo where a field is wrong.

## Part 6 — Register a console (sales), then verify + replace

Needs Parts 1–2 (the demo data includes 5 hospitals) and a tag from Part 4 that is still
*Unassigned*. Use the Mac's webcam (or a phone, Part 8) and show it a console label photo on your
phone's screen. In Chrome, allow camera and location for `localhost:5174`.

6.1 As `demo.sales1@example.com`, open the unassigned tag's URL → **Register this console**.
- [ ] *Label photo · Step 1 of 6*, live camera.

6.2 Hold the label in view → **Take label photo** → **Use photo**.
- [ ] *Uploading…*, *Reading the label…*, then **Check details** with Serial, Model (REF) and
      Manufacturing date filled in, each with a small tag (*Barcode* / *Read from label*).
- [ ] If the photo was blurry or repeated you see a warning with **Retake** / **Continue** instead.

6.3 Change one letter of the serial.
- [ ] The tag next to it becomes *Edited*. Change it back. Try Model → *Other…*: a text field
      appears. Choose 825D/825Dx again → **Continue**.

6.4 Hospital list.
- [ ] *Nearest first, based on your location* (distances in km). Pick one. (Or **Hospital not in the
      list? Add it**: it is created for admin review.)

6.5 Floor `2`, Room `Cath Lab 1`, condition **Good** → **Continue**. Then **Take console photo** →
**Use photo**.

6.6 **Review**: the summary and *Location found* → **Register console**.
- [ ] **Console registered** with serial, model, hospital; any review notes listed in plain words.

6.7 Reload the page halfway through a second registration (another unassigned tag).
- [ ] It resumes at the same step; the label photo isn't taken again.

6.8 Sign in as `demo.engineer1@example.com` and open the registered tag's URL.
- [ ] **Verify console** with the serial, hospital, floor and room you entered. Verifying it is
      Part 6b.

6.9 Admin dashboard → NFC tags: the tag is *Active* on the console. **•••** → **Replace tag** → pick
another unassigned tag → reason → **Replace tag**.
- [ ] Old tag URL → *Tag no longer in use*; new tag URL → *Verify console* (as the engineer).

## Part 6b — Verify a console (engineer)

Needs the console registered in Part 6, signed in as `demo.engineer1@example.com`, camera and
location allowed. Use a **new** photo every time (point the camera at something different): a photo
uploaded before is treated as reused.

6b.1 Open the registered tag's URL → **Start verification**.
- [ ] *Console photo · Step 1 of 3* with the serial and hospital above the camera.

6b.2 **Take console photo** → **Use photo**.
- [ ] A clean photo goes straight to **Check details**. (A blurry or repeated photo shows a warning
      with **Retake** / **Continue**.)

6b.3 Check details.
- [ ] Floor, room and exact location are filled in from the registration; *Condition today* shows
      *last time: Good* and nothing is selected.
- [ ] **Continue** without a condition → *Choose the console's condition today.*

6b.4 Choose **Good** → **Continue** → **Review** shows *Location found* → **Submit verification**.
- [ ] **Verified**: *The console is where it should be*, and the distance (a few metres).
- [ ] **Done**, then open the tag's URL again: *Last verified* now says *just now* (or a minute ago).

6b.5 Verify again with a new photo, but change Floor to `3` on *Check details*.
- [ ] Next to Floor: *· was: 2*, and a note that an administrator will confirm the change.
- [ ] Review lists *You changed: Floor: 2 → 3*.
- [ ] Result **Needs review** with *Floor changed from 2 to 3. An administrator will confirm the
      change.* (The console's floor stays 2 until an admin accepts it, a later task.)

6b.6 Optional (Chrome DevTools → ⋮ → More tools → **Sensors** → Location: set latitude 0.02 higher
than yours, roughly 2 km). Verify again with a new photo.
- [ ] Result **Exception** with *You are 2.0 km from where this console was registered (allowed
      100 m).*

6b.7 Halfway through a verification, reload the page.
- [ ] It resumes at the same step with your answers; the photo isn't taken again.

## Part 6d — Tag not working (engineer)

Needs a registered console (Part 6) and the engineer account. Location allowed; stand where the
console was registered (or set the location in DevTools → Sensors).

6d.1 Home → **Tag not working?** (only engineers see it).
- [ ] *Tag not working* with three tips, **Scan the console label** and *Can't read the label?*.

6d.2 **Scan the console label** → photograph the console's label → **Use photo**.
- [ ] *Reading the label…*, then **Is this the console?** with serial, model, hospital, location.
- [ ] If you show a label of a console that isn't registered: *No console with serial … is
      registered* with **Retake** / **Choose nearby**.

6d.3 **Yes, verify this console** → console photo (a new one) → *Check details* → **Good** →
**Continue** → **Submit verification**.
- [ ] Header says *Verify console · label <serial>*.
- [ ] Result **Needs review** with *The console was identified from its label because the NFC tag
      wasn't used. The tag may need replacing.*

6d.4 Back on Home → **Tag not working?** → *Can't read the label?*
- [ ] Consoles within 2 km, nearest first, with distances. **Verify the chosen console** without
      choosing anything → *Choose the console.* Choose one and **Other** without text → *Describe
      the reason.*
- [ ] Choose a console + **Tag damaged** → verify → **Needs review** with *chosen from the nearby list
      (Tag damaged)*.

6d.5 Do 6d.4 again within 7 days (any console).
- [ ] Result **Exception**: *You have chosen 2 consoles from the nearby list in the last 7 days.*

6d.6 Sign in as sales and open `localhost:5174/scan`.
- [ ] *Only service engineers can verify a console … ask your administrator for a new tag.*

## Part 6e — Alerts and alert emails (admin)

Do Parts 6b and 6d first (they create alerts). Have `make up` running for the Mailpit inbox; if you
use the dev servers (`localhost:5174/5175`), the dev API must be started with the Mailpit settings
(docs/notifications.md, "Local development").

6e.1 Open **http://localhost:8025** (Mailpit).
- [ ] One email per administrator for each new alert, e.g. *[Geo Tagging] Exception: Location
      mismatch · <serial> at <hospital>*. Open one: message, console, time and an *Open the alert*
      link.

6e.2 Dashboard (`localhost:5175` or `:8080`) as admin.
- [ ] Sidebar **Alerts** shows a number (red when an exception is open). Overview shows an *Open
      alerts* tile; clicking it opens Alerts.

6e.3 **Alerts**.
- [ ] Exceptions are listed first. Filters: status (Open / Resolved / Dismissed / All), type,
      severity, search by serial.
- [ ] Click the floor-change alert from 6b.5 (*Details to confirm*): the panel shows the visit, a
      *Record / This visit* table with **Floor 2 → 3** highlighted, every check, and the photo
      (click to enlarge).

6e.4 **Accept change** → the dialog explains it → type a note → **Accept change**.
- [ ] The alert is *Resolved* with your note and name; the action buttons disappear.
- [ ] Open the console's tag as the engineer: the floor is now **3** (the record changed only now).

6e.5 Open the 2 km alert (*Location mismatch*, from 6b.6) → **Approve relocation** (or **Dismiss**
with a note if the visit was a test).
- [ ] Resolved/Dismissed; when a console has no open alerts left its status becomes *Verified*.

6e.6 Open another alert → **Acknowledge** → **Assign to** another admin.
- [ ] Status *Acknowledged*; the assignee shows in the list.

6e.7 Sign in as `demo.viewer@example.com` and open Alerts.
- [ ] Everything is visible, with no action buttons.

6e.8 Optional, terminal: `docker compose -f infra/backend.compose.yml --env-file infra/.env exec api
python -m app.cli test-notification --email you@example.com`
- [ ] *Email: sent*, and the test email appears in Mailpit.

## Part 6f — Consoles, visits and the Overview (admin)

Do Parts 6, 6b and 6d first so there is data. Dashboard as admin.

6f.1 **Overview**.
- [ ] Tiles: Open alerts, Consoles, Verified recently (%), Overdue, Visits (30 days) with "x this
      week · y% without the tag". Click *Overdue*: the Consoles list opens filtered to overdue.
- [ ] *Console status* bar with counts; click a status to see those consoles. *Needs attention*
      lists open exceptions (click one: the alert opens). *Recent visits* shows the latest visits.

6f.2 **Consoles** (sidebar).
- [ ] Every console with hospital, floor/room, status, last verified (orange *Overdue* tag when no
      visit for 60 days), open-alert count and tag code.
- [ ] Search a serial; filter by status and *Overdue only*; click column headers to sort. The address
      bar changes: copy it into a new tab and the same view opens.

6f.3 Click a serial (**Console detail**).
- [ ] Cards *Console*, *Where it is* (recorded position, allowed distance), *Verification*.
- [ ] **History**: the registration and every visit with outcome, engineer, how it was identified,
      distance, problems and photos (click to enlarge).
- [ ] **Edit details** → change *Exact location* → **Save changes**: the card updates and the
      **Audit trail** tab shows *Record changed · exact location: … → …* with your name.

6f.4 **Retire** a test console → type a reason → **Retire console**.
- [ ] Status *Retired*, its open alerts are gone from Alerts (dismissed with your reason), and the
      edit/retire buttons disappear. Tapping its tag as the engineer says the console is retired.

6f.5 **Visits** (sidebar).
- [ ] All visits newest first; filter by outcome, method and a date range. *Engineers* tab: visits
      per engineer (7/30/90 days); click a name to see only their visits.

6f.6 Sign in as `demo.viewer@example.com`.
- [ ] Consoles, detail and Visits are visible; no *Edit details* / *Retire*.

## Part 6g — Maps (admin)

Needs the map file once: `make tiles` (about 285 MB download, a few minutes), then `make up` (or the
admin dev server on `localhost:5175`, which serves it too). Do Parts 6–6d first so consoles exist.

6g.1 **Overview** → *Console map*.
- [ ] A street map of Pune with numbered clusters; zoom in and the clusters split into coloured dots
      (green Verified, amber Needs review, red Exception, blue Pending).
- [ ] Click a dot → popup with the serial → click it → the console opens.
- [ ] Bottom-right credit: *© OpenStreetMap contributors · Protomaps* (once).

6g.2 **Consoles** → switch **List / Map** to *Map*.
- [ ] Same filters apply (try *Exception* or *Overdue only*); the line above says how many consoles
      are shown. The address bar has `view=map` (shareable).

6g.3 Open a console.
- [ ] *Map* card: navy dot = recorded position, teal circle = allowed distance, coloured dots =
      latest visits (click one: date, outcome, engineer, distance).

6g.4 **Alerts** → open a *Location mismatch*.
- [ ] Under *Visit*: a small map with the recorded position, the circle and where the engineer stood.

6g.5 Optional (Chrome DevTools → Network): map requests go only to `/tiles/basemap.pmtiles` on our
own address, with status **206** (partial content).


## Part 6h — Downloads, Settings and Hospitals (admin)

6h.1 **Download CSV.** Consoles → choose *Exception* → **Download CSV**.
- [ ] A file `consoles-<date>.csv` downloads and a message says how many rows.
- [ ] Open it in Excel / Google Sheets: names (incl. "°", "—") show correctly, times are India
      time, only the Exception consoles are listed.
- [ ] Same on Visits (try a date range) and Alerts.

6h.2 **Settings** (sidebar → Settings).
- [ ] The values match what the system uses (allowed distance 100 m, overdue 60 days, models
      825D / 825Dx).
- [ ] Change *Overdue after* to 61 → **Save visits** → "Visits saved…". Reload: still 61, and
      "Last changed … by <you>".
- [ ] Try 1000 → the form refuses ("Between 1 and 730"). Put it back to 60 and save.

6h.3 **Hospitals** (sidebar → Hospitals).
- [ ] The list shows hospitals; a hospital a sales person added shows *Pending review* →
      **Approve** → *Active*.
- [ ] **Edit** a hospital, change the PIN code, save.
- [ ] Switch to *Map*: hospitals with a position appear as dots.

6h.4 **Import hospitals.** Hospitals → **Import hospitals** → **Download a sample file**, add a line
with a made-up hospital *without* latitude/longitude and one with a bad PIN (e.g. `41`), upload it.
- [ ] Counts appear (new / will update / already in the list / with errors); the bad PIN row says
      "pincode: should be 6 digits".
- [ ] **Find positions**: rows are looked up one per second (needs internet); found ones show
      "Found: <address>" and a dot on the map; a made-up one says "Not found" → type a latitude and
      longitude for it.
- [ ] **Import N hospitals** → "N added, …". The hospitals are on the list as *Active*.
- [ ] Import the same file again → everything "already in the list"; nothing is duplicated.

6h.5 **Empty and error views.**
- [ ] Consoles → search for `zzzz` → "No consoles match these filters" with **Clear filters**.
- [ ] Stop the API (`docker compose -f infra/backend.compose.yml --env-file infra/.env stop api`), open Visits → a red
      message with **Try again**; start it again → **Try again** loads the list.


## Part 6i — Security basics (admin)

6i.1 **Passwords.** Users → *Add user*. As the initial password try `Christopher` (a common
password) → refused: "This password is too common". Then try `quiet harbour lantern` (letters and
spaces only) → accepted.
- [ ] Both behave as described.

6i.2 **Settings → Data retention.**
- [ ] Shows 90 days (alert emails/SMS) and 30 days (sessions); 3 days is refused (minimum 7).

6i.3 **Too many sign-ins.** On the sign-in page enter a wrong password quickly 8–10 times.
- [ ] After a few tries: "Too many attempts. Please wait a few seconds and try again." The button
      is usable again; after ~10 s a correct password signs you in.

6i.4 **Headers** (Chrome DevTools → Network → any request → Headers).
- [ ] `content-security-policy`, `x-frame-options: DENY`, `x-content-type-options: nosniff` are
      present, each once.


## Part 6j — Extra questions (admin + field)

6j.1 **Settings → Extra questions → Add a question.** "UPS connected", *Yes / no*, *Verification
only*, **Required** on → **Save extra questions**.
- [ ] Saved; reload shows it.

6j.2 **Field app (engineer)**, verify any console → *Check details*.
- [ ] "UPS connected" appears with Yes / No; **Continue** without answering says
      'Answer "UPS connected".'; tap *Yes* (it turns teal) → continue → submit.

6j.3 **Dashboard → the console → History.**
- [ ] The visit shows "UPS connected: Yes". **Visits → Download CSV** has an "UPS connected" column.

6j.4 Back in Settings, switch the question's **Shown** off → save.
- [ ] The field form no longer asks it; the earlier answer is still shown on the console.


## Part 6k — Guided tours and Help

6k.1 **Dashboard, first time.** Sign in as a new administrator (or, in Help, switch "Show tours
automatically" off and on, and use a private window).
- [ ] The welcome tour points at the numbers, what needs attention, the map, the menu and Help;
      Next / Back / close work; it does not come back by itself afterwards.

6k.2 **Help menu** (sidebar → Help).
- [ ] "How to handle an alert" and "Set up the system" replay; the setup tour moves through Users,
      NFC tags, Hospitals and Settings.
- [ ] "Step-by-step guides" opens Help; each guide shows a picture per step; **Print or save as
      PDF** gives a clean printout without the menu.

6k.3 **Field app (engineer and sales).**
- [ ] On first sign-in a short tour shows the tag panel, Check camera & GPS, (engineers) Tag not
      working?, and the account menu.
- [ ] Each step of a registration / verification shows a green tip once; "Got it" hides it.
- [ ] Account menu: "Show me around" replays the tour; "Show tips again" brings the tips back;
      "Step-by-step guides" shows only your role's guides.

6k.4 **PDF guides** in `docs/guides/` open with one picture per step (for training sessions).

## Part 6c — Look and feel (field app and dashboard)

6c.1 Open `localhost:5174` (field app) in a normal desktop browser window.
- [ ] Sign-in is split: navy panel on the left (logo, "Every console registered, located and
      verified.", three points), sign-in card on the right.
- [ ] Make the window narrow (or use Chrome DevTools' phone view): the navy header shows *Welcome
      back* and the sign-in card overlaps it.

6c.2 Sign in as the engineer.
- [ ] Home: navy header with the logo, *Hello, …* and a teal role pill; a large *Tap a console's
      NFC tag* panel; a *Check camera & GPS* row.
- [ ] Tap your initials (top right): name, email and **Sign out**. Press Escape or tap elsewhere:
      the menu closes.
- [ ] On a wide window the app sits in a framed column instead of a strip floating on the page.

6c.3 During registration and verification (Parts 6 and 6b):
- [ ] The step bar and *Step n of N* are in the navy header.
- [ ] On *Check details*, a field you change gets an amber border and "· was: …".
- [ ] Results are a full-width coloured banner: green tick **Verified**, amber **Needs review**, red
      cross **Exception**, with *To review* / *What doesn't match* and *Checks passed* lists.

6c.4 Open `localhost:5175` (dashboard).
- [ ] Sign-in uses the same split layout; the sidebar is navy with a teal highlight.
- [ ] Overview shows four tiles: *Tags on consoles*, *Tags ready to use*, *Revoked tags*, *Field
      staff* (admins only), plus **Add user** / **Create tags** buttons.
- [ ] NFC tags and Users: every table row is the same height; actions are a ⋮ icon button.

## Part 7 — Automated checks (one command each)

```bash
GEO_TEST_ADMIN_DSN="postgresql://$USER@127.0.0.1:5432/geo_test" make test   # all unit/API tests
make build                                                                  # production bundles
E2E_ADMIN_URL=http://localhost:5175 E2E_FIELD_URL=http://localhost:5174 \
E2E_ADMIN_EMAIL=you@example.com E2E_ADMIN_PASSWORD='<your password>' \
  pnpm exec playwright test --grep-invert "headers|grants camera"           # browser tests (Part 1 running)
```
- [ ] `make test` ends without errors (API 195 tests, vision 58, web 104).
- [ ] `make build` ends without errors.
- [ ] Playwright: all tests passed (the 2 header tests need the gateway; see the Technical Guide,
      "Production-like check without building images").

## Part 8 — Optional: a real phone and a test NFC tag

Only with **test** tags, labelled TEST. Follow `docs/nfc-tag-writing.md` for writing and locking.

8.1 Find your Mac's Wi-Fi address: `ipconfig getifaddr en0` (e.g. `192.168.29.20`). Phone and Mac on
the same Wi-Fi (your home network only: this exposes the dev server on the network).

8.2 Restart Tab 1 and Tab 4 with the address (replace `192.168.29.20`):
```bash
# Tab 1
cd services/api && GEO_REFRESH_COOKIE_SECURE=false GEO_TAG_BASE_URL=http://192.168.29.20:5174 \
  GEO_CORS_ORIGINS='["http://localhost:5175","http://localhost:5174","http://192.168.29.20:5174"]' \
  uv run uvicorn app.main:create_app --factory --port 8010
# Tab 4
GEO_API_PROXY=http://127.0.0.1:8010 pnpm --filter @geo/field-web exec vite --host
```
8.3 Create new tags in the dashboard (their URLs now use the Mac's address). On the phone, open one
URL in the browser, then write another one to a test tag with NXP TagWriter and tap it.
- [ ] Same screens as Part 5 on the phone. Record results in the checklist in
      `docs/nfc-tag-writing.md` section 6.

Note: camera and GPS (coming in E7) will need HTTPS on a phone; plain `http://<ip>` is fine for
today's screens.

## Part 9 — Clean up (optional)

- Stop the four tabs with **Ctrl+C**.
- Test data lives in your local `geo` database only. To start fresh:
  `cd services/api && uv run alembic downgrade base && uv run alembic upgrade head`, then repeat Part 2.

## What to send back

For any unticked box: the part and step number (e.g. "4.2 Esc closed the dialog"), what you saw, and a
screenshot if possible. For API errors, the *reference* / `request_id` shown in the message.
