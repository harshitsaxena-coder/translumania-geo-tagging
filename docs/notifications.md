# Alerts and notifications (email / SMS)

Runbook for the alert notifications added in E11 (task E11-11). Read this when you set up email or
SMS for an environment, check that it works, or investigate a message that didn't arrive.

## How it works

1. A visit or a registration finds a problem (validation rules, E11), and the API raises an
   **alert** in the same database transaction. There is one open alert per console per type;
   repeats are added to it as occurrences.
2. When an alert is **created**, or **escalates** from *Needs review* to *Exception*, the API writes
   one row per channel per active administrator into the `notifications` table (the *outbox*),
   in that same transaction. If the visit is saved, its notifications are saved too; if not,
   neither is.
3. A **sender** delivers due rows:
   - by default, a background task inside the API process checks every
     `GEO_NOTIFY_INTERVAL_SECONDS` (15 s);
   - or a scheduler runs `python -m app.cli send-notifications` (set the interval to `0` then).

   Rows are locked with `FOR UPDATE SKIP LOCKED`, so several API replicas never send the same
   message twice.
4. **Failures are retried** after 1 min, 5 min, 30 min and 2 h. After the 5th failure the row is
   marked `FAILED` with a short reason in `last_error` (never credentials).
5. A slow or broken mail/SMS service **never slows down or breaks a visit**: visits only write
   rows; sending happens later.

| Channel | Default trigger | Recipients | Content |
|---|---|---|---|
| Email | *Needs review* and *Exception* | every active administrator with an email | severity, title, message, console (serial, hospital), time, link `GEO_ADMIN_BASE_URL/alerts?alert=<id>` |
| SMS | *Exception* only | every active administrator whose mobile is in E.164 form (`+91…`) | ≤ 160 characters: severity, title, console serial; no personal data |

Change the triggers without a deploy in `app_settings`, key `notifications`. Any of these fields
can be set; missing fields use the defaults:

```json
{"email_enabled": true, "sms_enabled": true,
 "email_min_severity": "REVIEW", "sms_min_severity": "EXCEPTION"}
```

Logs record ids and counts only (`notifications dispatched`, `alert raised`), never email
addresses or phone numbers.

## Local development: Mailpit

`make up` starts **Mailpit** (MIT licence, image `axllent/mailpit:v1.32.0`), a local email catcher.
The API sends every alert email to it, and nothing leaves your machine.

- Inbox: **http://localhost:8025**. The port is bound to 127.0.0.1 only, and the inbox keeps the last
  500 messages.
- Compose defaults: `GEO_SMTP_HOST=mailpit`, `GEO_SMTP_PORT=1025`, `GEO_SMTP_SECURITY=none`.
- To turn email off locally, set `GEO_SMTP_HOST=` (empty) in `infra/.env`.
- Running the API outside Docker (`localhost:5174` / `:5175` dev servers): email is off unless you
  set `GEO_SMTP_HOST`. Mailpit's SMTP port is published on 127.0.0.1:1025, so start the API with
  `GEO_SMTP_HOST=127.0.0.1 GEO_SMTP_PORT=1025 GEO_SMTP_SECURITY=none` (and `make up` running).

Mailpit is **not for production**. Remove it from the production compose, or leave it unused.

## Production email (SMTP)

Any SMTP server works: the client's Microsoft 365 or Google Workspace relay, a cloud service
(e.g. Amazon SES SMTP) or a self-hosted server. The code uses Python's standard library, so there
is no vendor SDK. TLS is **required** in staging/production: the API refuses to start with
`GEO_SMTP_SECURITY=none`.

