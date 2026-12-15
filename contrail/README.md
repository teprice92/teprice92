# Contrail

**See who's already flown it.** Contrail is a catalog of the tools, libraries, methods and datasets your engineers have built, so people find and reuse work instead of rebuilding it. AI fills in the cards and writes release notes from GitLab tags, and a person approves both. Everything is available through a REST API.

It is part of the team toolset alongside **Elsewhere** (the OOO calendar). Both are served from one address, share sign-in, theme and the team/program directory. See [`../TOOLSET.md`](../TOOLSET.md).

![Discover](docs/discover.jpg)

## What it does

| | |
|---|---|
| **Discover** | Search in plain words (keyword + semantic), filter by discipline, type, maturity, or by your team/program. **Ask** reads the closest cards and says which one fits. |
| **Cards with no typing** | Give it a GitLab project; the AI reads the README, manifests and recent history and drafts the card with tags from your controlled vocabulary. The owner fixes anything that's off and publishes. A `contrail.yaml` in the repo always wins over the AI. |
| **Straight to the tool** | Each card can carry a **Launch** link (the web app, notebook, dashboard or install page), repo and docs links, plus any other labelled links. Launch, repo and docs show as buttons on every tile in search results, so people can open the tool without opening the card. Links must be http(s). Owners can set them in the repo's `contrail.yaml` (`launch:`, `docs:`, `links:`), and those are copied exactly, never through the AI. |
| **A short form** | Three steps: *What is it?* (name, one line, type, how ready), *Where can people get it?* (pick Open or run it / Code in GitLab / Docs / Something else and only those link boxes appear; the type pre-picks the usual one), and *Who can see it?* (owner defaults to you). Search tags and extras are folded away, each with a note on what it's for. The GitLab project is worked out from the repo link. |
| **Duplicate check** | When you start a new card, it shows existing work that looks similar before you build. |
| **Release notes from tags** | Push `v1.4.0` and Contrail compares it with the previous release (commits, merge requests, diffs), drafts notes in plain language, rates the upgrade risk, and flags **units or coordinate-frame changes** in red. The owner approves; the notes go on the GitLab release (never over human-written notes) and to the people who depend on it. |
| **Who depends on what** | Daily scan of requirements.txt, pyproject, package.json, environment.yml, .gitmodules and vcpkg.json across GitLab. Breaking releases alert dependents directly, and can open issues in their repos. |
| **Teams and programs** | Each card is **common** (everyone) or **restricted** to chosen functional teams and/or programs. Restricted cards are invisible to everyone else everywhere: search, Ask, similar-work checks, stats, releases, digests, alerts, Teams posts and webhooks. |
| **Low noise** | One weekly digest per person for the tags they follow. Only breaking or units changes interrupt anyone. |

![Release approval](docs/release-approval.jpg)

## Run it

With the rest of the toolset (recommended), from the repo root:

```bash
cp .env.example .env          # fill in GitLab, LLM, admins
docker compose up -d --build
docker compose exec contrail contrail seed-demo      # optional: demo data
docker compose exec contrail contrail api-key create ci --scopes read,write
```

Open http://localhost:8080/contrail/. API docs: `/contrail/api/docs`.

On its own, for development:

```bash
cd contrail
pip install -e ".[dev]"
LLM_PROVIDER=fake contrail seed-demo
LLM_PROVIDER=fake contrail serve --reload      # http://localhost:8000
pytest
```

Behind a corporate TLS proxy: put your CA certificates (`.crt`) in `deploy/certs/` before building. Images can come from an internal mirror (`PYTHON_IMAGE`, `NGINX_IMAGE`, `POSTGRES_IMAGE`).

## Configuration

All settings are environment variables (see `.env.example` at the repo root).

| Area | Variables |
|---|---|
| App | `CONTRAIL_TITLE`, `CONTRAIL_ORG`, `CONTRAIL_PUBLIC_URL`, `DATABASE_URL` (SQLite or `postgresql+psycopg://`), `CONTRAIL_TAXONOMY` |
| Identity | `CONTRAIL_TRUSTED_PROXIES`, `CONTRAIL_TRUSTED_USER_HEADER` (X-Remote-User), `CONTRAIL_TRUSTED_GROUPS_HEADER` (X-Remote-Groups), `CONTRAIL_EMAIL_DOMAIN`, `CONTRAIL_ADMINS`, `CONTRAIL_ALLOW_BROWSER_IDENTITY`, `CONTRAIL_RESTRICTED_REQUIRES_SSO`, `CONTRAIL_BOOTSTRAP_API_KEY`, `CONTRAIL_CORS_ORIGINS` |
| AI | `LLM_PROVIDER` (`litellm`, `azure`, `fake`, `off`), `LITELLM_BASE_URL`, `LITELLM_API_KEY`, `LLM_MODEL`, `EMBEDDING_MODEL`, `AZURE_OPENAI_*` (empty key = Entra ID), `CONTRAIL_CA_BUNDLE` |
| GitLab | `GITLAB_URL`, `GITLAB_TOKEN`, `GITLAB_WEBHOOK_SECRET`, `RELEASE_TAG_PATTERN`, `RELEASE_NOTES_MODE` (`draft`/`publish`), `TRACK_UNTRACKED_PROJECTS`, `OPEN_DEPENDENT_ISSUES` |
| Notifications | `TEAMS_WEBHOOK_URL`, `CONTRAIL_NOTIFY_HOOK` (same mailer hook as Elsewhere), `DIGEST_WEEKDAY`, `DIGEST_HOUR`, `STALE_AFTER_DAYS` |

