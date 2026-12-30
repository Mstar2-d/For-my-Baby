# Email Notifications Setup — Google Cloud Console + Gmail (free)

Emails are sent **directly from your own Gmail** using Google Cloud Console's **Gmail API** (no Brevo, no verification codes from third parties, no "Sent with Brevo" footer).

Why this works great on Render's free plan:
- Uses **HTTPS port 443** (`gmail.googleapis.com` and `oauth2.googleapis.com`), so Render's block on SMTP ports 25/465/587 doesn't matter.
- **Gmail API is free** — no billing account, no credit card.
- Google authenticates the email itself, so inbox placement is better and there is **no "via brevosend.com"** label.
- Emails are saved in the sender Gmail's **Sent** folder automatically.
- Free Gmail allows ~500 recipients/day (this site will only send a handful).

## Which emails go to whom

Each partner gets a designed HTML email (plus a plain-text fallback) — **never** an email about their own action, except **Monthsary / Anniversary** which goes to **both** of you.

| Event | Who gets emailed | Details inside | Button opens |
|---|---|---|---|
| Maryan seals a **new letter** | Mariah (`READER_EMAIL`) | Paper-style letter card, From/To, Manila date & time, word count, letter text (up to 2,800 chars) | `/read/<id>` |
| Mariah sends a **reply** | Maryan (`WRITER_EMAIL`) | Full reply, quote from the original letter, reply #, From/Sent details | `/letter/<id>#replies` |
| **Class added** on schedule | The other partner | Subject, whose class, day(s) (multi-day adds = one email), time range, room, who added it, when | `/schedule` |
| **Class edited** on schedule | The other partner | **Before → After** table (old struck out vs. new) + updated details. *Nothing changed = no email.* | `/schedule` |
| **Class removed** on schedule | The other partner | Removed subject, whose schedule, day, time, room, removed by, when | `/schedule` |
| **Monthsary / Anniversary** | **Both** Maryan and Mariah (separate emails, each with their own name) | Milestone card, days together, start date, next occasion, love note | `/schedule` |

**Quiet by design:** editing a letter, deleting letters/replies, empty saves/replies, and non-monthsary days send **no** emails. Links work even when logged out: you land on the exact page after signing in.

**Pressing Reply in your email app** writes straight to your partner's real email address (via `Reply-To`).

---

## Important concept: ONE sender Gmail, TWO receiving inboxes

All emails are sent **FROM one Gmail account** (the one you authorize with Google).
That **one** Gmail account can send to **both** your Gmail and Mariah's Gmail — Mariah never has to set up anything in Google Cloud.

