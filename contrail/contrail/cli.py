"""Command line: `contrail <command>`. Run `contrail -h` for the list."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _session():
    from .db import init_engine, session_scope
    init_engine()
    return session_scope()


def cmd_serve(a):
    import os
    import uvicorn
    # CONTRAIL_ROOT_PATH: the path prefix when served behind a proxy, e.g. /contrail
    uvicorn.run("contrail.main:app", host=a.host, port=a.port, proxy_headers=True, workers=a.workers,
                forwarded_allow_ips=os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1"),
                root_path=os.environ.get("CONTRAIL_ROOT_PATH", ""))


def cmd_worker(a):
    import logging
    import signal
    from .db import init_engine
    from .jobs import Worker
    logging.basicConfig(level="INFO")
    init_engine()
    w = Worker()
    signal.signal(signal.SIGTERM, lambda *_: w._stop.set())
    print("contrail worker running (Ctrl+C to stop)")
    try:
        w.run()
    except KeyboardInterrupt:
        pass


def cmd_api_key(a):
    from sqlalchemy import select
    from .db import ApiKey
    from .security import new_api_key
    with _session() as s:
        if a.action == "create":
            row, key = new_api_key(s, a.name, a.scopes.split(","), created_by="cli")
            print(f"Created API key '{row.name}' with scopes {row.scopes}.\nKey (shown once):\n\n  {key}\n")
        elif a.action == "list":
            for k in s.scalars(select(ApiKey)).all():
                print(f"{k.id:4} {k.name:30} {','.join(k.scopes):30} {'REVOKED' if k.revoked else ''}")
        elif a.action == "revoke":
            k = s.scalars(select(ApiKey).where(ApiKey.name == a.name)).first()
            if not k:
                sys.exit(f"no key named {a.name}")
            k.revoked = True
            print(f"revoked {a.name}")


def cmd_draft(a):
    from .services import create_draft_from_project
    with _session() as s:
        e = create_draft_from_project(s, a.project, actor="cli", owner=a.owner)
        print(json.dumps({"id": e.id, "name": e.name, "summary": e.summary, "tags": e.tags, "status": e.status}, indent=2))


def cmd_release(a):
    from .gitlab import GitLab
    from .llm import get_llm
    from .releases import handle_new_tag
    with _session() as s:
        rel = handle_new_tag(s, GitLab.from_settings(), get_llm(), a.project, a.tag, actor="cli")  # routed per project
        print(rel.notes_md)
        print(f"\nstatus={rel.status} risk={rel.risk} breaking={rel.breaking}")


def cmd_digest(a):
    from .digest import send_digests
    with _session() as s:
        for r in send_digests(s, days=a.days, only=a.user, dry_run=a.dry_run):
            print(f"--- {r['username']} <{r['email']}> {r['items']} items")
            if r.get("text"):
                print(r["text"])


def cmd_scan(a):
    from .deps import scan_all
    from .gitlab import GitLab
    with _session() as s:
        print(json.dumps(scan_all(s, GitLab.from_settings()), indent=2, default=list))


def cmd_import_group(a):
    from sqlalchemy import select
    from .db import Entry
    from .gitlab import GitLab
    from .jobs import enqueue
    with _session() as s:
        known = {e.gitlab_project for e in s.scalars(select(Entry)).all()}
        n = 0
        for p in GitLab.from_settings().group_projects(a.group):
            path = p["path_with_namespace"]
            if path not in known:
                enqueue(s, "draft_from_project", {"project": path, "actor": "cli"}, dedupe_key=f"draft:{path}")
                n += 1
        print(f"queued {n} projects; the worker drafts them and emails owners to confirm")


def cmd_export(a):
    from .catalog import all_entries
    with _session() as s:
        data = [{k: v for k, v in e.items() if k != "embedding"} for e in all_entries(s, ("published", "draft", "archived"))]
    out = json.dumps(data, indent=2)
    Path(a.file).write_text(out) if a.file else print(out)


def cmd_import(a):
    from .db import Entry
    from .services import create_entry, update_entry
    data = json.loads(Path(a.file).read_text())
    with _session() as s:
        for d in data:
            existing = s.get(Entry, d.get("id", ""))
            if existing:
                update_entry(s, existing, d, "import")
            else:
                create_entry(s, d, d.get("created_by") or "import", publish=d.get("status") == "published")
    print(f"imported {len(data)} entries")


def cmd_seed(a):
    from .demo import seed
    with _session() as s:
        print(seed(s))


def cmd_directory(a):
    """DevOps: check, apply or export the directory file (teams, AD groups, AI connections)."""
    from .directory import DirectoryError, export, parse, sync_from_file
    if a.action == "check":
        try:
            from .settings import get_settings
            data = parse(Path(a.file or get_settings().directory_file).read_text(encoding="utf-8"))
        except (OSError, DirectoryError) as exc:
            print(f"NOT OK: {exc}", file=sys.stderr)
            sys.exit(1)
        if data["problems"]:
            print("NOT OK:\n  " + "\n  ".join(data["problems"]), file=sys.stderr)
            sys.exit(1)
        print(f"OK: {len(data['tenants'])} teams/programs, {len(data['ai_connections'])} AI connections")
        return
    with _session() as s:
        if a.action == "export":
            text = export(s)
            Path(a.file).write_text(text, encoding="utf-8") if a.file else print(text)
            return
        report = sync_from_file(s, a.file or None, actor="cli")
        print(json.dumps(report, indent=2))
        if report.get("error"):
            sys.exit(1)
        from .jobs import enqueue
        enqueue(s, "reembed", {}, dedupe_key="reembed")


def main(argv=None):
    p = argparse.ArgumentParser(prog="contrail", description="Contrail: AI-assisted team catalog")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("serve", help="run the API + web UI")
    sp.add_argument("--host", default="0.0.0.0")
    sp.add_argument("--port", type=int, default=8000)
    sp.add_argument("--workers", type=int, default=1)
    sp.set_defaults(fn=cmd_serve)

    sub.add_parser("worker", help="run the background worker on its own").set_defaults(fn=cmd_worker)

    sp = sub.add_parser("api-key", help="create/list/revoke API keys")
    sp.add_argument("action", choices=["create", "list", "revoke"])
    sp.add_argument("name", nargs="?", default="")
    sp.add_argument("--scopes", default="read", help="comma list of read,write,ai,admin,impersonate")
    sp.set_defaults(fn=cmd_api_key)

    sp = sub.add_parser("draft", help="AI-draft a card for one GitLab project")
    sp.add_argument("project")
    sp.add_argument("--owner")
    sp.set_defaults(fn=cmd_draft)

    sp = sub.add_parser("release", help="summarise one tag now (prints the notes)")
    sp.add_argument("project")
    sp.add_argument("tag")
    sp.set_defaults(fn=cmd_release)

    sp = sub.add_parser("digest", help="send (or preview) the weekly digest")
    sp.add_argument("--days", type=int, default=7)
    sp.add_argument("--user")
    sp.add_argument("--dry-run", action="store_true")
    sp.set_defaults(fn=cmd_digest)

    sub.add_parser("scan-deps", help="rebuild who-depends-on-what from GitLab").set_defaults(fn=cmd_scan)

    sp = sub.add_parser("import-group", help="backfill: queue AI drafts for every project in a group")
    sp.add_argument("group")
    sp.set_defaults(fn=cmd_import_group)

    sp = sub.add_parser("export", help="dump all entries as JSON")
    sp.add_argument("file", nargs="?")
    sp.set_defaults(fn=cmd_export)

    sp = sub.add_parser("import", help="load entries from a JSON export")
    sp.add_argument("file")
    sp.set_defaults(fn=cmd_import)

    sp = sub.add_parser("directory", help="DevOps: check / sync / export the directory file (teams, AD groups, AIs)")
    sp.add_argument("action", choices=["check", "sync", "export"])
    sp.add_argument("file", nargs="?", help="defaults to CONTRAIL_DIRECTORY_FILE (required for check)")
    sp.set_defaults(fn=cmd_directory)

    sub.add_parser("seed-demo", help="load demo entries and releases").set_defaults(fn=cmd_seed)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
