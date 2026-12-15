# Elsewhere. A team vacation / OOO calendar

*Elsewhere* (the name is just `app_title` in the config, so call it what you like) is a modern, self-hosted time-off calendar for a team. It runs on a plain **Apache** server with **no internet access**. There are no CDNs, no npm builds and no pip installs; the backend uses only the Python standard library.

![Month view, Studio theme](docs/month-studio.jpg)

| Team timeline (Midnight) | Request form (Beach) | Year heatmap (Headline) |
|---|---|---|
| ![](docs/team-midnight.jpg) | ![](docs/request-beach.jpg) | ![](docs/year-headline.jpg) |
| **Reports** | **Admin** | **TV mode (Deep Space)** |
| ![](docs/reports-studio.jpg) | ![](docs/admin-studio.jpg) | ![](docs/tv-space.jpg) |

## Features

- **Five views:** Month (multi-day bars, drag to select), Week (cards per day), **Team timeline** (one row per person, with a "people out" count row), Year (heatmap and stats) and List.
- **Teams and programs:** people belong to a functional team *and* to program teams. Pick one from the **Group** menu (Team timeline, the sidebar, or <kbd>Ctrl K</kbd>) and every view shows only that group; the Team timeline lists the whole roster so you can see who's in as well as who's out. Groups come from Contrail's team/program directory when both apps run together, or from `config/config.json`.
- **Shaded days:** weekends, holidays, office closures and **off Fridays** (every other Friday, the 2nd and 4th Friday, every Friday, or an explicit list). All of these are set in `config/config.json`.
- **Working-day maths:** the form shows live how many working days a request uses and skips holidays, off Fridays and weekends. Half days are supported.
- **Email notifications** through a single hook file where you plug in your own Python mailer (see below). Each message has an HTML body, a text body and an `.ics` attachment.
- **Remembers who you notify:** the people you emailed last time are filled in for your next request. They're stored on the server per person and also in the browser.
- **Search everything** with <kbd>Ctrl K</kbd> or <kbd>/</kbd>: people, notes, holidays, dates ("dec 2026", "2027-01-15") and commands ("theme beach", "week view").
- **14 themes:** Studio (the clean default), Midnight (dark), Headline (bold editorial), Deep Space, Launch Day (rockets), Lab (science), Beach, Terminal (coding), Synthwave, Aurora, Alpine, Deep Sea, Forest and Coffee. Each one changes the accent colour and the artwork on the "Today" card, and each person's choice is saved in their browser.
- **Conflict hints:** the form tells you who else is out on those dates and warns when the number of people out reaches `staffing_alert`.
- **Out-of-office auto-reply generator:** open a request and click *Auto-reply* to copy ready-made text for Outlook.
- **Calendar feeds:** subscribe to the team (or just yourself) from Outlook via an `.ics` URL. You can also export to CSV or `.ics`, and print.
- **Repeating entries:** every week, 2 weeks or 4 weeks until a date (e.g. "remote every Friday"). One email covers the whole series, and you can cancel one occurrence or it and all later ones.
- **Hand-off notes:** what's in flight and who to ask. They go in the email, in the `.ics` description, and in the day-before reminder.
- **International travel tick box:** when ticked, the form shows your help text and a link to your company's extra approval steps. The trip is marked in the calendar, the email, the `.ics` invite, the CSV and the day-before reminder.
- **Blackout dates** (release freezes, quarter end) shown hatched on the calendar. `warn` shows a warning in the form; `block` refuses the booking unless an admin makes it. Sick leave is exempt by default.
- **Undo and change log:** cancelling shows an *Undo* button; every request has a *History* button; admins see the full log on the admin page and can restore anything that was cancelled.
- **Reports** (<kbd>R</kbd>): days off per month, per person and per type for any range, with a table view and CSV export, plus a "Due for a break" list of people with no time off in 6 months and nothing booked.
- **TV mode** (<kbd>D</kbd> or `#/tv`): a full-screen "who's out today" board for a wall screen. It updates itself and rolls over at midnight.
- **Admin page:** edit holidays (with a live preview), off Fridays, closures, blackouts, team name, staffing alert and the scheduled emails in the browser; browse the change log; restore cancelled requests; make and download backups.
- **Scheduled emails:** a day-before reminder to the person going out (with an auto-reply to paste and their hand-off notes) and an optional Monday "who's out this week" digest. Plus a nightly database backup.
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
│   ├── scheduled.py      daily job: reminders, weekly digest, backups (run from cron)
│   └── wsgi.py           optional mod_wsgi entry point
├── config/config.json    ★ holidays, off Fridays, types, permissions…
├── data/                 SQLite database, backups/, notifications.log (created automatically)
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
| `blackouts` | Periods when time off is discouraged or blocked. See *Blackout dates* below. |
| `digest` | Weekly "who's out" email: `enabled`, `weekday` (`"mon"`), `recipients` (falls back to `notifications.always_notify`), `include_next_week`. |
| `reminders` | `enabled`: email people the working day before their time off starts. |
| `international` | The international travel tick box: `enabled`, `label`, `help` (shown when ticked), `link_url` (your approval page; must start with `https://`, `http://`, `mailto:` or `/`), `link_text`, `types` (type ids to show it for; empty means all). **The shipped help text and link are placeholders: change them.** |
| `backups` | `enabled`, `keep` (how many daily copies to keep, default 30), `dir` (default `data/backups`). |

