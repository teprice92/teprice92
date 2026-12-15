"""Demo content so a fresh install isn't empty (`contrail seed-demo` or CONTRAIL_SEED_DEMO=1)."""

from __future__ import annotations

import datetime as dt

from sqlalchemy.orm import Session

from .catalog import refresh_embedding
from .db import Entry, Follow, Release, Tenant, TenantMember, Usage, utcnow
from .releases import render_notes

DEMO = [
    dict(id="wt-convert", name="Wind tunnel CSV converter", owner_username="jsmith", owner_name="Jordan Smith", owner_team="Aero Test",
         summary="Converts raw wind tunnel CSV exports into the standard HDF5 run layout with units and metadata.",
         description="Reads the balance and pressure CSVs from the tunnel DAQ, applies tare and unit conversions, and writes one HDF5 file per run in the team's standard layout. Includes a CLI and a Python API.",
         problem_solved="Turn tunnel DAQ exports into analysis-ready files without hand-editing spreadsheets",
         inputs=["DAQ balance CSV", "pressure tap CSV", "run log"], outputs=["HDF5 run file"],
         tags=dict(discipline=["wind-tunnel", "aerodynamics"], type="tool", maturity="multi-team", topics=["data-conversion", "file-formats", "python", "units"]),
         package_names=["wt-convert"], gitlab_project="aero/test/wt-convert", links={"launch": "https://tools.example.com/wt-convert", "repo": "https://gitlab.example.com/aero/test/wt-convert"}),
    dict(id="aero-loads-lib", name="Aero loads library", owner_username="apatel", owner_name="Avery Patel", owner_team="Loads",
         summary="Python library for integrating pressure data into section and component loads (forces, moments, hinge moments).",
         description="Integrates surface pressures over panel meshes to produce section loads, component loads and hinge moments in body or wind axes. Used by loads and structures for envelope runs.",
         problem_solved="Compute component loads from CFD or tunnel pressures consistently across teams",
         tags=dict(discipline=["loads", "structures", "aerodynamics"], type="library", maturity="supported", topics=["post-processing", "python", "coordinate-frames", "units"]),
         package_names=["aero-loads"], gitlab_project="loads/aero-loads-lib", links={"repo": "https://gitlab.example.com/loads/aero-loads-lib", "docs": "https://confluence.example.com/display/LOADS/aero-loads"}),
    dict(id="wing-sizing", name="Wing sizing trade tool", owner_username="mgarcia", owner_name="Morgan Garcia", owner_team="Configuration",
         summary="Runs wing area / aspect ratio trade studies with weight, loads and performance estimates.",
         problem_solved="Quick conceptual wing trades without setting up a full MDO run",
         tags=dict(discipline=["aerodynamics", "systems-engineering"], type="tool", maturity="team-use", topics=["trade-studies", "optimization", "python"]),
         depends_on=["aero-loads-lib"], gitlab_project="config/wing-sizing", links={"launch": "https://tools.example.com/wing-sizing"}),
    dict(id="cfd-mesh-qc", name="CFD mesh quality checker", owner_username="lchen", owner_name="Lee Chen", owner_team="CFD",
         summary="Flags skewed, high-aspect-ratio and negative-volume cells in CGNS meshes before you burn cluster hours.",
         problem_solved="Catch bad meshes before submitting expensive CFD jobs",
         tags=dict(discipline=["cfd"], type="script", maturity="team-use", topics=["meshing", "verification", "python"]), gitlab_project="cfd/mesh-qc", links={"launch": "https://jupyter.example.com/hub/user-redirect/lab/tree/shared/cfd-mesh-qc.ipynb"}),
    dict(id="fsw-ci-template", name="Flight software CI template", owner_username="rkim", owner_name="Riley Kim", owner_team="Flight Software",
         summary="GitLab CI template for C++ flight software: static analysis, unit tests, MISRA checks and coverage reports.",
         problem_solved="Stand up a compliant CI pipeline for a new FSW repo in an afternoon",
         tags=dict(discipline=["flight-software", "devops"], type="template", maturity="supported", topics=["ci-cd", "cpp", "verification", "test-automation"]),
         gitlab_project="fsw/ci-templates"),
    dict(id="sim-telemetry-plots", name="Sim telemetry quick-look plots", owner_username="tnguyen", owner_name="Taylor Nguyen", owner_team="GNC",
         summary="One command turns 6-DOF sim telemetry into a standard PDF of quick-look plots.",
         problem_solved="Standard quick-look plots after every sim run without writing plotting code",
         tags=dict(discipline=["gnc", "simulation"], type="script", maturity="experimental", topics=["visualization", "reporting", "matlab"])),
    dict(id="req-trace-checker", name="Requirements trace checker", owner_username="sbrown", owner_name="Sam Brown", owner_team="Systems",
         summary="Checks requirement-to-test traceability exports and lists orphans and untested requirements.",
         problem_solved="Find untested or orphaned requirements before a review",
         tags=dict(discipline=["systems-engineering"], type="tool", maturity="team-use", topics=["requirements", "verification", "reporting"]), links={"launch": "https://tools.example.com/trace-checker"}),
    dict(id="thermal-margin-method", name="Thermal margin method (avionics bay)", owner_username="dlee", owner_name="Dana Lee", owner_team="Thermal",
         summary="Documented method and spreadsheet for avionics bay thermal margins with worst-case stack-up.",
         problem_solved="Consistent thermal margin calculations for avionics bays across programs",
         tags=dict(discipline=["thermal", "avionics"], type="method", maturity="supported", topics=["verification", "reporting"]),
         access_note="Program data: method public, example inputs restricted"),
]


