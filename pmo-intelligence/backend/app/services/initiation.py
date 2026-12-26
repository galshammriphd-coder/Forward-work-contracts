"""AI-Powered Project Auto-Initiation: upload -> analyse -> generate -> review -> activate.
The session draft is a sandbox; live tables are written only by `activate`, after approval."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config, models as m, security
from ..ai import charter, charter_review, generators, llm, llm_tasks, risk_matrix
from ..engines.scheduling import ScheduleError
from ..rag import parsers
from . import core, knowledge

SECTIONS = ["profile", "wbs", "schedule", "risks", "budget", "documents"]


def start(db: Session, user: m.User, filename: str, data: bytes) -> m.InitiationSession:
    knowledge._check(filename, data)
    folder = config.STORAGE_DIR / "_initiation"
    folder.mkdir(parents=True, exist_ok=True)
    s = m.InitiationSession(user_id=user.id, filename=knowledge._safe_name(filename), draft={}, approvals={})
    db.add(s)
    db.flush()
    path = folder / f"{s.id}_{s.filename}"
    path.write_bytes(data)
    s.storage_path = str(path)
    segs = parsers.parse(path, filename)  # ParseError propagates with a clear message
    if not segs:
        raise parsers.ParseError("No readable text was found in this file.")
    draft = charter.analyze(segs, s.filename)      # rule engine: always runs, and is the check on the model
    draft["engine"] = {"mode": "rules"}
    if llm.is_on(db):
        try:
            draft = llm_tasks.charter_extract(db, segs, s.filename, draft, user.id)
        except llm.LLMError as e:
            draft["engine"] = {"mode": "rules", "llm_error": str(e)}
    charter_review.review(db, draft, segs, user_id=user.id)       # completeness of the 15 elements + gaps
    s.draft = draft
    s.language = s.draft["language"]
    security.audit(db, user, "initiation.upload", "initiation_session", s.id, None, {"file": s.filename})
    from . import automation
    automation.emit(db, "charter.uploaded", {"session_id": s.id, "filename": s.filename})
    db.flush()
    return s


def _risk_cfg(db: Session):
    st = core.get_settings(db)
    return st["risk_thresholds"], st.get("risk_tolerance")


def _segments(s: m.InitiationSession):
    return parsers.parse(Path(s.storage_path), s.filename)


def reassess(db: Session, s: m.InitiationSession, ptype=None, size=None, custom=None) -> m.InitiationSession:
    """Re-run the charter assessment (after edits, or with other evaluation criteria)."""
    d = dict(s.draft)
    a = d.get("assessment") or {}
    charter_review.review(db, d, _segments(s), ptype or a.get("project_type"), size or a.get("size"), custom if custom is not None else a.get("custom_weights"), s.user_id)
    _touch(s, d)
    db.flush()
    return s


def _gap(d: dict, gid: str) -> dict:
    g = next((x for x in d.get("gap_items") or [] if x["id"] == gid), None)
    if not g:
        raise ValueError("Unknown gap")
    return g


def gap_generate(db: Session, s: m.InitiationSession, gid: str, instructions: str = "") -> m.InitiationSession:
    """Draft (or redraft, with the user's instructions) the content that would close one gap. Nothing is applied."""
    d = dict(s.draft)
    d["gap_items"] = [dict(x) for x in d.get("gap_items") or []]
    g = _gap(d, gid)
    if g.get("proposal"):
        g["history"] = (g.get("history") or []) + [g["proposal"]]
        g["history"] = g["history"][-5:]
    g["proposal"] = charter_review.propose(db, d, g, (instructions or "").strip()[:1000], s.user_id)
    g["decision"] = "open"
    _touch(s, d)
    db.flush()
    return s


def gap_decide(db: Session, s: m.InitiationSession, user: m.User, gid: str, action: str, text: str = "") -> m.InitiationSession:
    """Accept (as proposed, or as edited by the user), reject, or reopen. Accepted content enters the draft tagged AI or user."""
    d = dict(s.draft)
    d["gap_items"] = [dict(x) for x in d.get("gap_items") or []]
    d["profile"], d["lists"] = {k: dict(v) for k, v in d["profile"].items()}, {k: list(v) for k, v in d["lists"].items()}
    accepted = dict(d.get("accepted_gaps") or {})
    a = d.get("assessment") or {}
    rerun = False
    if action == "reopen":                                   # also undoes an acceptance
        if gid in accepted:
            charter_review.undo(d, gid)
            accepted.pop(gid)
            rerun = True
        else:
            _gap(d, gid)["decision"] = "open"
    elif action == "reject":
        _gap(d, gid)["decision"] = "rejected"
    elif action == "accept":
        g = _gap(d, gid)
        lines = (g.get("proposal") or {}).get("lines", [])
        proposed = "\n".join(l["text"] for l in lines)
        text = (text or proposed).strip()
        if not text:
            raise ValueError("There is no content to accept. Generate or write it first.")
        edited = text != proposed
        use = [{"kind": "user", "text": x} for x in text.split("\n") if x.strip()] if edited else lines
        charter_review.apply(d, g, use, edited)
        accepted[gid] = {"text": text, "by": user.email, "at": datetime.utcnow().isoformat(timespec="seconds"), "edited": edited,
                         "source": "user" if edited else (g.get("proposal") or {}).get("by"), "model": None if edited else (g.get("proposal") or {}).get("model"),
                         "original": g.get("original") or "", "name": g["name"]}
        security.audit(db, user, "initiation.gap_accept", "initiation_session", s.id, None, {"element": g["element"], "edited": edited})
        rerun = True
    else:
        raise ValueError("Unknown action")
    d["accepted_gaps"] = accepted
    if rerun:
        keep = {x["id"]: x for x in d["gap_items"]}
        charter_review.review(db, d, _segments(s), a.get("project_type"), a.get("size"), a.get("custom_weights"), s.user_id)
        for x in d["gap_items"]:
            if x["id"] in keep:
                x["history"] = keep[x["id"]].get("history", [])
        s.approvals = {k: v for k, v in (s.approvals or {}).items() if k != "profile"}     # the data changed: it needs approving again
    _touch(s, d)
    db.flush()
    return s


def risk_change(db: Session, s: m.InitiationSession, user: m.User, cid: str, action: str) -> m.InitiationSession:
    """Apply or dismiss one proposed change to the register (raised when the plan was edited)."""
    d = dict(s.draft)
    queue = list(d.get("risk_review") or [])
    ids = [c["id"] for c in queue] if cid == "all" else [cid]
    th, tol = _risk_cfg(db)
    done = 0
    for c in [c for c in queue if c["id"] in ids]:
        if action == "apply":
            d["risks"] = [dict(r) for r in d.get("risks") or []]
            risk_matrix.apply_change(d, c, th, tol)
            done += 1
        queue.remove(c)
    if not ids or (cid != "all" and cid not in [c["id"] for c in (d.get("risk_review") or [])]):
        raise ValueError("Unknown change")
    d["risk_review"] = queue
    if done:
        risk_matrix.snapshot(d, datetime.utcnow().strftime("%H:%M"))
        s.approvals = {k: v for k, v in (s.approvals or {}).items() if k != "risks"}
        security.audit(db, user, "initiation.risk_change", "initiation_session", s.id, None, {"applied": done})
    _touch(s, d)
    db.flush()
    return s


def _touch(s: m.InitiationSession, draft: dict):
    s.draft = dict(draft)  # reassign so the JSON column is marked dirty


def _with_model(db, d, step, fn, fallback):
    """Run the model task; on any model or validation failure fall back to the rule engine and say so."""
    by = d.setdefault("generated_by", {})
    if llm.is_on(db):
        try:
            out = fn()
            by[step] = {"mode": "llm", "model": llm.public(db)["model"]}
            return out
        except (llm.LLMError, ScheduleError, KeyError, ValueError, TypeError) as e:
            by[step] = {"mode": "rules", "llm_error": str(e)[:300]}
            return fallback()
    by[step] = {"mode": "rules"}
    return fallback()


def generate(db: Session, s: m.InitiationSession, step: str) -> m.InitiationSession:
    d = dict(s.draft)
    cal = core.calendar(db)
    if step == "wbs":
        out = _with_model(db, d, "wbs", lambda: llm_tasks.wbs_generate(db, d, cal, s.user_id), lambda: generators.generate_wbs(d, cal))
        d.update(phases=out["phases"], wbs=out["wbs"], activities=out["activities"], wbs_assumptions=out["assumptions"])
        d.pop("schedule", None)
    elif step == "schedule":
        if not d.get("activities"):
            raise ValueError("Generate the WBS first")
        out = generators.generate_schedule(d, cal)
        d["activities"], d["milestones"] = out["activities"], out["milestones"]
        d["schedule"] = {k: out[k] for k in ("finish", "duration_days", "critical_path", "warnings", "start")}
    elif step == "risks":
        if not d.get("schedule"):
            raise ValueError("Generate the schedule first")
        th, tol = _risk_cfg(db)
        d["risks"] = _with_model(db, d, "risks", lambda: llm_tasks.risk_matrix_generate(db, d, cal, th, tol, s.user_id), lambda: risk_matrix.generate_by_rules(d, th, tol))
        g = d["generated_by"]["risks"]
        prev = d.get("risk_analysis") or {}
        d["risk_analysis"] = {"by": g["mode"], "model": g.get("model"), "llm_error": g.get("llm_error"), "generated_at": datetime.utcnow().isoformat(timespec="seconds"),
                              "version": int(prev.get("version") or 0) + 1}
        d["risk_review"] = []
        risk_matrix.recalc(d, th, tol)
        risk_matrix.snapshot(d, f"v{d['risk_analysis']['version']}")
    elif step == "documents":
        notes = _with_model(db, d, "documents", lambda: llm_tasks.document_narratives(db, d, cal, s.user_id), lambda: {})
        d["documents"] = generators.generate_documents(d, notes)
    else:
        raise ValueError(f"Unknown step {step}")
    s.status = "generated"
    # regenerating a section invalidates its approval
    s.approvals = {k: v for k, v in (s.approvals or {}).items() if k != step and not (step == "wbs" and k == "schedule")}
    _touch(s, d)
    db.flush()
    return s


def update_draft(db: Session, s: m.InitiationSession, patch: dict) -> m.InitiationSession:
    """User edits. Edited profile values are re-tagged 'user'; edited activities trigger a recalculation."""
    d = dict(s.draft)
    old_acts = [dict(a) for a in d.get("activities") or []]
    for f, v in (patch.get("profile") or {}).items():
        old = d["profile"].get(f) or {}
        if v in (None, ""):
            d["profile"].pop(f, None)
        elif old.get("value") != v:
            d["profile"][f] = {"value": v, "raw": v, "tag": "user", "source": None}
    d["missing"] = [x for x in d.get("missing", []) if x not in d["profile"]]
    for key in ("activities", "risks", "milestones", "documents", "phases", "wbs"):
        if key in patch:
            d[key] = patch[key]
    if "lists" in patch:
        d["lists"] = {**d.get("lists", {}), **patch["lists"]}
    th, tol = _risk_cfg(db)
    if "risks" in patch and d.get("risks") is not None:
        risk_matrix.recalc(d, th, tol)              # scores, levels, money and residual values are never taken from the client
    if "activities" in patch and d.get("schedule"):
        _touch(s, d)
        generate(db, s, "schedule")
        if s.draft.get("risks"):                    # the plan changed: say which risks that touches, and wait for the user
            d = dict(s.draft)
            fresh = risk_matrix.review_changes(d, old_acts, th, tol)
            seen = {(c["type"], c.get("risk"), c.get("activity")) for c in fresh}
            d["risk_review"] = [c for c in (d.get("risk_review") or []) if (c["type"], c.get("risk"), c.get("activity")) not in seen] + fresh
            _touch(s, d)
            db.flush()
        return s
    _touch(s, d)
    db.flush()
    return s


def approve(db: Session, s: m.InitiationSession, user: m.User, section: str, approved: bool = True) -> m.InitiationSession:
    if section not in SECTIONS:
        raise ValueError(f"Unknown section {section}")
    ap = dict(s.approvals or {})
    if approved:
        ap[section] = {"by": user.email, "at": datetime.utcnow().isoformat()}
    else:
        ap.pop(section, None)
    s.approvals = ap
    db.flush()
    if section == "profile" and approved:
        from . import automation
        automation.emit(db, "charter.approved", {"session_id": s.id})
    return s


def activate(db: Session, s: m.InitiationSession, user: m.User, portfolio_id=None, program_id=None, department_id=None) -> m.Project:
    if s.status == "activated":
        raise ValueError("This session has already created a project")
    d = s.draft
    need = [x for x in SECTIONS if x not in (s.approvals or {})]
    if need:
        raise ValueError("Approve these sections before activating: " + ", ".join(need))
    P = lambda f: (d["profile"].get(f) or {}).get("value")
    if not P("name"):
        raise ValueError("The project needs a name before it can be created")
    seq = (db.scalar(select(func.count()).select_from(m.Project)) or 0) + 1
    code = P("code") or f"PRJ-{date.today().year}-{seq:03d}"
    if db.scalar(select(m.Project).where(m.Project.code == code)):
        code = f"{code}-{s.id}"
    mgr = None
    if P("manager"):
        mgr = db.scalar(select(m.User).where((m.User.name_ar == P("manager")) | (m.User.name_en == P("manager"))))
    lst = lambda f: "\n".join(i["text"] for i in d["lists"].get(f, []))
    acts = d.get("activities", [])
    start = date.fromisoformat(P("start_date")) if P("start_date") else (date.fromisoformat(d["schedule"]["start"]) if d.get("schedule") else None)
    end = date.fromisoformat(P("end_date")) if P("end_date") else (date.fromisoformat(d["schedule"]["finish"]) if d.get("schedule", {}).get("finish") else None)
    name = P("name")
    p = m.Project(code=code, name_ar=name, name_en=name, description=P("description"), sponsor=P("sponsor"),
                  business_owner=P("business_owner"), manager_id=mgr.id if mgr else user.id, status="planned", stage="planning",
                  priority={"high": "high", "عالية": "high", "عاليه": "high", "low": "low", "منخفضة": "low"}.get(str(P("priority") or "").strip().lower(), "medium"),
                  start_date=start, end_date=end, budget=float(P("budget") or 0), business_case=P("business_case"),
                  scope=P("scope"), out_of_scope=P("out_of_scope"), success_criteria=lst("success_criteria"),
                  assumptions=lst("assumptions"), constraints=lst("constraints"), dependencies_text=lst("dependencies"),
                  portfolio_id=portfolio_id, program_id=program_id, department_id=department_id, created_from="charter")
    db.add(p)
    db.flush()
    db.add(m.ProjectMember(project_id=p.id, user_id=user.id, project_role="creator"))
    if mgr and mgr.id != user.id:
        db.add(m.ProjectMember(project_id=p.id, user_id=mgr.id, project_role="manager"))

    phase_id, deliv_id, wbs_id, act_id = {}, {}, {}, {}
    for ph in d.get("phases", []):
        row = m.ProjectPhase(project_id=p.id, name=ph["name"], order=ph["order"])
        db.add(row); db.flush()
        phase_id[ph["key"]] = row.id
    for it in d["lists"].get("deliverables", []):
        row = m.Deliverable(project_id=p.id, name=it["text"], phase_id=phase_id.get("exec"), source_tag=it.get("tag", "extracted"))
        db.add(row); db.flush()
        deliv_id[it["text"]] = row.id
    for w in d.get("wbs", []):
        row = m.WBSElement(project_id=p.id, parent_id=wbs_id.get(w["parent"]), code=w["code"], name=w["name"], kind=w["kind"],
                           phase_id=phase_id.get(w["phase"]), deliverable_id=deliv_id.get(w.get("deliverable")),
                           order=len(wbs_id), source_tag=w.get("tag", "ai"))
        db.add(row); db.flush()
        wbs_id[w["key"]] = row.id
    for i, a in enumerate(acts):
        row = m.Activity(project_id=p.id, wbs_id=wbs_id.get(a["wbs"]), phase_id=phase_id.get(a["phase"]),
                         deliverable_id=deliv_id.get(a.get("deliverable")), parent_id=act_id.get(a.get("parent")),
                         code=a["code"], wbs_code=a.get("wbs_code"), name=a["name"], description=a.get("description"),
                         responsible_name=a.get("responsible_name"), supporting_team=a.get("supporting_team"),
                         duration_days=int(a["duration_days"]), priority=a.get("priority", "medium"),
                         required_resources=a.get("required_resources"), estimated_cost=float(a.get("estimated_cost") or 0),
                         completion_criteria=a.get("completion_criteria"), weight=float(a.get("weight") or 0), order=i,
                         planned_start=date.fromisoformat(a["planned_start"]) if a.get("planned_start") else None,
                         planned_end=date.fromisoformat(a["planned_end"]) if a.get("planned_end") else None,
                         source_tag=a.get("tag", "ai"))
        db.add(row); db.flush()
        act_id[a["key"]] = row.id
    for a in acts:
        for dep in a.get("deps", []):
            if dep["pred"] in act_id:
                db.add(m.Dependency(project_id=p.id, predecessor_id=act_id[dep["pred"]], successor_id=act_id[a["key"]],
                                    type=dep.get("type", "FS"), lag_days=int(dep.get("lag", 0))))
    db.flush()
    core.recompute_schedule(db, p)  # authoritative dates come from the engine, not from the draft
    core.create_baseline(db, p, user, "Baseline 1 (initiation)")
    for x in d.get("milestones", []):
        if x.get("target_date"):
            db.add(m.Milestone(project_id=p.id, name=x["name"], target_date=date.fromisoformat(x["target_date"]),
                               acceptance_criteria=x.get("acceptance_criteria"), owner_name=P("manager"), source_tag=x.get("tag", "ai")))
    for r in d.get("risks", []):
        row = m.Risk(project_id=p.id, code=r["code"], scope_level=r["scope_level"], title=r["title"], description=r.get("description"),
                     category=(r.get("category_name") or r.get("category") or "")[:60], probability=r["probability"], impact=r["impact"], score=r["score"], level=r["level"],
                     owner_name=r.get("owner_name"), mitigation=r.get("mitigation"), contingency=r.get("contingency"), trigger=r.get("trigger"),
                     response_deadline=date.fromisoformat(r["response_deadline"]) if r.get("response_deadline") else None,
                     residual_probability=r.get("residual_probability"), residual_impact=r.get("residual_impact"),
                     residual_score=r.get("residual_score"), phase_id=phase_id.get(r.get("phase")), source_tag=r.get("tag", "ai"),
                     details={k: r.get(k) for k in ("root_cause", "event", "effect", "indicators", "impacts", "rationale", "strategy", "preventive", "corrective",
                                                    "resources", "success_metrics", "financial", "residual", "escalate", "category_name", "subcategory",
                                                    "treatment_start", "treatment_due", "by") if r.get(k) is not None} or None)
        row.activities = [db.get(m.Activity, act_id[k]) for k in r.get("related_activities", []) if k in act_id]
        if r.get("related_deliverable") in deliv_id:
            row.deliverables = [db.get(m.Deliverable, deliv_id[r["related_deliverable"]])]
        due = date.fromisoformat(r["treatment_due"]) if r.get("treatment_due") else None
        for kind, items in (("mitigation", (r.get("preventive") or []) + (r.get("corrective") or [])), ("contingency", [r["contingency"]] if r.get("contingency") and r.get("preventive") else [])):
            for text in items:
                row.responses.append(m.RiskResponse(type=kind, description=text, action_owner=r.get("action_owner") or r.get("owner_name"), target_date=due))
        db.add(row)
    for it in d["lists"].get("stakeholders", []):
        db.add(m.Stakeholder(project_id=p.id, name=it.get("name") or it["text"], role=it.get("role"), source_tag="extracted"))
    for it in d["lists"].get("kpis", []):
        db.add(m.KPI(project_id=p.id, name=it.get("name") or it["text"], target=it.get("target"), unit=it.get("unit"), source_tag="extracted"))
    if p.budget:
        for ph in d.get("phases", []):
            amt = sum(a.get("estimated_cost") or 0 for a in acts if a["phase"] == ph["key"] and not a.get("is_summary"))
            db.add(m.Budget(project_id=p.id, phase_id=phase_id[ph["key"]], category=ph["name"], planned_amount=amt,
                            approved_amount=amt, fiscal_year=(start or date.today()).year))
    db.flush()
    # the charter itself becomes the first document of the project's knowledge base
    ch = knowledge.save_upload(db, user, p, s.filename, Path(s.storage_path).read_bytes(), doc_type="charter",
                               approval_status="approved", doc_date=date.today(), tags=["charter"], fire_event=False)
    db.add(m.ProjectCharter(project_id=p.id, content=d["profile"], source_document_id=ch.id, status="approved",
                            approved_by=user.id, approved_at=datetime.utcnow()))
    for doc in d.get("documents", []):
        if doc["key"] == "charter":
            continue
        knowledge.save_upload(db, user, p, f"{doc['key']}.md", doc["content"].encode("utf-8"), name=doc["title"],
                              doc_type="management_plan", approval_status="draft", doc_date=date.today(),
                              folder="/management", tags=["generated"], source_tag="ai", fire_event=False)
    s.status, s.project_id = "activated", p.id
    security.audit(db, user, "project.create_from_charter", "project", p.id, p.id, {"session": s.id, "code": p.code})
    from . import automation
    automation.emit(db, "project.created", {"project_id": p.id, "created_from": "charter"})
    db.flush()
    return p