The tag vocabulary lives in `config/taxonomy.yaml` (disciplines, types, maturity, topics, with synonyms). The AI must choose from it; anything else is kept as a *suggested tag* for an admin to review.

## Identity

In order of precedence:

1. **API key** (`Authorization: Bearer ct_...`), with scopes `read`, `write`, `ai`, `admin`, `impersonate`. Keys can carry tenants, so a team's bot sees that team's restricted cards. An `impersonate` key may act for a person with `X-Contrail-User` and then sees only what both that person and the key may see.
2. **SSO via the reverse proxy**: `X-Remote-User` and `X-Remote-Groups`, accepted only from `CONTRAIL_TRUSTED_PROXIES`. nginx always overwrites both, so a browser can't forge them.
3. **Typed-in identity** (the name/email people enter once, shared with Elsewhere). It is honour-system, so it never grants admin and, by default, never sees restricted cards.

Browser writes need an `X-Requested-With` header (CSRF guard); API-key calls don't.

## Teams and programs (tenants)

People belong to a **functional team** (their org chart home) and to one or more **programs**. Both are *tenants* in Contrail (`kind` = `functional`, `program` or `group`).

- **Membership** comes from SSO groups (map them on the tenant with `sso_groups`; synced at each sign-in and stored, so digests and alerts respect it offline) or is added by hand by an admin or a tenant admin.
- **Visibility**: a card is `common` or `restricted` to a list of tenants. You can only restrict to tenants you belong to. A restricted card with no tenants is visible to its owner and admins only. Private GitLab projects start as restricted drafts.
- **Private member lists**: set `private_members` on sensitive programs to hide who is on them from non-members (Elsewhere then doesn't offer them either).
- **Channels**: restricted releases post to the tenant's own `teams_webhook_url`, never the org-wide channel. Webhook subscriptions get restricted events only if they are registered for one of the card's tenants.

![Who can see this](docs/who-can-see-this.jpg)

![Restricted card](docs/restricted-entry.jpg)

## REST API

Interactive docs at `/api/docs`, OpenAPI at `/api/openapi.json`. The main routes, under `/api/v1`:

| | |
|---|---|
| `GET /entries?q=&discipline=&type=&maturity=&tenant=&visibility=` | search and filter |
| `POST /entries`, `PATCH /entries/{id}`, `POST /entries/{id}/publish` | create, edit, publish (`visibility`, `tenants` included) |
| `GET /entries/{id}/dependents`, `/releases`, `/history` | who uses it, its releases, its audit trail |
| `POST /similar`, `POST /ai/draft`, `POST /ai/tags`, `POST /ai/ask` | duplicate check and AI helpers |
| `GET /releases`, `POST /releases` (trigger), `POST /releases/{id}/approve`, `/regenerate` | release notes |
| `GET /tenants?kind=&members=true&mine=`, `POST /tenants`, `PATCH /tenants/{id}` | the team/program directory |
| `PUT/DELETE /tenants/{id}/members/{user}` | membership (admins and tenant admins) |
| `GET /me`, `/me/inbox`, `/me/follows`, `/me/digest-preview` | personal views |
| `POST /webhooks/gitlab` | GitLab *Tag push* / *Release* events |
| `GET/POST /webhooks`, `POST /webhooks/{id}/test` | outbound webhooks |
| `/admin/api-keys`, `/admin/jobs`, `/admin/import-group`, `/admin/run/{task}` | administration |

Example: find a tool from a script.

```bash
curl -s -H "Authorization: Bearer $CONTRAIL_KEY" \
  "https://tools.example.com/contrail/api/v1/entries?q=convert+wind+tunnel+data&limit=3"
```

### Outbound webhooks

Subscribe with `POST /webhooks` (`events` empty = all). Events: `entry.drafted`, `entry.published`, `entry.updated`, `entry.archived`, `usage.added`, `release.drafted`, `release.published`. Each delivery is a JSON POST with `X-Contrail-Event`, `X-Contrail-Delivery` and `X-Contrail-Signature: sha256=<HMAC of the body with your secret>`; payloads include `visibility` and `tenants`. Failed deliveries retry with backoff; a subscription is switched off after 20 failures in a row.

## GitLab

Pick one or more:

- **Group webhook** (best): *Settings → Webhooks*, URL `https://<host>/contrail/api/v1/webhooks/gitlab`, secret token = `GITLAB_WEBHOOK_SECRET`, events *Tag push* and *Releases*.
- **CI job**: include `ci/contrail-release.gitlab-ci.yml`; it calls `POST /releases` on semver tags.
- **Polling**: with `GITLAB_TOKEN` set, the worker checks tracked projects daily.

Backfill a whole group: `contrail import-group my-group` queues AI drafts for every project; owners confirm them from their inbox. Owners can pin facts with a `contrail.yaml` in the repo (see `ci/contrail.yaml.example`).

## Background work

Jobs (release summaries, drafts, webhook deliveries, embeddings, the digest, dependency scans, tag polling, stale-card checks) run from a database queue. In Docker Compose they run in the `contrail-worker` container; standalone, `contrail serve` runs them in-process. `GET /admin/jobs` shows the queue and `POST /admin/jobs/{id}/retry` retries one.
