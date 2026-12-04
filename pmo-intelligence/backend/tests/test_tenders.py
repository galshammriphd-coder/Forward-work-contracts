"""Bid analysis: criteria from the booklet, scoring, ranking, permissions, model path with verification."""
import io
import json

import httpx
import pytest

from app.ai import llm
from app.seed_tenders import BIDS_1, RFP_1
from app.services import tenders as svc


def _login(client, who):
    r = client.post("/api/auth/login", json={"email": f"{who}@pmo.local", "password": "Pmo@2026!"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _file(text, name="f.txt"):
    return {"file": (name, io.BytesIO(text.encode("utf-8")), "text/plain")}


def _tender(client, h, bids=BIDS_1):
    t = client.post("/api/tenders", json={"title": "منافسة اختبار", "estimate": 8_500_000}, headers=h).json()
    r = client.post(f"/api/tenders/{t['id']}/rfp", files=_file(RFP_1, "rfp.txt"), headers=h).json()
    for name, price, text in bids:
        client.post(f"/api/tenders/{t['id']}/bids", files=_file(text, "bid.txt"), headers=h)
    return t["id"], r


def test_criteria_are_read_from_the_booklet(client):
    h = _login(client, "director")
    tid, r = _tender(client, h, [])
    assert r["read"]["by"] == "rules" and [c["name"] for c in r["criteria"]][0] == "المنهجية وخطة التنفيذ"
    assert [c["weight"] for c in r["criteria"]] == [25, 20, 15, 10, 30] and r["criteria"][-1]["kind"] == "financial"
    assert r["criteria"][0]["description"].startswith("وضوح المراحل") and r["status"] == "criteria"
    listed = svc.criteria_by_rules([{"page": 1, "section": "Evaluation criteria", "kind": "text", "text": "- Technical approach: 40%\n- Team (20 points)\n- Price - 40%\n- Total: 100%"}])
    assert [(c["name"], c["weight"], c["kind"]) for c in listed] == [("Technical approach", 40, "technical"), ("Team", 20, "technical"), ("Price", 40, "financial")]
    client.delete(f"/api/tenders/{tid}", headers=h)


def test_bids_are_scored_ranked_and_explained(client):
    h = _login(client, "director")
    tid, _ = _tender(client, h)
    d = client.get(f"/api/tenders/{tid}", headers=h).json()
    assert [b["bidder"] for b in d["bids"]][0] == "شركة آفاق الحلول الرقمية" and d["bids"][1]["price"] == 6_400_000 and d["bids"][1]["price_source"] == "document"
    d = client.post(f"/api/tenders/{tid}/analyse", headers=h).json()
    assert d["run"]["engine"] == "rules" and d["status"] == "analysed"
    by = {b["bidder"]: b for b in d["bids"]}
    fin = next(c["id"] for c in d["criteria"] if c["kind"] == "financial")
    price = lambda b: next(s for s in b["scores"] if s["criterion_id"] == fin)
    assert price(by["مؤسسة المدار التقنية"])["score"] == 100 and price(by["مؤسسة المدار التقنية"])["by"] == "engine"       # lowest price
    assert price(by["شركة نسيج لتقنية المعلومات"])["score"] == round(100 * 6_400_000 / 8_900_000, 1)
    for b in d["bids"]:
        assert abs(b["total"] - sum(s["weighted"] for s in b["scores"])) < 0.05 and 0 <= b["total"] <= 100
        assert all(s["rationale"] for s in b["scores"])
    assert [b["rank"] for b in d["bids"]] == [1, 2, 3, 4]
    assert by["مؤسسة المدار التقنية"]["qualified"] is False and by["مؤسسة المدار التقنية"]["rank"] > by["شركة آفاق الحلول الرقمية"]["rank"]   # cheapest but thin
    assert d["insights"]["leader"]["bidder"] == d["bids"][0]["bidder"] and d["insights"]["margin"] >= 0
    # an evaluator's change is kept, explained and re-ranked
    s = d["bids"][0]["scores"][0]
    assert client.patch(f"/api/tenders/scores/{s['id']}", json={"score": 10}, headers=h).status_code == 422       # a reason is required
    d2 = client.patch(f"/api/tenders/scores/{s['id']}", json={"score": 10, "note": "لم تُرفق خطة المخاطر"}, headers=h).json()
    s2 = next(x for b in d2["bids"] for x in b["scores"] if x["id"] == s["id"])
    assert s2["by"] == "user" and s2["model_score"] == s["score"] and s2["score"] == 10
    d3 = client.post(f"/api/tenders/{tid}/analyse", headers=h).json()
    assert next(x for b in d3["bids"] for x in b["scores"] if x["criterion_id"] == s["criterion_id"] and x["by"] == "user")["score"] == 10
    o = client.get("/api/tenders/overview", headers=h).json()
    assert o["totals"]["tenders"] >= 1 and any(t["id"] == tid for t in o["tenders"])
    client.delete(f"/api/tenders/{tid}", headers=h)


def test_executive_sees_indicators_only_and_others_nothing(client):
    h = _login(client, "director")
    tid, _ = _tender(client, h, BIDS_1[:2])
    client.post(f"/api/tenders/{tid}/analyse", headers=h)
    ex = _login(client, "executive")
    d = client.get(f"/api/tenders/{tid}", headers=ex).json()
    assert d["can_manage"] is False and d["bids"][0]["total"] is not None
    assert "rationale" not in d["bids"][0]["scores"][0] and "evidence" not in d["bids"][0]["scores"][0] and "filename" not in d["bids"][0]
    assert client.post("/api/tenders", json={"title": "x"}, headers=ex).status_code == 403
    assert client.post(f"/api/tenders/{tid}/analyse", headers=ex).status_code == 403
    assert client.get(f"/api/tenders/bids/{d['bids'][0]['id']}/file", headers=ex).status_code == 403
    assert client.get("/api/tenders/overview", headers=ex).status_code == 200
    for who in ("pm1", "member"):
        assert client.get("/api/tenders/overview", headers=_login(client, who)).status_code == 403
    client.delete(f"/api/tenders/{tid}", headers=h)


def test_model_scores_are_verified_against_the_bid(client):
    h, admin = _login(client, "director"), _login(client, "admin")
    tid, _ = _tender(client, h, BIDS_1[:2])
    crit = client.get(f"/api/tenders/{tid}", headers=h).json()["criteria"]
    tech = [c for c in crit if c["kind"] != "financial"]

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        user = body["messages"][-1]["content"]
        scores = [{"id": c["id"], "score": 88, "rationale": "خطة مفصلة بمراحل ومخرجات.", "strengths": ["مراحل محددة"], "gaps": [],
                   "quotes": ["نعتمد منهجية هجينة من خمس مراحل"] if i == 0 else ["نص غير موجود في العرض إطلاقاً"]} for i, c in enumerate(tech)]
        out = {"scores": scores, "summary": "عرض قوي.", "strengths": ["منهجية"], "weaknesses": ["السعر"]} if "آفاق" in user else {"scores": scores[:1]}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(out, ensure_ascii=False)}}], "usage": {"prompt_tokens": 50, "completion_tokens": 20}, "model": "m"})

    llm.TRANSPORT = httpx.MockTransport(handler)
    try:
        client.put("/api/admin/llm", json={"provider": "custom", "model": "m", "base_url": "http://model.test/v1", "api_key": "k"}, headers=admin)
        d = client.post(f"/api/tenders/{tid}/analyse", headers=h).json()
        a = next(b for b in d["bids"] if "آفاق" in b["bidder"])
        sc = {s["criterion_id"]: s for s in a["scores"]}
        assert sc[tech[0]["id"]]["by"] == "llm" and sc[tech[0]["id"]]["score"] == 88 and sc[tech[0]["id"]]["evidence"][0]["quote"].startswith("نعتمد منهجية")
        assert sc[tech[1]["id"]]["score"] == 35 and "capped" in sc[tech[1]["id"]]["note"] and sc[tech[1]["id"]]["evidence"] == []      # unsupported quote
        assert a["summary"] == "عرض قوي." and next(s for s in a["scores"] if s["by"] == "engine")["score"] <= 100                      # price stays arithmetic
        other = next(b for b in d["bids"] if "المدار" in b["bidder"])
        assert all(s["by"] in ("rules", "engine") for s in other["scores"]) and d["note"]                                                # incomplete model answer -> estimate
    finally:
        llm.TRANSPORT = None
        client.put("/api/admin/llm", json={"provider": "none"}, headers=admin)
        client.delete(f"/api/tenders/{tid}", headers=h)
