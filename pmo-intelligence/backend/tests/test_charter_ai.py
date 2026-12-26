"""New-project wizard: charter assessment, gap completion, and the activity-linked risk matrix."""
import json
from pathlib import Path

import httpx

from app.ai import llm

FX = Path(__file__).parent / "fixtures"


def _login(client, who="pm1"):
    r = client.post("/api/auth/login", json={"email": f"{who}@pmo.local", "password": "Pmo@2026!"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _start(client, h, name="charter_ar_prose.pdf"):
    with open(FX / name, "rb") as f:
        r = client.post("/api/initiation", headers=h, files={"file": (name, f, "application/pdf")})
    assert r.status_code == 200, r.text
    return r.json()


def test_incomplete_charter_is_assessed_element_by_element(client):
    h = _login(client)
    s = _start(client, h)
    a = s["draft"]["assessment"]
    st = {e["key"]: e["status"] for e in a["elements"]}
    assert len(a["elements"]) == 15 and 30 < a["completeness"] < 60 and a["by"] == "rules"
    assert st["scope"] == "complete" and st["stakeholders"] == "missing" and st["governance"] == "missing" and st["budget"] == "partial"
    assert st["risks"] == "unclear"                                     # risks are listed but carry no rating and no response
    assert a["recommendations"][0]["gain"] >= a["recommendations"][-1]["gain"]
    gaps = {g["id"]: g for g in s["draft"]["gap_items"]}
    g = gaps["governance"]
    assert all(g[k] for k in ("description", "reason", "importance", "impact", "recommendation", "reference")) and "scope" not in gaps
    # criteria follow the kind and size of project
    big = client.post(f"/api/initiation/{s['id']}/assess", headers=h, json={"project_type": "change", "size": "large"}).json()["draft"]["assessment"]
    w0, w1 = {e["key"]: e["weight"] for e in a["elements"]}, {e["key"]: e["weight"] for e in big["elements"]}
    assert w1["stakeholders"] > w0["stakeholders"] and big["completeness"] != a["completeness"]
    off = client.post(f"/api/initiation/{s['id']}/assess", headers=h, json={"weights": {"governance": 0}}).json()["draft"]
    assert "governance" not in {g["id"] for g in off["gap_items"]}       # an element weighted zero is not required


def test_gap_content_is_proposed_edited_accepted_and_undone(client):
    h = _login(client)
    s = _start(client, h)
    sid, before = s["id"], s["draft"]["assessment"]["completeness"]
    s = client.post(f"/api/initiation/{sid}/gaps/governance/generate", headers=h, json={}).json()
    g = next(x for x in s["draft"]["gap_items"] if x["id"] == "governance")
    p = g["proposal"]
    assert p["by"] == "rules" and p["version"] == 1 and p["needs"] and all(l["kind"] == "recommendation" for l in p["lines"])   # practice offered as advice, facts asked for
    assert "governance" not in s["draft"]["lists"]                       # nothing enters the data before acceptance
    s = client.post(f"/api/initiation/{sid}/gaps/governance/generate", headers=h, json={"instructions": "more detail"}).json()
    g = next(x for x in s["draft"]["gap_items"] if x["id"] == "governance")
    assert g["proposal"]["version"] == 2 and len(g["history"]) == 1 and g["proposal"]["instructions_ignored"]
    assert client.post(f"/api/initiation/{sid}/approve", headers=h, json={"section": "profile"}).status_code == 200
    s = client.post(f"/api/initiation/{sid}/gaps/governance/decide", headers=h, json={"action": "accept"}).json()
    d = s["draft"]
    assert d["assessment"]["completeness"] > before and "governance" not in {x["id"] for x in d["gap_items"]} and "profile" not in s["approvals"]
    assert d["lists"]["governance_notes"][0]["tag"] == "ai" and d["accepted_gaps"]["governance"]["source"] == "rules"
    # the user's own wording is stored as the user's, in the element's own list
    client.post(f"/api/initiation/{sid}/gaps/stakeholders/generate", headers=h, json={})
    s = client.post(f"/api/initiation/{sid}/gaps/stakeholders/decide", headers=h, json={"action": "accept", "text": "وكالة العمليات — المالك\nإدارة تقنية المعلومات — الدعم"}).json()
    sk = s["draft"]["lists"]["stakeholders"]
    assert [(x["name"], x["role"], x["tag"]) for x in sk] == [("وكالة العمليات", "المالك", "user"), ("إدارة تقنية المعلومات", "الدعم", "user")]
    s = client.post(f"/api/initiation/{sid}/gaps/stakeholders/decide", headers=h, json={"action": "reopen"}).json()
    assert "stakeholders" not in s["draft"]["lists"] and "stakeholders" in {x["id"] for x in s["draft"]["gap_items"]}
    s = client.post(f"/api/initiation/{sid}/gaps/success/decide", headers=h, json={"action": "reject"}).json()
    assert next(x for x in s["draft"]["gap_items"] if x["id"] == "success")["decision"] == "rejected"


def _to_risks(client, h, sid):
    for step in ("wbs", "schedule", "risks"):
        s = client.post(f"/api/initiation/{sid}/generate/{step}", headers=h)
        assert s.status_code == 200, s.text
    return s.json()


def test_risk_matrix_covers_every_activity_and_explains_its_numbers(client):
    h = _login(client)
    s = _to_risks(client, h, _start(client, h)["id"])
    d, sid = s["draft"], s["id"]
    risks, ra = d["risks"], d["risk_analysis"]
    leaf = {a["key"] for a in d["activities"] if not a.get("is_summary")}
    assert leaf == {k for r in risks for k in r["related_activities"]} and ra["coverage"]["uncovered"] == []
    for r in risks:
        assert r["score"] == r["probability"] * max(r["impacts"].values()) == r["probability"] * r["impact"]        # worst dimension, never the mean
        assert r["description"].startswith("بسبب") and "قد" in r["description"] and "مما قد يؤدي إلى" in r["description"]
        assert r["rationale"] and r["strategy"] in ("avoid", "mitigate", "transfer", "accept") and r["residual"]["score"] <= r["score"] and r["status"] == "open"
        f = r["financial"]
        if f["quantified"]:
            assert abs(f["emv"] - f["probability_pct"] / 100 * f["expected_loss"]) < 1 and f["loss_low"] < f["loss_likely"] < f["loss_high"] and f["basis"]
            assert abs(f["net_benefit"] - (f["emv"] - f["residual_emv"] - f["treatment_cost"])) < 1
    fin = ra["financial"]
    assert fin["quantified"] and fin["emv"] <= fin["emv_raw"] and fin["double_count_removed"] >= 0 and len(fin["assumptions"]) >= 6
    assert fin["scenarios"]["optimistic"] < fin["scenarios"]["expected"] < fin["scenarios"]["pessimistic"] and fin["reserve"] == fin["residual_emv"]
    assert sum(c["count"] for row in ra["grid"] for c in row) == len(risks) == sum(c["count"] for row in ra["grid_residual"] for c in row)
    assert {e["type"] for e in ra["links"]["edges"]} <= {"common_cause", "triggers", "concurrent"} and ra["links"]["counts"]["common_cause"] >= 1
    assert sum(r["tag"] == "extracted" for r in risks) == 2 and len(d["risk_snapshots"]) == 1 and ra["version"] == 1
    # an edit from the client cannot set a score: everything derived is recomputed, and an impact at the tolerance limit escalates
    r0 = dict(next(r for r in risks if r.get("driver")))
    r0.update(manual=True, probability=2, impacts={**r0["impacts"], "compliance": 5}, score=1, level="low")
    s = client.patch(f"/api/initiation/{sid}", headers=h, json={"risks": [r0 if r["code"] == r0["code"] else r for r in risks]}).json()
    got = next(r for r in s["draft"]["risks"] if r["code"] == r0["code"])
    assert got["score"] == 10 and got["level"] == "high" and got["escalate"] and got["code"] in s["draft"]["risk_analysis"]["escalations"]


def test_changing_the_plan_raises_proposals_that_wait_for_approval(client):
    h = _login(client)
    s = _to_risks(client, h, _start(client, h)["id"])
    sid, d = s["id"], s["draft"]
    acts = [dict(a) for a in d["activities"]]
    leaf = [a for a in acts if not a.get("is_summary")]
    target = next(a for a in leaf if a.get("is_critical"))
    target["duration_days"] *= 4
    new = {**leaf[-1], "key": "U1", "code": "ACT-900", "name": "توريد أجهزة للموقع الاحتياطي", "deliverable": None, "completion_criteria": "", "required_resources": "",
           "deps": [{"pred": leaf[-1]["key"], "type": "FS", "lag": 0}], "duration_days": 15, "parent": None, "tag": "user"}
    removed = leaf[1]["key"]
    after = [a for a in acts if a["key"] != removed]
    for a in after:
        a["deps"] = [x for x in a.get("deps", []) if x["pred"] != removed]
    s = client.patch(f"/api/initiation/{sid}", headers=h, json={"activities": after + [new]}).json()
    q, before = s["draft"]["risk_review"], {r["code"]: r for r in d["risks"]}
    kinds = {c["type"] for c in q}
    assert "reassess" in kinds and ("add" in kinds or "link" in kinds) and kinds & {"unlink", "orphan"}
    assert all(c["reason"] for c in q) and len(s["draft"]["risks"]) == len(d["risks"])                     # nothing applied yet
    re = next(c for c in q if c["type"] == "reassess" and c["activity"] == target["key"] and c.get("changed"))
    assert re["after"]["emv"] != re["before"]["emv"] and before[re["risk"]]["financial"]["emv"] == re["before"]["emv"]
    one = next(c for c in q if c["type"] in ("add", "link"))
    s = client.post(f"/api/initiation/{sid}/risk-review/{one['id']}", headers=h, json={"action": "apply"}).json()
    assert "U1" in {k for r in s["draft"]["risks"] for k in r["related_activities"]} and len(s["draft"]["risk_review"]) == len(q) - 1
    s = client.post(f"/api/initiation/{sid}/risk-review/{s['draft']['risk_review'][0]['id']}", headers=h, json={"action": "dismiss"}).json()
    s = client.post(f"/api/initiation/{sid}/risk-review/all", headers=h, json={"action": "apply"}).json()
    assert s["draft"]["risk_review"] == [] and len(s["draft"]["risk_snapshots"]) >= 2
    assert client.post(f"/api/initiation/{sid}/risk-review/nope", headers=h, json={"action": "apply"}).status_code == 400
    # the detailed register survives activation
    for step in ("documents",):
        client.post(f"/api/initiation/{sid}/generate/{step}", headers=h)
    for sec in s["sections"]:
        client.post(f"/api/initiation/{sid}/approve", headers=h, json={"section": sec})
    out = client.post(f"/api/initiation/{sid}/activate", headers=h, json={})
    assert out.status_code == 200, out.text
    pr = client.get(f"/api/r/risks?project_id={out.json()['project_id']}", headers=h)
    assert pr.status_code == 200 and len(pr.json()) == len(s["draft"]["risks"])
    kept = next(r for r in pr.json() if (r.get("details") or {}).get("root_cause"))
    assert set(kept["details"]["impacts"]) == {"financial", "schedule", "operational", "compliance"} and kept["details"]["residual"]


def test_model_review_and_drafting_are_checked(client):
    h, admin = _login(client), _login(client, "admin")

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        system = body["messages"][0]["content"]
        if "senior PMO reviewer" in system:
            out = {"elements": [{"key": "stakeholders", "status": "complete", "finding": "Stakeholders are listed.", "recommendation": "", "quote": "this text is not in the charter"},
                                {"key": "objectives", "status": "unclear", "finding": "الأهداف بلا خط أساس.", "recommendation": "أضف قيمة الأساس.", "quote": "يهدف المشروع إلى دمج ثلاثة مراكز اتصال"}],
                   "contradictions": [{"elements": ["schedule", "budget"], "message": "المدة لا تتناسب مع حجم التوريد.", "quote": ""}], "summary": "ميثاق مختصر يحتاج استكمالاً."}
        elif "senior PMO consultant" in system:
            out = {"lines": [{"kind": "confirmed", "text": "لجنة توجيهية برئاسة الأستاذ فهد بن محمد الدوسري."}, {"kind": "confirmed", "text": "ميزانية الحوكمة 750000 ريال."},
                             {"kind": "recommendation", "text": "تقرير حالة أسبوعي."}], "needs": ["أعضاء اللجنة"]}
        else:
            return httpx.Response(200, json={"choices": [{"message": {"content": "no"}}], "usage": {}})
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(out, ensure_ascii=False)}}], "usage": {"prompt_tokens": 9, "completion_tokens": 9}, "model": "m"})

    llm.TRANSPORT = httpx.MockTransport(handler)
    try:
        client.put("/api/admin/llm", json={"provider": "custom", "model": "m", "base_url": "http://model.test/v1", "api_key": "k"}, headers=admin)
        s = _start(client, h)
        a = s["draft"]["assessment"]
        st = {e["key"]: e for e in a["elements"]}
        assert a["by"] == "llm" and a["summary"] and st["stakeholders"]["status"] == "missing"      # "complete" with a quote that is not in the charter is refused
        assert st["objectives"]["status"] == "unclear" and st["objectives"]["finding"] and st["schedule"]["status"] == "conflict" and a["contradictions"]
        g = client.post(f"/api/initiation/{s['id']}/gaps/governance/generate", headers=h, json={"instructions": "formal"}).json()
        p = next(x for x in g["draft"]["gap_items"] if x["id"] == "governance")["proposal"]
        assert p["by"] == "llm" and p["model"] == "m" and p["needs"] == ["أعضاء اللجنة"]
        assert p["lines"][0]["kind"] == "confirmed" and p["lines"][1]["kind"] == "assumption" and p["lines"][1]["check"]   # a figure the charter does not contain is not "confirmed"
    finally:
        llm.TRANSPORT = None
        client.put("/api/admin/llm", json={"provider": "none"}, headers=admin)
