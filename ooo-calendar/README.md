# Elsewhere. A team vacation / OOO calendar

*Elsewhere* (the name is just `app_title` in the config, so call it what you like) is a modern, self-hosted time-off calendar for a team. It runs on a plain **Apache** server with **no internet access**. There are no CDNs, no npm builds and no pip installs; the backend uses only the Python standard library.

![Month view, Studio theme](docs/month-studio.jpg)

| Team timeline (Midnight) | Request form (Beach) | Year heatmap (Headline) |
|---|---|---|
| ![](docs/team-midnight.jpg) | ![](docs/request-beach.jpg) | ![](docs/year-headline.jpg) |

## Features

- **Five views:** Month (multi-day bars, drag to select), Week (cards per day), **Team timeline** (one row per person, with a "people out" count row), Year (heatmap and stats) and List.
- **Shaded days:** weekends, holidays, office closures and **off Fridays** (every other Friday, the 2nd and 4th Friday, every Friday, or an explicit list). All of these are set in `config/config.json`.
- **Working-day maths:** the form shows live how many working days a request uses and skips holidays, off Fridays and weekends. Half days are supported.
- **Email notifications** through a single hook file where you plug in your own Python mailer (see below). Each message has an HTML body, a text body and an `.ics` attachment.
- **Remembers who you notify:** the people you emailed last time are filled in for your next request. They're stored on the server per person and also in the browser.
- **Search everything** with <kbd>Ctrl K</kbd> or <kbd>/</kbd>: people, notes, holidays, dates ("dec 2026", "2027-01-15") and commands ("theme beach", "week view").
- **14 themes:** Studio (the clean default), Midnight (dark), Headline (bold editorial), Deep Space, Launch Day (rockets), Lab (science), Beach, Terminal (coding), Synthwave, Aurora, Alpine, Deep Sea, Forest and Coffee. Each one changes the accent colour and the artwork on the "Today" card, and each person's choice is saved in their browser.
- **Conflict hints:** the form tells you who else is out on those dates and warns when the number of people out reaches `staffing_alert`.
- **Out-of-office auto-reply generator:** open a request and click *Auto-reply* to copy ready-made text for Outlook.
- **Calendar feeds:** subscribe to the team (or just yourself) from Outlook via an `.ics` URL. You can also export to CSV or `.ics`, and print.
- Keyboard shortcuts (press <kbd>?</kbd>), mobile layout, WCAG AA contrast (checked with axe-core), and `prefers-reduced-motion` support.

## Folder layout

```
ooo-calendar/
├── index.html            the app (open this in a browser)
├── assets/               app.js, app.css, themes.css, favicon.svg
├── api/
│   ├── ooo.cgi           Apache CGI entry point  (must be executable)
│   ├── ooo_core.py       all backend logic (stdlib only)
│   ├── notify_hook.py    ★ plug your email module in here
│   └── wsgi.py           optional mod_wsgi entry point
├── config/config.json    ★ holidays, off Fridays, types, permissions…
├── data/                 SQLite database + notifications.log (created automatically)
├── dev_server.py         local preview server
└── tests/                python3 -m unittest discover tests
```

## Install on Apache (about 5 minutes)

You need Apache 2.4 with `mod_cgi`/`mod_cgid` and Python 3.8 or newer on the server.

1. **Copy the folder** to the web root, for example `/var/www/html/ooo`.

2. **Enable CGI and .htaccess overrides.**
   - Debian/Ubuntu: `sudo a2enmod cgid headers && sudo systemctl reload apache2`
   - RHEL/Rocky/Alma: `mod_cgi` is usually already loaded.
   - Allow the bundled `.htaccess` files to apply, in your site config:
     ```apache
     <Directory /var/www/html/ooo>
         AllowOverride All
     </Directory>
     ```
     If you'd rather not use `.htaccess`, put the same directives straight into the vhost (see *Apache without .htaccess* below).

