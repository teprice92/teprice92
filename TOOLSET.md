# Hangar

**Where the team's tools live.** Small, focused apps for a large engineering team, served together from one address so they share sign-in, theme and the team/program directory.

| App | Path | What it's for |
|---|---|---|
| **Contrail** | `/contrail/` | What the team has already built: a searchable catalog with AI-drafted cards, release notes from GitLab tags, and who depends on what. [README](contrail/README.md) |
| **Elsewhere** | `/ooo/` | Who's out, when: the vacation and OOO calendar. [README](ooo-calendar/README.md) |
| **Hangar** | `/` | The front door: who's out today, what's waiting on you, new releases, search, and a tile for every app (from `toolset/apps.json`). |

![Hangar](toolset/docs/hangar.jpg)

![Contrail logo](contrail/docs/logo-sheet.jpg)

## How they fit together

```
            browser ──► nginx (deploy/nginx.conf) ── SSO here (optional): sets X-Remote-User / X-Remote-Groups
                          ├── /            Hangar launcher (toolset/)
                          ├── /contrail/   ──► contrail (FastAPI) ──► postgres
                          │                    contrail-worker (jobs: releases, digests, webhooks, scans)
                          └── /ooo/        static files + /ooo/api/ ──► elsewhere (Python, SQLite)
```

- **One origin, shared browser storage.** Every app uses the `ooo.` localStorage keys, so the name/email you enter once, your theme and the team you picked apply everywhere. Each app's switcher (`toolset/switcher.js`) links back to Hangar and to the other apps.
- **One identity.** With SSO, nginx passes the signed-in user (and their groups) to every app and always overwrites those headers, so they can't be forged. Without SSO, people type their name and email once (honour system: never admin, never restricted content).
- **One team/program directory.** People belong to a functional team *and* to programs. Contrail keeps that directory (`/contrail/api/v1/tenants`), synced from SSO groups or managed by hand:
  - Contrail uses it to decide who can see **restricted** cards.
  - Elsewhere's **Group** picker uses it to show the calendar for one team or program (the whole roster on the Team timeline, and who's in as well as who's out). Elsewhere can also list groups in its own `config.json` when it runs alone.
  - From *My stuff* in Contrail, "who's out" next to each of your teams opens Elsewhere filtered to that team.

![Elsewhere, Program Falcon](ooo-calendar/docs/team-program-view.jpg)

## Run it

```bash
cp .env.example .env        # GitLab, LLM (LiteLLM or Azure OpenAI), admins, email domain
docker compose up -d --build
```

Then open http://localhost:8080. Optional extras:

- `docker compose --profile litellm up -d`: a bundled LiteLLM gateway (`deploy/litellm.yaml`) if you don't already run one.
- Corporate CA: drop `.crt` files in `deploy/certs/` before building (they're git-ignored).
- Closed network: point `PYTHON_IMAGE`, `NGINX_IMAGE`, `POSTGRES_IMAGE` and `PIP_INDEX_URL` at internal mirrors.

## Turning on SSO

In `deploy/nginx.conf`, put your SSO in front (oauth2-proxy with `auth_request`, LDAP basic auth, or Kerberos) and set `X-Remote-User` to `$sso_user` and `X-Remote-Groups` to `$sso_groups` in the `/contrail/` block, and `X-Remote-User` in the `/ooo/api/` block. Then set `CONTRAIL_ALLOW_BROWSER_IDENTITY=false`, and map SSO groups onto Contrail's teams and programs (*My stuff → Manage teams & members*, or `POST /contrail/api/v1/tenants`).

## Admins, teams and program AIs (for DevOps)

- Put Contrail's admins in an AD group and set `CONTRAIL_ADMIN_GROUPS` (needs SSO). They get Contrail's **Admin** page.
- Teams and programs, the AD groups behind them and which AI may read each one's restricted cards can be kept in git: copy `contrail/config/directory.example.yaml` to `contrail/config/directory.yaml`, set `CONTRAIL_DIRECTORY_FILE=/app/config/directory.yaml`, and run `docker compose exec contrail contrail directory check /app/config/directory.yaml` in CI. Elsewhere picks up the same teams and programs.
- A program's own AI key goes in `.env` (or your secret store) as `AI_KEY_<NAME>`; the directory file names the variable, never the key.

## The Hangar launcher

`toolset/` is plain HTML, CSS and JS with no build step: `index.html`, `hangar.js`, `hangar.css`, the logo `hangar.svg` and `apps.json`.

- **Tiles** come from `apps.json` (name, url, description, icon, accent `color`). A tile can show one or two live lines: the bundled apps use built-in readers (`"status": "contrail"` / `"elsewhere"`); any other app can set `"status_url"` to an endpoint that returns `{"lines": [{"text": "3 builds failing", "tone": "warn"}]}` (`tone` is `warn`, `ok` or empty).
- **Out today** (from Elsewhere), **Waiting on you** (Contrail drafts and release notes to approve) and **New releases this week** only appear when those apps are installed. Hangar only ever shows what the signed-in person could already see in the app itself.
- **Team chips** list your teams and programs. Picking one filters Hangar and is remembered (`ooo.group`), so Elsewhere opens on that team and the Contrail tile opens filtered to it.
- Press `/` to jump to search.

## Adding another app

1. Add a service to `docker-compose.yml` on the `toolset` network and a `location` in `deploy/nginx.conf` (pass `X-Remote-User`, and strip or set `X-Remote-Groups`).
2. List it in `toolset/apps.json` (optionally with a `status_url` for a live line on its tile).
3. In its page, add `<script src="/toolset/switcher.js" defer data-app="your-id"></script>`, read `ooo.me` / `ooo.theme` from localStorage for shared identity and theme, and use `/contrail/api/v1/tenants?members=true` if it needs teams or programs.

## CI

`.gitlab-ci.yml` runs both apps' tests and builds the images. Contrail's `contrail/ci/contrail-release.gitlab-ci.yml` can be included by any project to send its release tags to Contrail.