# Functional teams (your org chart) and programs (cross-cutting). Members are usernames before normalising.
DEMO_TENANTS = [
    ("aero-test", "Aero Test", "functional", ["jsmith"]),
    ("loads", "Loads", "functional", ["apatel"]),
    ("configuration", "Configuration", "functional", ["mgarcia"]),
    ("cfd", "CFD", "functional", ["lchen"]),
    ("flight-software", "Flight Software", "functional", ["rkim"]),
    ("gnc", "GNC", "functional", ["tnguyen"]),
    ("systems", "Systems", "functional", ["sbrown"]),
    ("thermal", "Thermal", "functional", ["dlee"]),
    ("program-falcon", "Program Falcon", "program", ["apatel", "dlee", "tnguyen", "rkim", "mgarcia"]),
    ("program-osprey", "Program Osprey", "program", ["jsmith", "lchen", "sbrown", "apatel"]),
]

RESTRICTED = {
    # Program-only work: visible to the Falcon team and Thermal, nobody else.
    "thermal-margin-method": ["thermal", "program-falcon"],
}


def seed(s: Session) -> str:
    if s.get(Entry, "wt-convert"):
        return "demo data already present"
    from .security import normalise_user
    now = utcnow()
    from .db import AIConnection
    if s.get(AIConnection, "falcon-enclave") is None:
        # A program AI: in real life an Azure OpenAI in the program's enclave. Offline here.
        s.add(AIConnection(id="falcon-enclave", name="Falcon enclave AI", provider="fake",
                           cleared_for=["program-falcon", "thermal"],
                           notes="Demo stand-in for an enclave model approved for Falcon program data"))
    for tid, name, kind, members in DEMO_TENANTS:
        if s.get(Tenant, tid) is None:
            s.add(Tenant(id=tid, name=name, kind=kind, sso_groups=[f"grp-{tid}"],
                         description=f"{name} {'program team' if kind == 'program' else 'functional team'}",
                         **({"ai_connection": "falcon-enclave", "gitlab_groups": ["programs/falcon"],
                             "admin_sso_groups": ["grp-program-falcon-leads"]} if tid == "program-falcon" else {})))
            s.flush()
            for m in members:
                s.merge(TenantMember(tenant_id=tid, username=normalise_user(m), role="member", source="manual"))
    for i, d in enumerate(DEMO):
        d = {**d, "owner_username": normalise_user(d["owner_username"])}
        if d["id"] in RESTRICTED:
            d.update(visibility="restricted", tenants=RESTRICTED[d["id"]])
        e = Entry(status="published", created_by=d["owner_username"], published_at=now - dt.timedelta(days=2 + i * 4),
                  last_activity_at=now - dt.timedelta(days=i * 3), **d)
        s.add(e)
        s.flush()
        refresh_embedding(e)
    for eid, users in {"wt-convert": [("apatel", "Loads"), ("lchen", "CFD"), ("mgarcia", "Configuration")],
                       "aero-loads-lib": [("mgarcia", "Configuration"), ("jsmith", "Aero Test")],
                       "fsw-ci-template": [("tnguyen", "GNC"), ("rkim", "Flight Software")]}.items():
        for u, team in users:
            s.add(Usage(entry_id=eid, username=normalise_user(u), team=team))
    summary = {
        "headline": "Moments now reported in N·m by default; new hinge moment output",
        "whats_new": ["Added hinge moment output for control surfaces.", "Section loads can be exported to CSV."],
        "breaking_changes": [{"change": "compute_moments() now returns N·m instead of in·lbf by default",
                              "who_is_affected": "Anyone calling compute_moments() without units=",
                              "action": "Pass units='in-lbf' to keep the old behaviour, or update downstream conversions"}],
        "fixes": ["Fixed sign of pitching moment for panels with flipped normals."],
        "upgrade_notes": ["Pin aero-loads<3 if you can't update before your next envelope run."],
        "units_or_frames_changed": True, "risk": "high",
        "risk_reason": "Default units changed for a widely used function.",
    }
    r = Release(entry_id="aero-loads-lib", gitlab_project="loads/aero-loads-lib", tag="v3.0.0", previous_tag="v2.4.1",
                web_url="https://gitlab.example.com/loads/aero-loads-lib/-/releases/v3.0.0",
                compare_url="https://gitlab.example.com/loads/aero-loads-lib/-/compare/v2.4.1...v3.0.0",
                summary=summary, risk="high", breaking=True, units_flag=True, status="draft",
                stats={"commits": 23, "files": 14, "merge_requests": 6, "bump": "major", "additions": 412, "deletions": 138})
    r.notes_md = render_notes(summary, project=r.gitlab_project, tag=r.tag, prev=r.previous_tag, compare_url=r.compare_url)
    s.add(r)
    s2 = {"headline": "Faster HDF5 writes and support for the new DAQ column names",
          "whats_new": ["Writes are ~3x faster on large runs.", "Recognises the 2026 DAQ column names automatically."],
          "breaking_changes": [], "fixes": ["Run log timestamps now keep their timezone."], "upgrade_notes": [],
          "units_or_frames_changed": False, "risk": "low", "risk_reason": "Additive changes only."}
    r2 = Release(entry_id="wt-convert", gitlab_project="aero/test/wt-convert", tag="v1.6.0", previous_tag="v1.5.2",
                 web_url="https://gitlab.example.com/aero/test/wt-convert/-/releases/v1.6.0",
                 compare_url="https://gitlab.example.com/aero/test/wt-convert/-/compare/v1.5.2...v1.6.0",
                 summary=s2, risk="low", status="published", approved_by="jsmith", published_at=now - dt.timedelta(days=1),
                 stats={"commits": 9, "files": 6, "merge_requests": 3, "bump": "minor"})
    r2.notes_md = render_notes(s2, project=r2.gitlab_project, tag=r2.tag, prev=r2.previous_tag, compare_url=r2.compare_url)
    s.add(r2)
    s.flush()
    s.get(Entry, "wt-convert").latest_release = {"tag": "v1.6.0", "date": (now - dt.timedelta(days=1)).date().isoformat(),
                                                 "headline": s2["headline"], "risk": "low", "breaking": False,
                                                 "url": r2.web_url, "release_id": r2.id}
    s.merge(Follow(username=normalise_user("mgarcia"), tags=["discipline:loads", "discipline:aerodynamics"], entries=["aero-loads-lib"]))
    return f"seeded {len(DEMO)} entries, 2 releases"