| Setting | Example | Notes |
|---|---|---|
| `GEO_SMTP_HOST` | `smtp.office365.com` | empty = email off |
| `GEO_SMTP_PORT` | `587` | `465` with `tls` |
| `GEO_SMTP_SECURITY` | `starttls` | `starttls` (587), `tls` (465), `none` (local only) |
| `GEO_SMTP_USERNAME` / `GEO_SMTP_PASSWORD` | `alerts@<client-domain>` / app password | leave empty for an IP-allow-listed relay |
| `GEO_SMTP_FROM` | `Geo Tagging <alerts@<client-domain>>` | must be allowed to send from this address (SPF/DKIM on the client's domain) |
| `GEO_ADMIN_BASE_URL` | `https://admin.<client-domain>` | links in emails |

The API container needs outbound access to the SMTP host and port.

## SMS: SMS Gateway for Android (open source)

The SMS adapter speaks the API of **SMS Gateway for Android** (https://docs.sms-gate.app,
Apache-2.0 app and server). It sends texts through the SIM card of an Android phone. Three ways to
run it:

| Mode | Send URL (`GEO_SMS_GATEWAY_URL`) | Use |
|---|---|---|
| Cloud server (run by the project) | `https://api.sms-gate.app/3rdparty/v1/messages` | quickest; the phone needs internet |
| Private server (self-hosted, open source) | `https://<your-host>/api/3rdparty/v1/messages` | nothing leaves your infrastructure except the SMS itself |
| Local server on the phone | `http://<phone-ip>:8080/message` | same Wi-Fi only; **local testing only** (staging/production require `https://`) |

Setup:
1. Install the app on a dedicated Android phone with a SIM. Enable *Cloud server* (or *Local
   server*, or point it at your private server).
2. Copy the username and password the app shows into `GEO_SMS_GATEWAY_USERNAME` /
   `GEO_SMS_GATEWAY_PASSWORD`, and set `GEO_SMS_GATEWAY_URL`.
3. Give each administrator a mobile number in E.164 form (`+919800000000`) in **Users**.
4. Check it: `python -m app.cli test-notification --phone +919800000000`.

Request sent by the API: `POST <url>`, Basic auth, body
`{"textMessage": {"text": "<message>"}, "phoneNumbers": ["+91…"]}`. Any HTTP status below 300
counts as accepted; others are retried.

**Before production in India (client decision):** sending SMS from a phone SIM suits low-volume
internal alerts. Operators may limit it, and messages show the SIM's number. Business (A2P) SMS at
scale needs a DLT-registered sender ID and templates with a DLT-registered provider. If the client
chooses such a provider, add an adapter next to `send_sms` in
`services/api/app/modules/notifications/channels.py`. The outbox, retries and settings stay the
same.

## Check that it works

```bash
# From the api image or services/api, with the environment's settings loaded:
python -m app.cli test-notification --email you@example.com --phone +919800000000
# → "Email: sent" / "SMS: sent", or a short reason (e.g. "SMTP: ConnectionRefusedError")
python -m app.cli send-notifications    # send anything due right now; prints sent / retry / failed
```

Locally: make a visit 2 km from a console (MANUAL_TESTING Part 6b.6) and watch
http://localhost:8025.

## Troubleshooting

| Symptom | Check |
|---|---|
| Nothing queued | Is the channel configured (`GEO_SMTP_HOST` / `GEO_SMS_GATEWAY_URL`) and enabled in `app_settings.notifications`? Is the alert's severity at or above the minimum? Was the alert new or escalated (repeats of an open alert don't notify again)? Are there active administrators with an email / E.164 mobile? |
| Queued but not sent | API log line `startup complete` shows `"notifications": true`? If the interval is `0`, is `send-notifications` scheduled? |
| Retrying / failed | `select channel, status, attempts, last_error, next_attempt_at from notifications order by created_at desc limit 20;` |
| SMTP auth errors | App password / relay allow-list; `GEO_SMTP_SECURITY` matches the port |
| SMS HTTP 401 / 400 | Gateway username/password; number in E.164 form |
| Phone never sends | Phone online, app running and not battery-restricted; gateway queue in the app |

## Code map

- `services/api/app/modules/notifications/channels.py`: SMTP and SMS delivery.
- `services/api/app/modules/notifications/service.py`: recipients, message text, outbox
  dispatcher, background loop.
- `services/api/app/modules/alerts/generation.py`: which problems raise which alerts; it calls
  `enqueue_for_alert`.
- Tables: `notifications` (migration `0007_alerts_notifications.py`).
- Tests: `services/api/tests/test_notifications.py`; e2e `e2e/alerts.spec.ts` checks that Mailpit
  received the alert email.
