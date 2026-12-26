"""Language-model connection and model-written content, exercised against stand-in providers
(an OpenAI-compatible HTTP mock and a fake Anthropic SDK client). No real provider is called."""
import json

import httpx
import pytest

from app.ai import llm
from app.seed import sample_charter_en

CALLS = []
MODE = {"answer": None}   # lets a test make the stand-in model misbehave


def reply_for(system: str, user: str) -> str:
    """What the stand-in model answers, by task."""
    if "connectivity check" in system:
        return "OK"
    if "analyse a project charter" in system:
        return json.dumps({"fields": {
            "name": {"value": "Warehouse Management System", "quote": "Project Name: Warehouse Management System"},
            "sponsor": {"value": "Khalid Al-Harbi", "quote": "Project Sponsor: Khalid Al-Harbi"},
            "budget": {"value": 2750000, "quote": "Approved Budget: SAR 2,750,000"},
            "department": {"value": "Logistics Directorate", "quote": "this sentence is not in the charter"},      # unverifiable
            "start_date": {"value": "2027-01-10", "quote": "Start Date: 2027-01-10"}},
            "lists": {"objectives": [{"text": "Give finance a daily view of stock value", "quote": "Give finance a daily view of stock value"},
                                     {"text": "Win an industry award", "quote": "not in the document"}]},
            "milestones": [], "risks": [{"title": "Warehouse Wi-Fi is not ready", "probability": 3, "impact": 4, "mitigation": "", "quote": "invented"}],
            "gaps": [{"item": "No change-control authority named", "why": "Scope changes will stall", "suggestion": "Name the steering committee as approver"}],
            "inconsistencies": []})
    if "senior project planner" in system:
        acts = lambda pre, n: [{"id": f"{pre}{i}", "name": f"{pre} activity {i}", "work_package": f"{pre} package", "deliverable": "Finance system integration" if pre == "B" and i == 1 else None,
                                "duration_days": 10, "depends_on": [f"{pre}{i - 1}"] if i > 1 else (["A2"] if pre == "B" else []), "priority": "high", "criteria": "signed off",
                                "subtasks": [{"name": "draft", "duration_days": 4}, {"name": "final", "duration_days": 6}] if i == 2 else []} for i in range(1, n + 1)]
        return "```json\n" + json.dumps({"phases": [{"name": "Vendor selection", "activities": acts("A", 2)}, {"name": "Build and integrate", "activities": acts("B", 3)}]}) + "\n```"
    if "enterprise risk manager" in system:
        ids = [a["id"] for a in json.loads(user)["activities"]]
        base = {"root_cause": "the vendor market is thin", "event": "no compliant bid arrives", "effect": "the award slips", "indicators": ["fewer than three bids"],
                "impact_financial": 2, "impact_schedule": 4, "impact_operational": 2, "impact_compliance": 1, "why": "single-source market", "strategy": "transfer",
                "preventive": ["pre-qualify vendors"], "corrective": ["re-issue"], "contingency": "direct award", "owner": "Procurement lead", "success_metrics": ["3+ bids"],
                "score": 99, "level": "low", "emv": 1}                                           # numbers a model must not supply: ignored
        return json.dumps({"risks": [
            {**base, "title": "Model risk A", "category": "procurement", "activity_ids": ids[:2], "probability": 9},
            {**base, "title": "Model risk B", "category": "nonsense", "activity_ids": [ids[2]], "probability": 2, "impact_compliance": 5},
            {**base, "title": "Model risk C", "category": "technical", "activity_ids": [ids[3]], "probability": 3},
            {**base, "title": "Linked to nothing real", "category": "technical", "activity_ids": ["ZZ9"], "probability": 3},
            {**base, "title": "No cause given", "category": "technical", "activity_ids": [ids[0]], "root_cause": ""}]})
    if "narrative section" in system:
        return json.dumps({"pmp": "The Warehouse Management System is delivered in phases agreed with the Supply Chain Department. " * 3,
                           "quality": "Quality rests on acceptance by warehouse supervisors. Budget is SAR 9,999,999. " * 2})     # invented figure -> must be dropped
    if "ONLY the numbered evidence" in system:
        if MODE["answer"] == "hallucinate":
            return "The budget is 7,777,777 riyals [1]."
        if MODE["answer"] == "uncited":
            return "The manager is someone important."
        first = user.split("\n")[1]
        return f"{first.split(') ', 1)[1]} [1]"
    if "busy executive" in system:
        return "The report covers progress and cost [1]."
    if "PMO analyst" in system:
        return "Focus recovery effort on the projects with the lowest indices and assign the PMO director as owner."
    return "OK"