3. **Permissions.** The API must be executable, and Apache's user must be able to write `data/`:
   ```bash
   cd /var/www/html/ooo
   chmod 755 api/ooo.cgi
   sudo chown -R www-data:www-data data      # RHEL: apache:apache
   ```
   With **SELinux** enforcing (RHEL family):
   ```bash
   sudo chcon -t httpd_sys_script_exec_t api/ooo.cgi
   sudo chcon -R -t httpd_sys_rw_content_t data
   ```

4. **Check Python.** The CGI starts with `#!/usr/bin/env python3`. If Apache can't find `python3` on its PATH, change that first line to the full path, e.g. `#!/usr/bin/python3.11`. If you copied the files from Windows, make sure the line endings are LF (`sed -i 's/\r$//' api/ooo.cgi`).

5. **Smoke test:**
   ```bash
   curl http://your-server/ooo/api/ooo.cgi?action=health     # → {"ok": true}
   ```
   Then open `http://your-server/ooo/` and the welcome screen asks for your name and email.

If something fails, the Apache `error_log` shows Python tracebacks, and a 500 from the API includes the error message in its JSON.

## ★ Plug in your email module

Open **`api/notify_hook.py`**. The calendar calls `send_notification(...)` whenever a request is created, changed or cancelled. Recipients, subject, text and HTML bodies, and an `.ics` invite are already prepared. By default the hook only writes each message to `data/notifications.log`, so you can confirm everything works first. Then replace the body with a call to your module:

```python
from my_mailer import send_email      # your existing module (put it in api/ or on PYTHONPATH)

def send_notification(recipients, subject, body_text, body_html, ics, **context):
    send_email(to=recipients, subject=subject, body=body_html, html=True)
    return True
```

- `context` has `event` ("created" / "updated" / "cancelled"), `request`, `previous`, `actor` and `config`, if you want to customise per event.
- If your function **raises**, the request is still saved, the user sees "saved, but the email failed: …", and the traceback goes to `data/notifications.log`.
- Who gets the email: the people listed on the request, plus `notifications.always_notify` from the config, plus the requester when `cc_requester` is true. The requester can untick "Email the people above" on any request.

## Configuration (`config/config.json`)

Changes apply on the next page load; no restart is needed.

| Key | What it does |
|---|---|
| `app_title`, `org_name` | Name in the header and in emails. |
| `app_url` | Full URL of the calendar; emails include an "Open the team calendar" link when set. |
| `email_domain` | e.g. `"corp.example.com"`. Lets people type just `jsmith` in the notify box. |
| `default_theme` | Theme for first-time visitors (each person can change their own). IDs: `minimal midnight editorial space rockets science beach coding synthwave aurora mountains ocean forest coffee`. |
| `week_start` | `0` Sunday, `1` Monday. Users can override this in their profile. |
| `weekend_days` | e.g. `["sat","sun"]` or `["fri","sat"]`. |
| `staffing_alert` | Highlight days when this many people are out (`0` turns it off). |
| `data_dir` | Where the SQLite DB lives (relative to the app folder, or absolute). You can also use the env var `OOO_DATA_DIR`. |
| `types` | Kinds of time off: `id`, `label`, `color` (`emoji` is accepted but no longer shown). Add `"counts_as_time_off": false` for things like *Working remotely* so they're shown but not counted. |
| `notifications` | `enabled`, `always_notify` (e.g. a team distribution list), `cc_requester`, `subject_prefix`. |
| `permissions` | See *Who can edit what* below. |

### Holidays

Rules are calculated for every year automatically, so there's nothing to update each January:

```json
{ "name": "Christmas Day",   "rule": "fixed",       "month": 12, "day": 25, "observed": true },
{ "name": "Thanksgiving",    "rule": "nth_weekday", "month": 11, "weekday": "thu", "n": 4 },
{ "name": "Memorial Day",    "rule": "nth_weekday", "month": 5,  "weekday": "mon", "n": -1 },
{ "name": "Day after Thanksgiving", "rule": "nth_weekday", "month": 11, "weekday": "thu", "n": 4, "offset_days": 1 },
{ "name": "Good Friday",     "rule": "easter",      "offset_days": -2 },
{ "name": "Company picnic",  "rule": "date",        "date": "2027-06-11" }
```

- `observed: true` moves Saturday holidays to Friday and Sunday holidays to Monday.
- `n: -1` means "last".
- `from_year` / `until_year` limit a rule to certain years.

**Closures** shade a whole range as "office closed":

```json
"closures": [ { "name": "Winter shutdown", "start": "2026-12-24", "end": "2027-01-01" } ]
```

### Off Fridays

```json
"off_fridays": {
  "enabled": true,
  "label": "Off Friday",
  "mode": "biweekly",          // "biweekly" | "nth_of_month" | "all" | "list"
  "anchor": "2026-01-09",      // biweekly: any one off Friday; every 2 weeks from it is off
  "nth": [2, 4],               // nth_of_month: e.g. 2nd and 4th Friday (-1 = last)
  "dates": [],                 // extra one-off dates (any mode; the only source in "list" mode)
  "exclude": [],               // dates that are NOT off even though the rule says so
  "skip_if_holiday": true      // a holiday on an off Friday shows as the holiday
}
```

(JSON doesn't allow comments; they're shown here only to explain each key.)

## Who can edit what

The app needs to know who the user is:

- **With Apache authentication (recommended)**, e.g. Basic auth against LDAP or Kerberos/SSPI, Apache sets `REMOTE_USER` and the calendar trusts it (`permissions.trust_remote_user`). `DOMAIN\jsmith` becomes `jsmith@` + `remote_user_domain` (or `email_domain`). People can then only edit or cancel their own requests. A minimal example:
  ```apache
  <Directory /var/www/html/ooo>
      AuthType Basic
      AuthName "OOO Calendar"
      AuthBasicProvider ldap
      AuthLDAPURL "ldap://dc.corp.example.com/DC=corp,DC=example,DC=com?sAMAccountName"
      Require valid-user
  </Directory>
  ```
- **Without authentication**, people enter their name and email the first time. This is an honour system: it stops accidents, not someone determined to edit another person's entry. That's usually fine on a closed network.

`permissions.admins` lists emails that can edit anyone's requests. `anyone_can_edit: true` turns the checks off entirely.

## Apache without .htaccess

If `AllowOverride` is off, put this in the vhost instead:

```apache
Alias /ooo /var/www/html/ooo
<Directory /var/www/html/ooo>
    Options -Indexes
    DirectoryIndex index.html
</Directory>
<Directory /var/www/html/ooo/api>
    Options +ExecCGI
    AddHandler cgi-script .cgi
    <FilesMatch "\.py$">
        Require all denied
    </FilesMatch>
</Directory>
<DirectoryMatch "/var/www/html/ooo/(data|config|tests)">
    Require all denied
</DirectoryMatch>
```

**mod_wsgi** (optional, faster than CGI): `WSGIScriptAlias /ooo/api/ooo.cgi /var/www/html/ooo/api/wsgi.py`.

If you move `api/`, update `window.OOO_API` near the top of `index.html`.

## Preview locally

```bash
cd ooo-calendar
python3 dev_server.py          # → http://localhost:8080
python3 -m unittest discover tests
```

## Backups

Everything lives in `data/ooo.sqlite3` (requests and each person's remembered recipients). Copy that file to back it up. Cancelled requests are kept with a `deleted` flag for auditing.

## Customising

- **Add a theme:** copy a `[data-theme="…"]` block in `assets/themes.css`, then add an entry to `THEMES` at the top of `assets/app.js`.
- **Fonts:** the app uses system fonts so it works offline. If Inter or JetBrains Mono is installed on the users' machines, it's picked up automatically.