Admins can also change `org_name`, `staffing_alert`, `holidays`, `off_fridays`, `closures`, `blackouts`, `digest` and `reminders` and `international` on the **admin page**. Those changes are stored in the database and win over `config.json`; each section has a *Reset to config.json* button. Everything else is file-only.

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

### Blackout dates

```json
"blackouts": [
  { "name": "Release freeze", "start": "2027-03-01", "end": "2027-03-12", "mode": "block" },
  { "name": "Quarter end",    "start": "2027-03-29", "end": "2027-03-31", "mode": "warn",
    "exempt_types": ["sick", "parental"] }
]
```

`mode` is `warn` (default) or `block`. `exempt_types` defaults to `["sick"]`. Types with `"counts_as_time_off": false` are never affected. Admins can always book through a block.

### Teams and programs (the Group picker)

```json
"groups": {
  "source": "auto",
  "list": [
    { "id": "gnc",            "name": "GNC",            "kind": "functional", "members": ["tnguyen", "ann@example.com"] },
    { "id": "program-falcon", "name": "Program Falcon", "kind": "program",    "members": ["apatel", "dlee", "tnguyen"] }
  ]
}
```

`kind` is `functional`, `program` or `group`; the menu groups them under those headings. Members are emails, or usernames (with `email_domain` appended). `source` is a URL returning `[{id, name, kind, members: [{username}]}]`. `auto` (the default) uses Contrail's `/contrail/api/v1/tenants?members=true` when the two apps are served together (it finds Contrail through `/toolset/apps.json`); use `""` to turn it off. Groups from both are merged. Programs whose member list is private in Contrail aren't offered.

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

### The admin page

The admin page (settings, change log, restore, backups) needs more than being listed in `admins`, because without Apache login anyone can type an admin's email:

- **With Apache login (`REMOTE_USER`)**, admins get in directly.
- **Without it**, set `permissions.admin_key` to a long random string in `config.json`. Admins are asked for it once and their browser remembers it. If no key is set, the admin page stays locked. The key is never sent to the browser by the server.

Set `permissions.reports_admin_only: true` to limit the Reports page to admins too (by default everyone can see it).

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

## Scheduled emails and backups

Reminders, the weekly digest and the nightly backup are run by one script. Schedule it once a day, early in the morning, as the same user Apache runs as (so it can write to `data/`):

```cron
# /etc/cron.d/ooo-calendar
15 6 * * *  www-data  /usr/bin/python3 /var/www/html/ooo/api/scheduled.py daily >> /var/www/html/ooo/data/scheduled.log 2>&1
```

On Windows, create a daily Task Scheduler task that runs `python.exe C:\path\to\ooo\api\scheduled.py daily`.

`daily` sends due reminders, makes the day's backup (once), and sends the digest if today is `digest.weekday` and it's turned on. Each part only runs once per day, so running it twice is harmless. Other commands:

```bash
python3 api/scheduled.py daily --dry-run              # print what would be sent; send nothing
python3 api/scheduled.py digest --to you@corp.com     # send this week's digest to just you now
python3 api/scheduled.py reminders --date 2027-03-05  # pretend it's another day
python3 api/scheduled.py backup                       # make a backup now
```

If `OOO_CONFIG` or `OOO_DATA_DIR` are set for Apache, set them for the scheduled task too.

## Backups

Everything lives in `data/ooo.sqlite3`: requests, remembered recipients, the change log and admin-page settings. The daily job writes a safe copy (SQLite's online backup, so it's fine while people are using the app) to `data/backups/ooo-YYYY-MM-DD.sqlite3` and keeps the last 30. Admins can also make and download a copy from the admin page.

To restore: stop Apache (or just make sure nobody's saving), copy the backup over `data/ooo.sqlite3`, and delete `ooo.sqlite3-wal` and `ooo.sqlite3-shm` if they exist. Cancelled requests are never deleted from the database, so a single cancelled entry can be brought back from the admin page without a restore.

Keep a copy somewhere other than the web server too: point `backups.dir` at a network share, or copy `data/backups/` off the box.

## Customising

- **Add a theme:** copy a `[data-theme="…"]` block in `assets/themes.css`, then add an entry to `THEMES` at the top of `assets/app.js`.
- **Fonts:** the app uses system fonts so it works offline. If Inter or JetBrains Mono is installed on the users' machines, it's picked up automatically.