def handler(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/models"):
        return httpx.Response(200, json={"data": [{"id": "model-b"}, {"id": "model-a"}]})
    body = json.loads(request.content)
    if request.headers.get("authorization") == "Bearer bad-key":
        return httpx.Response(401, json={"error": {"message": "Incorrect API key"}})
    CALLS.append(body)
    text = reply_for(body["messages"][0]["content"], body["messages"][1]["content"])
    return httpx.Response(200, json={"model": body["model"], "choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 120, "completion_tokens": 30}})


@pytest.fixture()
def model(client, auth):
    """Connect the stand-in OpenAI-compatible provider for one test, then disconnect."""
    llm.TRANSPORT = httpx.MockTransport(handler)
    CALLS.clear()
    h = auth("admin")
    r = client.put("/api/admin/llm", headers=h, json={"provider": "openrouter", "model": "test/model-1", "api_key": "sk-test-1234567890"})
    assert r.status_code == 200 and r.json()["on"]
    yield h
    client.put("/api/admin/llm", headers=h, json={"provider": "none", "clear_key": True})
    llm.TRANSPORT = None


def test_key_is_encrypted_and_never_returned(client, auth, model):
    from sqlalchemy import select
    from app import models as m
    from app.db import SessionLocal
    cfg = client.get("/api/admin/llm", headers=model).json()
    assert cfg["config"]["key_set"] and cfg["config"]["key_hint"] == "…7890" and "sk-test" not in json.dumps(cfg)
    assert set(cfg["providers"]) >= {"anthropic", "openai", "openrouter", "ollama", "custom"}
    with SessionLocal() as db:
        stored = db.get(m.Setting, llm.SECRET_KEY).value["v"]
        assert "sk-test" not in stored and llm.decrypt(stored) == "sk-test-1234567890"
    meta = client.get("/api/meta", headers=auth("member")).json()
    assert "sk-test" not in json.dumps(meta) and "_llm_secret" not in meta["settings"] and meta["llm"]["on"]
    assert client.get("/api/admin/llm", headers=auth("director")).status_code == 403          # system administrator only
    log = client.get("/api/audit?action=llm.configure", headers=auth("director")).json()
    assert log and "sk-test" not in json.dumps(log)


def test_connection_test_is_a_real_round_trip(client, model):
    ok = client.post("/api/admin/llm/test", headers=model).json()
    assert ok["ok"] and ok["reply"] == "OK" and ok["input_tokens"] == 120 and ok["model"] == "test/model-1"
    assert CALLS[-1]["model"] == "test/model-1" and "max_tokens" in CALLS[-1]
    assert client.get("/api/admin/llm/models", headers=model).json() == ["model-a", "model-b"]
    client.put("/api/admin/llm", headers=model, json={"provider": "openrouter", "model": "test/model-1", "api_key": "bad-key"})
    bad = client.post("/api/admin/llm/test", headers=model).json()
    assert not bad["ok"] and "rejected" in bad["error"] and "401" in bad["error"]
    client.put("/api/admin/llm", headers=model, json={"provider": "openai", "model": "", "api_key": "x" * 12})
    assert "model name" in client.post("/api/admin/llm/test", headers=model).json()["error"]


def test_claude_goes_through_the_anthropic_sdk(client, auth):
    seen = {}

    class Block:
        type = "text"; text = "OK"

    class Usage:
        input_tokens = 11; output_tokens = 2; cache_read_input_tokens = 0

    class Resp:
        content = [Block()]; usage = Usage(); model = "claude-opus-5-5"; stop_reason = "end_turn"

    class Messages:
        def create(self, **kw):
            seen.update(kw, path="beta" if "betas" in kw else "plain")
            return Resp()

    class Fake:
        messages = Messages()
        class beta:
            messages = Messages()

    llm.ANTHROPIC_FACTORY = lambda cfg: Fake()
    h = auth("admin")
    try:
        client.put("/api/admin/llm", headers=h, json={"provider": "anthropic", "model": "", "api_key": "sk-ant-test-0001"})
        res = client.post("/api/admin/llm/test", headers=h).json()
        assert res["ok"] and res["model"] == "claude-opus-5-5" and res["input_tokens"] == 11          # default model, usage read from the SDK object
        assert seen["path"] == "beta" and seen["fallbacks"] == "default" and seen["betas"] == ["server-side-fallback-2026-07-01"]
        assert "temperature" not in seen and "thinking" not in seen and seen["max_tokens"] >= 16000
        client.put("/api/admin/llm", headers=h, json={"provider": "anthropic", "model": "claude-haiku-5-5"})
        client.post("/api/admin/llm/test", headers=h)
        assert seen["path"] == "plain" and seen["model"] == "claude-haiku-5-5"
    finally:
        llm.ANTHROPIC_FACTORY = None
        client.put("/api/admin/llm", headers=h, json={"provider": "none", "clear_key": True})


def test_charter_analysis_model_reads_rules_verify(client, auth, model):
    d = client.post("/api/initiation", headers=auth("pm1"), files={"file": ("wms.txt", sample_charter_en().encode(), "text/plain")}).json()["draft"]
    assert d["engine"]["mode"] == "llm" and d["engine"]["verified"] == 4 and d["engine"]["unverified"] == 2
    p = d["profile"]
    assert p["sponsor"]["tag"] == "extracted" and p["sponsor"]["by"] == "llm" and p["sponsor"]["source"]["section"] == "Key data"
    assert p["budget"]["value"] == 2750000 and p["budget"]["tag"] == "extracted"
    assert p["department"]["tag"] == "ai" and p["department"]["unverified"]                    # quote not in the document -> suggestion, not fact
    assert p["manager"]["value"] == "Sara Al-Mutairi"                                          # the rule engine still supplies what the model omitted
    objs = {o["text"]: o["tag"] for o in d["lists"]["objectives"]}
    assert objs["Win an industry award"] == "ai" and objs["Give finance a daily view of stock value"] == "extracted"
    assert not any(r["title"] == "Warehouse Wi-Fi is not ready" for r in d["risks_extracted"])  # unquoted risk is not passed off as charter content
    assert d["gaps"][0]["item"] == "No change-control authority named" and d["gaps"][0]["tag"] == "ai"


def test_wbs_risks_and_documents_are_model_written_then_checked(client, auth, model):
    h = auth("pm1")
    s = client.post("/api/initiation", headers=h, files={"file": ("wms2.txt", sample_charter_en().encode(), "text/plain")}).json()
    sid = s["id"]
    s = client.post(f"/api/initiation/{sid}/generate/wbs", headers=h).json()
    d = s["draft"]
    assert d["generated_by"]["wbs"]["mode"] == "llm" and [p["name"] for p in d["phases"]] == ["Vendor selection", "Build and integrate"]
    names = [a["name"] for a in d["activities"]]
    assert "A activity 1" in names and any(a["parent"] for a in d["activities"])
    assert {w["kind"] for w in d["wbs"]} == {"phase", "deliverable", "work_package"}
    assert any("scaled" in n for n in d["wbs_assumptions"]) and any("no producing activity" in n for n in d["wbs_assumptions"])   # rule checks reported
    assert abs(sum(a["estimated_cost"] for a in d["activities"] if not any(x["parent"] == a["key"] for x in d["activities"])) - 2750000) < 5
    s = client.post(f"/api/initiation/{sid}/generate/schedule", headers=h).json()
    assert s["draft"]["schedule"]["finish"] <= "2027-10-15" and s["draft"]["schedule"]["critical_path"]      # dates from the engine, fitted to the charter
    s = client.post(f"/api/initiation/{sid}/generate/risks", headers=h).json()
    risks = s["draft"]["risks"]
    assert s["draft"]["generated_by"]["risks"]["mode"] == "llm" and sum(r["tag"] == "extracted" for r in risks) == 2
    model = {r["title"]: r for r in risks if r["by"] == "llm"}
    assert set(model) == {"Model risk A", "Model risk B", "Model risk C"}                                   # unlinked and cause-less risks were refused
    a, b_ = model["Model risk A"], model["Model risk B"]
    assert a["probability"] == 5 and a["impact"] == 4 and a["score"] == 20 and a["level"] == "critical" and len(a["related_activities"]) == 2   # clamped; score = P x worst impact
    assert b_["impacts"]["compliance"] == 5 and b_["score"] == 10 and b_["level"] == "high" and b_["escalate"]    # 2x5=10 would be "moderate": escalated, not averaged away
    assert a["description"] == "Because the vendor market is thin, no compliant bid arrives may happen, leading to the award slips."
    assert a["financial"]["emv"] > 1 and a["residual"]["score"] <= a["score"] and a["strategy"] == "transfer"
    leafs = {x["key"] for x in s["draft"]["activities"] if not x.get("is_summary")}
    assert leafs <= {k for r in risks for k in r["related_activities"]} and any(r["by"] == "rules" and r["tag"] == "ai" for r in risks)   # the rest covered by rules
    ra = s["draft"]["risk_analysis"]
    assert ra["by"] == "llm" and ra["model"] == "test/model-1" and ra["version"] == 1 and ra["financial"]["emv"] <= ra["financial"]["emv_raw"]
    s = client.post(f"/api/initiation/{sid}/generate/documents", headers=h).json()
    docs = {x["key"]: x for x in s["draft"]["documents"]}
    assert docs["pmp"]["by"] == "llm" and "Supply Chain Department" in docs["pmp"]["content"]
    assert docs["quality"]["by"] == "rules" and "9,999,999" not in docs["quality"]["content"]               # invented figure rejected
    for sec in s["sections"]:
        client.post(f"/api/initiation/{sid}/approve", headers=h, json={"section": sec})
    out = client.post(f"/api/initiation/{sid}/activate", headers=h, json={})
    assert out.status_code == 200, out.text
    p = client.get(f"/api/projects/{out.json()['project_id']}", headers=h).json()
    assert p["counts"]["risks"] == len(risks) and len(p["phases"]) == 2


def test_broken_model_output_falls_back_to_rules(client, auth, model):
    llm.TRANSPORT = httpx.MockTransport(lambda req: httpx.Response(200, json={"choices": [{"message": {"content": "sorry, here is some prose"}}], "usage": {}}))
    h = auth("pm1")
    s = client.post("/api/initiation", headers=h, files={"file": ("wms3.txt", (sample_charter_en() + "\nRevision: 3\n").encode(), "text/plain")}).json()
    assert s["draft"]["engine"]["mode"] == "rules" and "JSON" in s["draft"]["engine"]["llm_error"] and s["draft"]["profile"]["sponsor"]["value"] == "Khalid Al-Harbi"
    s = client.post(f"/api/initiation/{s['id']}/generate/wbs", headers=h).json()
    assert s["draft"]["generated_by"]["wbs"]["mode"] == "rules" and len(s["draft"]["activities"]) > 10


def _ask(client, auth, pid, q, who="pm1"):
    c = client.post(f"/api/projects/{pid('DX-02')}/conversations", headers=auth(who)).json()["id"]
    return client.post(f"/api/conversations/{c}/messages", headers=auth(who), json={"question": q}).json()


def test_chat_answer_is_model_written_from_selected_evidence_only(client, auth, pid, model):
    CALLS.clear()
    m1 = _ask(client, auth, pid, "من هو راعي المشروع؟", "member")
    blk = m1["blocks"][0]
    assert blk.get("by") == "llm" and "سلطان العتيبي" in blk["text"] and m1["citations"]
    sent = CALLS[-1]["messages"][1]["content"]
    assert len(sent) < 1500 and "3,150,000" not in sent          # only the few supporting lines go to the model - not whole documents, not restricted ones
    n = len(CALLS)
    m2 = _ask(client, auth, pid, "من هو راعي المشروع؟", "member")
    assert len(CALLS) == n and m2["blocks"][0]["text"] == blk["text"]   # identical question over identical evidence: served from the answer cache, zero tokens
    use = client.get("/api/admin/llm", headers=model).json()["usage"]
    row = next(x for x in use["by_purpose"] if x["purpose"] == "document_chat")
    assert row["cache_hits"] >= 1 and row["input_tokens"] >= 120


@pytest.mark.parametrize("mode,q", [("hallucinate", "ما الميزانية المعتمدة؟"), ("uncited", "من هو مدير المشروع؟")])
def test_unverifiable_model_answers_are_discarded(client, auth, pid, model, mode, q):
    MODE["answer"] = mode
    try:
        m = _ask(client, auth, pid, q)
    finally:
        MODE["answer"] = None
    assert CALLS and not any(b.get("by") == "llm" for b in m["blocks"]) and "7,777,777" not in m["content"]
    assert m["citations"] and ("5,000,000" in m["content"] or "ريم القحطاني" in m["content"])   # the locally extracted, cited answer is shown instead


def test_confidential_sources_are_not_sent_out(client, auth, pid, model):
    CALLS.clear()
    m = _ask(client, auth, pid, "ما قيمة العقد مع المورد؟")          # answered from the restricted contract
    assert "3,150,000" in m["content"] and any(b["kind"] == "security" for b in m["blocks"]) and not CALLS
    client.put("/api/admin/llm", headers=model, json={"provider": "openrouter", "model": "test/model-1", "allow_confidential": True})
    m = _ask(client, auth, pid, "ما قيمة العقد مع المورد؟")
    assert CALLS and m["blocks"][0].get("by") == "llm"


def test_copilot_note_and_no_model_means_rules(client, auth, model):
    r = client.post("/api/copilot/ask", headers=auth("director"), json={"question": "ما أولويات التدخل؟"}).json()
    note = [b for b in r["blocks"] if b["kind"] == "analysis"]
    assert len(note) == 1 and note[0]["by"] == "llm"
    client.put("/api/admin/llm", headers=model, json={"provider": "none"})
    r = client.post("/api/copilot/ask", headers=auth("director"), json={"question": "ما أولويات التدخل؟"}).json()
    assert all(b.get("by") != "llm" for b in r["blocks"]) and any(b["kind"] == "analysis" for b in r["blocks"])


def test_account_types_screens_and_limits(client, auth, pid):
    admin = auth("admin")
    data = client.get("/api/admin/roles", headers=admin).json()
    roles = {r["key"]: r for r in data["roles"]}
    assert list(roles) == ["super_admin", "pmo_director", "project_manager", "team_member", "executive"] and len(data["modules"]) == 20
    assert roles["executive"]["users"] == 1 and "copilot" in roles["executive"]["modules"] and "copilot" not in roles["team_member"]["modules"]
    ex = auth("executive")
    assert "copilot" in client.get("/api/auth/me", headers=ex).json()["modules"]
    assert client.post("/api/copilot/ask", headers=ex, json={"question": "لخص وضع المحفظة"}).status_code == 200
    # the administrator hides the Copilot and Reports screens from executives: closed in the menu and on the server
    mods = [x for x in roles["executive"]["modules"] if x not in ("copilot", "reports")]
    client.patch(f"/api/admin/roles/{roles['executive']['id']}", headers=admin, json={"modules": mods})
    assert "copilot" not in client.get("/api/auth/me", headers=ex).json()["modules"]
    assert client.post("/api/copilot/ask", headers=ex, json={"question": "x"}).status_code == 403
    assert client.post("/api/reports/export", headers=ex, json={"type": "risk", "format": "pdf"}).status_code == 403
    assert client.get("/api/dashboard", headers=ex).status_code == 200
    # restriction: executives limited to assigned projects, and a lower document clearance
    client.patch(f"/api/admin/roles/{roles['executive']['id']}", headers=admin, json={"all_projects": False, "clearance": 0})
    assert client.get("/api/projects", headers=ex).json() == []
    # one click restores the built-in profile; the system administrator's own type cannot be edited
    client.patch(f"/api/admin/roles/{roles['executive']['id']}", headers=admin, json={"reset": True})
    assert len(client.get("/api/projects", headers=ex).json()) >= 10 and client.post("/api/copilot/ask", headers=ex, json={"question": "x"}).status_code == 200
    assert client.patch(f"/api/admin/roles/{roles['super_admin']['id']}", headers=admin, json={"modules": []}).status_code == 400
    assert client.patch(f"/api/admin/roles/{roles['executive']['id']}", headers=auth("director"), json={"modules": []}).status_code == 403


def test_databases_of_earlier_versions_are_migrated():
    from sqlalchemy import select
    from app import models as m, security, seed
    from app.db import SessionLocal
    with SessionLocal() as db:
        old = m.Role(key="financial_controller", name_ar="المراقب المالي", name_en="Financial Controller", all_projects=True, clearance=2)
        db.add(old); db.flush()
        u = m.User(email="legacy@pmo.local", name_en="Legacy", password_hash=security.hash_password("Passw0rd!x"), role_id=old.id)
        rule = db.scalar(select(m.AlertRule))
        rule.recipient_roles = ["financial_controller", "pmo_director"]
        db.add(u); db.commit()
        seed.seed_reference(db); db.commit()
        db.refresh(u)
        assert u.role.key == "project_manager" and not db.scalar(select(m.Role).where(m.Role.key == "financial_controller"))
        assert db.scalar(select(m.AlertRule).where(m.AlertRule.id == rule.id)).recipient_roles == ["project_manager", "pmo_director"]
        db.delete(u); db.commit()