> **Critical for Personal mode:** A Google Cloud app in **Personal mode** can *only* be authorized by the **exact Google account that created it**.
> So create the Google Cloud project **while signed into the Gmail account you want emails to come FROM** (for example, Maryan's Gmail). If you create it on Account A and later try to sign in with Account B, Google shows `client_user_mismatch`.

---

## Step-by-step: Google Cloud Console (Personal mode)

### 1. Sign into the right Google account in your browser
Open Chrome/Edge and make sure you are signed into **the Gmail account that will send the emails** (e.g. Maryan's Gmail).

### 2. Create a Personal mode project + OAuth Desktop client (one screen)
1. Open Google's official Personal mode page:
   **https://console.cloud.google.com/auth/overview/personal**
2. It will create (or let you pick) a Personal mode project — you can leave the default name or call it `for-my-baby`.
3. Under **Application type**, choose **Desktop app** (not Web application). Enter any name, e.g. `For My Baby Mailer`.
4. Leave **"Use this client for an AI-powered agent" unchecked**.
5. Tick the **Terms of Service** checkbox and click **Continue**.
6. In the **"OAuth client created"** dialog:
   - Click **Download JSON** (saves a file like `client_secret_...json` into your `Downloads` folder), **and**
   - Also copy the **Client ID** and **Client secret** into a temporary note on your PC just in case.
   - *(Google warns that after you close this dialog, the full Client secret is no longer shown in full for download — downloading the JSON saves you from that.)*

> **Why Personal mode?** Per Google's official docs, Personal mode needs **no app verification**, shows **no "unverified app" warning screen**, and has **no 7-day token expiration**. It only authorizes the one Google account that created it — which is exactly what we want.

### 3. Enable the Gmail API (don't skip this!)
1. Open **https://console.cloud.google.com/apis/library/gmail.googleapis.com**
2. Look at the **project dropdown at the very top-left** of the page — make sure it shows the Personal mode project you just created (not some other project!).
3. Click the blue **Enable** button and wait a few seconds for it to finish.

### 4. Run the automatic sign-in script on your PC
In PowerShell inside `C:\Users\Admin\PycharmProjects\For-my-Baby`:

```powershell
.\.venv\Scripts\python.exe gmail_auth.py
```

What happens:
1. If you didn't pass `--client-json`, the script automatically looks in your **Downloads** folder for the `client_secret_...json` you just downloaded.
   - If you saved it somewhere else, run instead:
     `.\.venv\Scripts\python.exe gmail_auth.py --client-json "C:\full\path\to\client_secret_xxx.json"`
2. Your browser opens **Google's real sign-in page** on a temporary local address (`http://127.0.0.1:<port>`).
3. Choose your sender Gmail account and click **Continue / Allow** on:
   **"Send email on your behalf"**
   *(This permission only lets the app send emails. It cannot read, open, or delete your emails.)*
4. The browser tab shows **"Your Gmail is connected! 💌"** — go back to PowerShell.
5. The script verifies the refresh token, saves everything into a **git-ignored `.env` file** (so local testing works immediately), and asks if you want to send a **test email** right now (press Enter for Yes). Check your inbox!
6. It also prints a block of values under **"ADD THESE ENVIRONMENT VARIABLES ON RENDER"**. Keep that PowerShell window open until you have copied those 5 values into Render. (If you close it before copying them, don't worry — the exact same values are saved in your local `.env` file. Never paste that `.env` file into GitHub or chat.)

> **Note:** Don't re-run `gmail_auth.py` repeatedly unless needed — Google keeps a limit of ~100 live refresh tokens per client/account (old ones get replaced). Re-running once to fix a problem is completely fine.

---

## Alternative if Personal mode isn't shown in your console (External + In production)

If `https://console.cloud.google.com/auth/overview/personal` doesn't load or isn't offered to your account, use a regular project — just set it to **In production** so tokens don't expire every 7 days:

1. Open **https://console.cloud.google.com/auth/overview** → click **Get started**.
   - App name: `For My Baby` · User support email: your Gmail → Next.
   - Audience: **External** → Next.
   - Contact email: your Gmail → agree to policy → **Continue / Create**.
2. Enable the **Gmail API**: **https://console.cloud.google.com/apis/library/gmail.googleapis.com** → **Enable**.
3. Go to **Clients** (left menu under Google Auth Platform, or APIs & Services → Credentials) → **Create client** (or **Create credentials → OAuth client ID**):
   - Application type: **Desktop app** → Name: `For My Baby Mailer` → **Create**.
   - Copy the **Client ID** and **Client secret**.
4. Go to **Audience** (left menu) and click **Publish app** → confirm. Status must say **In production** (not *Testing* — Testing tokens expire every 7 days!).
5. Run `.\.venv\Scripts\python.exe gmail_auth.py`, paste your Client ID and Client secret when prompted.
6. The first time you authorize, Google may show **"Google hasn't verified this app"**. That is expected for an unverified personal app: click **Advanced** (bottom-left) → click **Go to For My Baby (unsafe)** → click **Continue / Allow**. Your token will still be long-lived because the app is *In production*.

---

## Set environment variables on Render

In **Render Dashboard → your web service → Environment → Add Environment Variable**, add the 5 values printed by `gmail_auth.py` plus the email/site settings:

| Key | Value |
|---|---|
| `EMAIL_PROVIDER` | `gmail` |
| `EMAIL_FROM` | The exact Gmail you authorized with (also written in `.env` — `gmail_auth.py` fills it for you) |
| `GOOGLE_CLIENT_ID` | `1234567890-abc...apps.googleusercontent.com` (from `gmail_auth.py` output) |
| `GOOGLE_CLIENT_SECRET` | `GOCSPX-...` (from `gmail_auth.py` output) |
| `GOOGLE_REFRESH_TOKEN` | `1//0g...` (long string from `gmail_auth.py` output) |
| `WRITER_EMAIL` | **Maryan's** Gmail address (receives reply emails, and monthsary) |
| `READER_EMAIL` | **Mariah's** Gmail address (receives new-letter emails, and monthsary) |
| `SITE_URL` | `https://<your-app-name>.onrender.com` (no trailing slash — used in email buttons) |
| `EMAIL_FROM_NAME` | Optional display name in the From line, e.g. `Maryan 💌` or `For My Baby` (default `For My Baby`) |

Also confirm your existing vars are still set: `SECRET_KEY`, `DATABASE_URL`, `WRITER_PASSWORD`, `READER_PASSWORD`, `TIMEZONE` (`Asia/Manila`), and `START_DATE` (default `2026-06-15`).

You can **delete `BREVO_API_KEY`** on Render (not required — `gmail` also takes priority automatically when `GOOGLE_CLIENT_ID` and `GOOGLE_REFRESH_TOKEN` are set).

Then click **Manual Deploy → Deploy latest commit** (or push your commit to GitHub so Render auto-deploys). Saving env variables on Render also triggers a redeploy. Start command stays **`gunicorn main:app`** — no new Python packages are needed.

---

## Test on your PC (locally)

Because `gmail_auth.py` saves your `.env` file, `main.py` and `email_preview.py` automatically read it locally. On **Render**, real dashboard environment variables always override `.env` (and `.env` is never uploaded to GitHub because it's git-ignored).

```powershell
# Check what's configured (never prints full secrets):
.\.venv\Scripts\python.exe email_preview.py --status

# Open all email designs in your browser (writes email_previews\index.html):
.\.venv\Scripts\python.exe email_preview.py

# Send one of every real email design to ONE address (replace with your own email):
.\.venv\Scripts\python.exe email_preview.py --send all --to "your.email@gmail.com"

# Or send to the real partners' addresses (letter -> READER_EMAIL, reply -> WRITER_EMAIL, schedule/monthsary -> both):
.\.venv\Scripts\python.exe email_preview.py --send all

# Run the full website locally:
.\.venv\Scripts\python.exe main.py
```

Then open `http://127.0.0.1:5000` in two browsers (normal + incognito):
- Log in as **Maryan** (`maryan123` locally) → seal a new letter → **check Mariah's inbox**.
- Log in as **Mariah** (`mariah123` locally) → reply → **check Maryan's inbox**.
- Add / edit / delete a class → **the other partner's inbox** gets the schedule email.
- Click the **💌 Email us** button on the monthsary banner → **both** get the monthsary card.

*(Local `main.py` uses a local `letters.db` SQLite database, separate from your live Neon database.)*

---

## Monthsary timing & optional 8:00 AM morning delivery

Monthsary emails are sent **once per monthsary date**, tracked atomically in the database (safe across redeploys and multiple Render workers):

- **Without any scheduler (default):** sent automatically the first time either partner opens `/schedule` on monthsary day (Philippine time).
- **With a free scheduler (sends at ~8:00 AM before either of you opens the site):**
  1. Set a secret `CRON_SECRET` environment variable on Render (any random string, e.g. 32 characters).
  2. Create a free cron job at <https://cron-job.org>:
     - Schedule: **every day at 8:00 AM**, timezone **`Asia/Manila`**.
     - URL: `https://<your-app>.onrender.com/cron/monthsary?key=<your-CRON_SECRET>`
  3. The endpoint only sends on real monthsary/anniversary days and respects the once-per-date limit — on other days it returns `{"ok": true, "sent": 0}`.

On monthsary day there is also a **💌 Email us** button on the glowing dashboard banner to resend to both on demand.

## Optional switches

- `EMAIL_LETTERS=false` — turn off new-letter emails only.
- `EMAIL_REPLIES=false` — turn off reply emails only.
- `EMAIL_SCHEDULE=false` — turn off class/schedule emails only.
- `EMAIL_MONTHSARY=false` — turn off monthsary emails only.
- `EMAIL_ENABLED=false` — pause all emails without deleting any keys.

---

## Troubleshooting (exact errors and fixes)

| Error / symptom | Why it happens | Exact fix |
|---|---|---|
| `client_user_mismatch` during browser sign-in | Project is in **Personal mode**, and you tried to authorize a **different** Google account than the one that created it | Click **Use another account** on Google's page and sign in with the Gmail that created the Personal mode project. |
| `access_denied` during browser sign-in | You clicked Cancel instead of Allow | Run `gmail_auth.py` again and click **Allow**. |
| `redirect_uri_mismatch` or `invalid_client` when exchanging code | OAuth client was created as **Web application** instead of **Desktop app** (or Client ID/secret typo) | Create a **Desktop app** OAuth client and download its new JSON, then run `gmail_auth.py --client-json "..."` again. |
| `Gmail API HTTP 403` mentioning `Gmail API has not been used` / `accessNotConfigured` | The **Gmail API is not enabled** in the selected Google Cloud project | Go to **https://console.cloud.google.com/apis/library/gmail.googleapis.com**, check the top-left project dropdown, click **Enable**, then try again. |
| `Gmail API HTTP 403` mentioning `insufficient` / `scope` / `permission` | The token was created without the `gmail.send` permission | Run `gmail_auth.py` again and tick/allow **"Send email on your behalf"**. |
| `EMAIL_FROM` hint / 400 invalid From | `EMAIL_FROM` doesn't match the Gmail that authorized (or belongs to a different token) | Set `EMAIL_FROM` to the exact `EMAIL_FROM` line `gmail_auth.py` wrote into `.env` and printed for Render. |
| `Google token refresh failed (HTTP 400)` / `invalid_grant` | Refresh token was revoked or expired. Causes: **changed Gmail password** (revokes Gmail-scope tokens), revoked app at Google Account permissions, deleted OAuth client, or token came from a **Testing** status app (7-day expiry) | Run `.\.venv\Scripts\python.exe gmail_auth.py` again locally (15 seconds) and update `GOOGLE_REFRESH_TOKEN` on Render. |
| Google consent screen says app isn't verified | Using **External** project that isn't verified | Use **Personal mode** (`console.cloud.google.com/auth/overview/personal`) to skip verification screens, or click **Advanced → Go to … → Continue** on an External + **In production** project. |
| Test email lands in Spam (rare) | New sender's first email to a recipient | Open it, click **Not spam**, and save the sender to Contacts. Gmail-to-Gmail API emails are DKIM-authenticated, so this improves quickly. |
| Monthsary button says "Email isn't set up yet" | `GOOGLE_CLIENT_ID` / `GOOGLE_REFRESH_TOKEN` missing in that environment | Locally: run `gmail_auth.py` (writes `.env`). On Render: add the Google env vars above and redeploy. |

### Security reminders
- **Never** commit `.env` or `client_secret_*.json` to git — both are already listed in `.gitignore`.
- **Never** paste `GOOGLE_REFRESH_TOKEN` or `GOOGLE_CLIENT_SECRET` into code, GitHub issues, or messages.
- You can view or revoke the app's access anytime at **https://myaccount.google.com/permissions**.
- If you ever lose `GOOGLE_REFRESH_TOKEN`, you can copy it from your local `.env` file (or re-run `gmail_auth.py`).
