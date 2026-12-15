"""Release tracking: a new GitLab tag -> compare with the previous release -> AI summary -> people told.

Big releases are summarised in layers so the model never has to read thousands of lines:
MR titles/descriptions first (the best source), then commit titles, then per-area file
stats, and only then a budgeted selection of diffs, prioritising public interfaces,
config, and anything that mentions units or coordinate frames.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import prompts
from .catalog import dependents_of
from .db import Entry, Release, audit, utcnow
from .gitlab import GitLab, GitLabError
from .llm import LLMClient
from .settings import get_settings

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- versions

_VER = re.compile(r"^v?(\d+)\.(\d+)(?:\.(\d+))?(?:-([0-9A-Za-z.\-]+))?")


def parse_version(tag: str) -> tuple | None:
    m = _VER.match(tag or "")
    if not m:
        return None
    major, minor, patch, pre = m.group(1), m.group(2), m.group(3) or "0", m.group(4)
    # A pre-release (1.2.0-rc1) sorts before its release (1.2.0).
    return (int(major), int(minor), int(patch), 0 if pre else 1, pre or "")


def is_release_tag(tag: str, pattern: str | None = None) -> bool:
    return bool(re.match(pattern or get_settings().release_tag_pattern, tag or ""))


def previous_release_tag(tag_names: list[str], new_tag: str, pattern: str | None = None) -> str | None:
    """Highest release tag strictly lower than new_tag. Pre-releases are skipped unless new_tag is one."""
    new_v = parse_version(new_tag)
    if new_v is None:
        return None
    new_is_pre = new_v[3] == 0
    best: tuple | None = None
    best_name = None
    for name in tag_names:
        if name == new_tag or not is_release_tag(name, pattern):
            continue
        v = parse_version(name)
        if v is None or v >= new_v:
            continue
        if v[3] == 0 and not new_is_pre:
            continue
        if best is None or v > best:
            best, best_name = v, name
    return best_name


def bump_kind(prev: str | None, new: str) -> str:
    a, b = parse_version(prev or ""), parse_version(new)
    if not a or not b:
        return "first release" if not prev else "unknown"
    if b[0] > a[0]:
        return "major"
    if b[1] > a[1]:
        return "minor"
    if b[2] > a[2]:
        return "patch"
    return "pre-release"


# ---------------------------------------------------------------- heuristics

UNIT_RE = re.compile(
    r"\b(deg(rees?)?|rad(ians?)?|units?|unit_|feet|ft|inch(es)?|in2|meters?|mm|lbf|lbs?|newtons?|psi|psf|pascals?|kpa|mpa|"
    r"knots?|kts|ktas|keas|m/s|ft/s|mach|slugs?|kg|n\*m|n-m|in-lb|ft-lb|"
    r"body[_ ]?(axis|frame)|wind[_ ]?(axis|frame)|stability[_ ]?(axis|frame)|ned|ecef|eci|enu|frame|axes|"
    r"sign convention|reference (area|length|chord)|s_ref|c_ref|b_ref|mac)\b",
    re.I,
)
INTERFACE_RE = re.compile(
    r"(^|/)(__init__\.py|api/|include/|public/|interfaces?/|cli\.py|main\.py|setup\.py|pyproject\.toml|package\.json|"
    r".*\.(h|hpp|proto|idl|yaml|yml|json|toml|ini|cfg|xml|m|slx|mdl))$",
    re.I,
)
NOISE_RE = re.compile(r"(^|/)(tests?/|\.gitlab-ci\.yml$|\.github/|docs?/.*\.(png|jpg|svg)$|.*\.lock$|.*-lock\.json$)", re.I)


_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_EXTRA_UNIT = re.compile(r"\b(deg2rad|rad2deg|d2r|r2d|in_?lbf?|ft_?lbf?|n_?m|lbf_?in|to_si|to_imperial|si_units|imperial)\b", re.I)


def mentions_units(line: str) -> bool:
    """Match unit/frame words inside identifiers too: to_body_frame, alphaDeg, IN_LB, deg2rad."""
    if _EXTRA_UNIT.search(line):
        return True
    words = _CAMEL.sub(" ", line).replace("_", " ")
    return bool(UNIT_RE.search(words))


def _diff_lines(diff: str) -> list[str]:
    return [l for l in (diff or "").splitlines() if l.startswith(("+", "-")) and not l.startswith(("+++", "---"))]


def analyse_diffs(diffs: list[dict]) -> dict[str, Any]:
    unit_hits: list[str] = []
    interface_files: list[str] = []
    for d in diffs:
        path = d.get("new_path") or d.get("old_path") or ""
        if INTERFACE_RE.search(path) and not NOISE_RE.search(path):
            interface_files.append(path)
        for line in _diff_lines(d.get("diff", "")):
            if mentions_units(line):
                unit_hits.append(f"{path}: {line[:160]}")
                if len(unit_hits) >= 30:
                    break
    return {"unit_lines": unit_hits, "interface_files": interface_files[:50],
            "renamed": [d.get("new_path") for d in diffs if d.get("renamed_file")][:20],
            "deleted": [d.get("old_path") for d in diffs if d.get("deleted_file")][:20]}


def _area(path: str) -> str:
    parts = path.split("/")
    return "/".join(parts[:2]) if len(parts) > 2 else (parts[0] if len(parts) > 1 else "(root)")


def build_release_prompt(project: str, tag: str, prev: str | None, compare: dict, mrs: list[dict],
                         budget: int = 60000) -> tuple[str, dict[str, Any]]:
    commits = compare.get("commits") or []
    diffs = compare.get("diffs") or []
    info = analyse_diffs(diffs)
    bump = bump_kind(prev, tag)

    mr_text = "\n".join(
        f"- !{m.get('iid')} {m.get('title')} (by {(m.get('author') or {}).get('name', '?')}; labels: {', '.join(m.get('labels') or []) or '-'})\n"
        f"  {(m.get('description') or '').strip()[:600].replace(chr(10), ' ')}"
        for m in mrs[:40]
    ) or "(no merge requests matched; rely on commits)"
    commit_text = "\n".join(f"- {c.get('title', '')}" for c in commits[:120]) or "(none)"

    areas: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for d in diffs:
        a = _area(d.get("new_path") or d.get("old_path") or "")
        lines = _diff_lines(d.get("diff", ""))
        areas[a][0] += 1
        areas[a][1] += sum(1 for l in lines if l.startswith("+"))
        areas[a][2] += sum(1 for l in lines if l.startswith("-"))
    stats_text = "\n".join(f"- {a}: {n} files, +{p} -{m}" for a, (n, p, m) in sorted(areas.items(), key=lambda x: -(x[1][1] + x[1][2])))

    def priority(d: dict) -> tuple:
        path = d.get("new_path") or d.get("old_path") or ""
        body = d.get("diff", "")
        return (
            0 if any(mentions_units(l) for l in _diff_lines(body)[:400]) else 1,
            0 if INTERFACE_RE.search(path) else 1,
            1 if NOISE_RE.search(path) else 0,
            -len(body),
        )

    remaining = budget - len(mr_text) - len(commit_text) - len(stats_text) - 2000
    chunks = []
    for d in sorted(diffs, key=priority):
        if remaining <= 500:
            break
        path = d.get("new_path") or d.get("old_path")
        body = d.get("diff", "")
        if not body.strip():
            continue
        piece = f"### {path}{' (renamed from ' + d['old_path'] + ')' if d.get('renamed_file') else ''}\n{body[:min(4000, remaining)]}"
        chunks.append(piece)
        remaining -= len(piece)
    omitted = len(diffs) - len(chunks)

    heur = [f"semver bump is {bump}"]
    if bump == "major":
        heur.append("major bump: expect breaking changes, check carefully")
    if info["unit_lines"]:
        heur.append(f"{len(info['unit_lines'])} changed lines mention units/frames, e.g. " + " | ".join(info["unit_lines"][:4]))
    if info["deleted"]:
        heur.append("deleted files: " + ", ".join(info["deleted"][:8]))
    if info["renamed"]:
        heur.append("renamed files: " + ", ".join(info["renamed"][:8]))

    user = prompts.RELEASE_NOTES_USER.format(
        project=project, tag=tag, previous_tag=prev or "none (first release)", bump=bump,
        heuristics="; ".join(heur), mrs=mr_text, n_commits=len(commits), commits=commit_text,
        file_stats=stats_text or "(none)", diffs=("\n\n".join(chunks) or "(no diffs)") +
        (f"\n\n[{omitted} more changed files not shown]" if omitted > 0 else ""),
    )
    stats = {"commits": len(commits), "files": len(diffs), "merge_requests": len(mrs), "bump": bump,
             "additions": sum(v[1] for v in areas.values()), "deletions": sum(v[2] for v in areas.values()),
             "unit_lines": len(info["unit_lines"])}
    return user, {"stats": stats, "analysis": info}


def render_notes(summary: dict, *, project: str, tag: str, prev: str | None, compare_url: str, entry_url: str = "") -> str:
    lines = [f"**{summary.get('headline') or tag}**", ""]
    risk = (summary.get("risk") or "low").lower()
    badge = {"low": "🟢 Low", "medium": "🟡 Medium", "high": "🔴 High"}.get(risk, risk)
    lines.append(f"Upgrade risk: **{badge}**. {summary.get('risk_reason') or ''}".rstrip())
    lines.append("")
    if summary.get("units_or_frames_changed"):
        lines += ["> ⚠️ **Units or coordinate frames changed in this release.** Check the breaking changes before upgrading.", ""]
    if summary.get("breaking_changes"):
        lines.append("### ⚠️ Breaking or behaviour changes")
        for b in summary["breaking_changes"]:
            if isinstance(b, dict):
                lines.append(f"- **{b.get('change', '')}**: affects {b.get('who_is_affected') or 'users'}. Action: {b.get('action') or 'review'}")
            else:
                lines.append(f"- {b}")
        lines.append("")
    for key, title in (("whats_new", "What's new"), ("fixes", "Fixes"), ("upgrade_notes", "Upgrade notes")):
        items = summary.get(key) or []
        if items:
            lines.append(f"### {title}")
            lines += [f"- {i}" for i in items]
            lines.append("")
    lines.append(f"[Full comparison {prev or 'start'}...{tag}]({compare_url})" + (f" · [Catalog entry]({entry_url})" if entry_url else ""))
    lines.append("")
    lines.append("<!-- generated-by: contrail (AI-drafted; reviewed by a maintainer) -->")
    return "\n".join(lines)


# ---------------------------------------------------------------- pipeline

def find_entry_for_project(s: Session, project_path: str, project_id: int | None) -> Entry | None:
    q = select(Entry).where(Entry.status != "archived")
    if project_id:
        e = s.scalars(q.where(Entry.gitlab_project_id == project_id)).first()
        if e:
            return e
    return s.scalars(q.where(Entry.gitlab_project == project_path)).first()


def summary_without_ai(mrs: list[dict], compare: dict, extra: dict, reason: str) -> dict[str, Any]:
    """Notes from merge request titles when no AI may read this project. The owner reviews them as usual."""
    titles = [m.get("title", "").strip() for m in mrs if m.get("title")]
    if not titles:
        titles = [(c.get("title") or "").strip() for c in compare.get("commits") or [] if c.get("title")][:20]
    units = bool(extra["analysis"].get("unit_lines"))
    major = extra["stats"].get("bump") == "major"
    return {
        "headline": f"{len(mrs)} merge request{'s' if len(mrs) != 1 else ''}, {len(compare.get('commits') or [])} commits",
        "whats_new": titles[:25], "breaking_changes": [], "fixes": [],
        "upgrade_notes": ["Major version: check for breaking changes before upgrading."] if major else [],
        "units_or_frames_changed": units, "risk": "medium" if (major or units) else "low",
        "risk_reason": f"Written without AI. {reason}",
        "written_by": "no-ai",
    }


def summarise_release(s: Session, gl: GitLab, llm: LLMClient | None, project: str | int, tag: str) -> Release:
    """Create (or refresh) the Release row with an AI summary. Doesn't publish anything.
    The AI used is one cleared for the project's content (its card's teams, or its GitLab group's).
    `llm` is only used when that is the default AI (tests, CLI)."""
    from .airouting import DEFAULT_ID, audience_for_project, route
    settings = get_settings()
    p = gl.project(project)
    path, pid_ = p["path_with_namespace"], p["id"]
    rel = s.scalars(select(Release).where(Release.gitlab_project == path, Release.tag == tag)).first()
    if rel and rel.status == "published":
        return rel
    if rel is None:
        rel = Release(gitlab_project=path, gitlab_project_id=pid_, tag=tag, status="pending")
        s.add(rel)
    entry = find_entry_for_project(s, path, pid_)
    rel.entry_id = entry.id if entry else None
    visibility, tenants = audience_for_project(s, path, entry)
    r = route(s, visibility, tenants)
    client = llm if (llm is not None and r.conn_id == DEFAULT_ID) else r.client

    tag_names = [t["name"] for t in gl.tags(pid_)]
    prev = previous_release_tag(tag_names, tag, settings.release_tag_pattern)
    if prev:
        compare = gl.compare(pid_, prev, tag)
    else:  # first release: summarise recent history instead of the whole repo
        compare = {"commits": gl.commits(pid_, tag, limit=60), "diffs": []}
    commit_ids = {c.get("id") for c in compare.get("commits") or []}
    since = None
    if compare.get("commits"):
        oldest = min((c.get("created_at") or "") for c in compare["commits"])
        since = oldest or None
    mrs = [m for m in gl.merged_mrs_since(pid_, since)
           if m.get("merge_commit_sha") in commit_ids or m.get("squash_commit_sha") in commit_ids or m.get("sha") in commit_ids]

    user, extra = build_release_prompt(path, tag, prev, compare, mrs, budget=settings.llm_max_input_chars - 6000)
    if client is not None:
        summary = client.complete_json(prompts.RELEASE_NOTES_SYSTEM, user, task="release_notes")
        summary["written_by"] = r.conn_id
    else:  # nothing leaves Contrail: notes come from the merge request titles
        summary = summary_without_ai(mrs, compare, extra, r.reason)

    # Belt and braces: the model may miss what the regexes saw, and a major bump is never "low".
    risk = (summary.get("risk") or "low").lower()
    if extra["stats"]["bump"] == "major" and risk == "low":
        risk = "medium"
    if summary.get("units_or_frames_changed") or summary.get("breaking_changes"):
        risk = "high" if summary.get("units_or_frames_changed") else max(risk, "medium", key=["low", "medium", "high"].index)
    summary["risk"] = risk

    rel.previous_tag = prev
    rel.compare_url = gl.compare_url(path, prev, tag) if prev else f"{gl.web}/{path}/-/commits/{tag}"
    rel.web_url = gl.tag_url(path, tag)
    rel.summary = summary
    rel.stats = extra["stats"] | {"unit_lines_sample": extra["analysis"]["unit_lines"][:10]}
    rel.risk = risk
    rel.breaking = bool(summary.get("breaking_changes"))
    rel.units_flag = bool(summary.get("units_or_frames_changed"))
    entry_url = f"{settings.public_url}/#/entry/{entry.id}" if entry else ""
    rel.notes_md = render_notes(summary, project=path, tag=tag, prev=prev, compare_url=rel.compare_url, entry_url=entry_url)
    rel.status = "draft"
    rel.error = ""
    s.flush()
    audit(s, "contrail", "release.summarised", f"{path}@{tag}", risk=risk, breaking=rel.breaking)
    return rel


def publish_release(s: Session, gl: GitLab | None, rel: Release, actor: str, *, notes_md: str | None = None) -> dict[str, Any]:
    """Approve: push notes to GitLab, update the catalog card, alert dependents, emit events."""
    from .notify import emit_event, notify_release  # local import avoids a cycle

    settings = get_settings()
    if notes_md:
        rel.notes_md = notes_md
    gitlab_ok, gitlab_err = False, ""
    if gl is not None and settings.gitlab_token:
        try:
            gl.upsert_release_notes(rel.gitlab_project_id or rel.gitlab_project, rel.tag, rel.notes_md)
            gitlab_ok = True
        except GitLabError as exc:
            gitlab_err = str(exc)
            log.warning("could not write GitLab release notes: %s", exc)
    rel.status = "published"
    rel.approved_by = actor
    rel.published_at = utcnow()

    entry = s.get(Entry, rel.entry_id) if rel.entry_id else None
    deps: dict[str, list] = {"entries": [], "users": []}
    if entry:
        entry.latest_release = {
            "tag": rel.tag, "date": rel.published_at.date().isoformat(), "headline": (rel.summary or {}).get("headline", ""),
            "risk": rel.risk, "breaking": rel.breaking, "url": rel.web_url, "release_id": rel.id,
        }
        entry.last_activity_at = utcnow()
        deps = dependents_of(s, entry.id)

    issues = []
    if rel.breaking and settings.open_dependent_issues and gl is not None:
        for d in deps["entries"]:
            if not d.get("gitlab_project"):
                continue
            try:
                issue = gl.create_issue(
                    d.get("gitlab_project_id") or d["gitlab_project"],
                    f"{entry.name if entry else rel.gitlab_project} {rel.tag} has breaking changes",
                    f"Contrail found that this project depends on **{entry.name if entry else rel.gitlab_project}**, "
                    f"which just released {rel.tag} with breaking changes.\n\n{rel.notes_md}",
                    labels=["dependency-update", "contrail"],
                )
                issues.append(issue.get("web_url"))
            except GitLabError as exc:
                log.warning("issue for %s failed: %s", d["gitlab_project"], exc)

    notified = notify_release(s, rel, entry, deps)
    emit_event(s, "release.published", {"release": _event_release(rel), "dependents": deps})
    audit(s, actor, "release.published", f"{rel.gitlab_project}@{rel.tag}", gitlab=gitlab_ok, notified=notified)
    return {"gitlab_updated": gitlab_ok, "gitlab_error": gitlab_err, "notified": notified, "issues": issues,
            "dependents": deps}


def _event_release(rel: Release) -> dict[str, Any]:
    return {"id": rel.id, "entry_id": rel.entry_id, "project": rel.gitlab_project, "tag": rel.tag,
            "previous_tag": rel.previous_tag, "risk": rel.risk, "breaking": rel.breaking,
            "units_flag": rel.units_flag, "headline": (rel.summary or {}).get("headline", ""), "url": rel.web_url}


def handle_new_tag(s: Session, gl: GitLab, llm: LLMClient, project: str | int, tag: str, actor: str = "gitlab") -> Release:
    """Full flow for one tag: summarise, then publish now or wait for a maintainer."""
    from .notify import emit_event, notify_release_draft

    settings = get_settings()
    rel = summarise_release(s, gl, llm, project, tag)
    if rel.status == "published":
        return rel
    if not rel.entry_id and not settings.track_untracked_projects:
        rel.status = "ignored"
        return rel
    emit_event(s, "release.drafted", {"release": _event_release(rel)})
    if settings.release_notes_mode == "publish":
        publish_release(s, gl, rel, actor="contrail (auto)")
    else:
        notify_release_draft(s, rel)
    return rel


def poll_new_tags(s: Session, gl: GitLab, since_days: int = 2) -> list[tuple[str, str]]:
    """Fallback for when webhooks aren't allowed: look for recent release tags on tracked projects."""
    found = []
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=since_days)
    for e in s.scalars(select(Entry).where(Entry.gitlab_project.is_not(None), Entry.status == "published")).all():
        try:
            for t in gl.tags(e.gitlab_project_id or e.gitlab_project, limit_pages=1)[:10]:
                when = (t.get("commit") or {}).get("created_at") or ""
                try:
                    ts = dt.datetime.fromisoformat(when.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if ts < cutoff or not is_release_tag(t["name"]):
                    continue
                exists = s.scalars(select(Release).where(Release.gitlab_project == e.gitlab_project, Release.tag == t["name"])).first()
                if not exists:
                    found.append((e.gitlab_project, t["name"]))
        except GitLabError as exc:
            log.warning("poll %s: %s", e.gitlab_project, exc)
    return found
