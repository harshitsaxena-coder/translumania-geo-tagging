# NFC tag writing guide and test checklist (task E4-6)

For the person who writes, tests and installs the NFC tags. Read it all once before writing any tag.

> **Status: no real (production) tags may be written yet.** The tag domain is not confirmed
> (see section 1). Until it is, write **test tags only**: created in a local or staging environment,
> physically labelled **TEST**, and never installed on a console.

---

## 1. Decide the tag domain first (it can never change)

Every tag holds a URL like `https://<tag domain>/t/<token>`. Once a tag is written **and locked**,
that URL is permanent. If the domain stops working, every installed tag stops working and must be
physically replaced.

**Recommendation:** a dedicated, permanent sub-domain **owned by the client**, used only for tags,
for example `https://tag.<client-domain>`.

- Owned by the client (not by us, not by a cloud provider's default hostname such as
  `*.azurewebsites.net` or `*.amazonaws.com`), so it survives a change of vendor or hosting.
- Used only for tags, so the main application can move (new host, new domain) and `tag.<client-domain>`
  simply redirects `/t/<token>` to wherever the field app lives. A redirect must keep the path.
- Needs a valid TLS certificate, renewed automatically, for as long as consoles are in service.

Configure it as `GEO_TAG_BASE_URL` (the API refuses to start in staging/production unless it is
`https://`). **The project owner confirms the final domain in writing before any production tag is
written.**

## 2. Tags and tools

| Item | Choice |
|---|---|
| Tag chip | NXP **NTAG213** (144 bytes; our URL is about 50 bytes) |
| Form factor | Adhesive sticker, ≥ 25 mm. **Check the console surface:** ordinary NFC stickers do not work on metal. If the mounting spot is metal, use *on-metal* (ferrite-backed) NTAG213 tags |
| Writing app | **NXP TagWriter** (Android or iPhone, free) |
| Tag list | The CSV from **Create tags** in the admin dashboard (`code,url`), or the `create-tags` CLI |
| Labels | Printed TG-code sheet from **Print labels** (codes only, no URLs) |

Menu names below may differ slightly between app versions; the test run (section 6) confirms the exact
steps on the sample tags before the full batch.

## 3. Handling the CSV (it contains secrets)

- The CSV is the **only copy** of the tag URLs. The system stores only a fingerprint of each token
  and can't show the URL again.
- Keep it on the writing phone / laptop only. Don't email it, upload it to chat tools, or print the
  URLs.
- Once every tag in the batch is written, **locked** and checked, delete the file (and its copies,
  for example in Downloads or messaging apps).
- Lost the file before writing? An administrator revokes those tags in the dashboard and creates a
  new batch. Nothing else is needed.

## 4. Write one tag

1. Stick the printed **TG code label** next to (not on top of) the tag, or write the code on the tag
   backing, so tag and code stay together.
2. Open **NXP TagWriter** → *Write tags* → *New dataset* → **Link / URL**.
3. Paste the **url** from the CSV row whose **code** matches the label. Don't type it by hand.
4. Write, holding the top of the phone (Android: centre of the back) on the tag until the app
   confirms.
5. **Check it** (section 5) before locking.
6. **Lock it** (section 4a).
7. Tick the row in the checklist (section 6).

### 4a. Locking is mandatory

An unlocked tag can be rewritten by anyone with a phone to point at a fake site that imitates the
login page. Every tag must be **permanently locked (made read-only) after it has been written and
checked**.

- In TagWriter use the write options to **protect / permanently lock** the tag (NTAG213 supports a
  permanent read-only lock). Do **not** use a password-protection option instead of the permanent
  lock.
- Locking is **irreversible**. A wrong URL on a locked tag means the tag must be revoked in the
  dashboard and physically replaced.
- After locking, try to write a different URL to the same tag: the app must report that the tag is
  read-only (test step 8 below).

## 5. Check a written tag

With the screen **unlocked**:

- **Android:** NFC on (Settings → Connected devices → NFC). Tap: the browser opens the tag URL.
- **iPhone (XS or newer):** hold the top of the phone to the tag; tap the notification that appears.

Then sign in to the field app:

| Signed in as | Expected screen |
|---|---|
| Sales | **New tag TG-xxxx** with *Register this console* |
| Service engineer | **Not registered yet** (until sales registers the console) |

"Tag not recognised" means the URL doesn't match any tag in that environment (wrong CSV, wrong
environment, or a typo); stop and check before locking.

## 6. Test run on 10 sample tags (Android + iPhone)

Use **10 test tags** created in **local or staging** (the dialog shows *Test tags*), label them
**TEST**, and record results here. Repeat on at least one Android phone and one iPhone the field
staff actually use.

Phones used: Android ____________________ · iPhone ____________________ · Date ________ · Tester ________

| # | TG code | Written | Android tap opens app | iPhone tap opens app | Sales sees "New tag" | Locked | Rewrite refused | Read distance (cm) | On console surface works |
|---|---|---|---|---|---|---|---|---|---|
| 1 | | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | | ☐ |
| 2 | | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | | ☐ |
| 3 | | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | | ☐ |
| 4 | | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | | ☐ |
| 5 | | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | | ☐ |
| 6 | | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | | ☐ |
| 7 | | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | | ☐ |
| 8 | | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | | ☐ |
| 9 | | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | | ☐ |
| 10 | | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | | ☐ |

Also check, once per phone:

- [ ] Tapping while **signed out** shows the sign-in page, then returns to the same tag after sign-in.
- [ ] A tag **revoked** in the dashboard shows "Tag no longer in use".
- [ ] With **mobile data off**, tapping shows "No connection" (not the sign-in page); turning data back
      on continues automatically.
- [ ] The tag still reads through the console's protective cover / case, if any.
- [ ] The adhesive holds after wiping with the hospital's usual disinfectant.
- [ ] Note the exact TagWriter menu path for **write** and **permanent lock** here:
      ______________________________________________

**Pass criteria:** all 10 tags read on both phones; all locked and rewrite refused; reliable reading
on the real console surface. Report results (or failures) to the project owner; E4-6 stays
**blocked** until then.

## 7. Production batch (only after the domain is confirmed and the test run passed)

1. Admin sets `GEO_TAG_BASE_URL` to the confirmed tag domain in **production**.
2. Admin creates the batch (350 + spares) in the production dashboard; the dialog must **not** show
   *Test tags*.
3. Write → check → lock → label, one tag at a time (sections 4–5); keep the checklist per batch.
4. Delete the CSV when done (section 3). Destroy leftover TEST tags so they can't be confused with real
   ones.
