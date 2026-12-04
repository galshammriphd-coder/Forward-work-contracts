"""Bid-analysis endpoints. Reading needs `tender.read`; everything that changes a competition needs `tender.manage`.
A reader without `tender.manage` (the executive account type) receives indicators only: scores, ranks and prices -
not the bid files, the supporting passages or the written explanations."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m, security
from .ai import llm
from .db import get_db
from .services import tenders as svc

router = APIRouter(prefix="/api/tenders")
DB = Depends(get_db)
Reader = security.need("tender.read")
Manager = security.need("tender.manage")


def _get(db: Session, tid: int) -> m.Tender:
    t = db.get(m.Tender, tid)
    if not t:
        raise HTTPException(404, "Competition not found")
    return t


def _full(user) -> bool:
    return security.has(user, "tender.manage")


def _fields(t: m.Tender, data: dict):
    for k in ("reference", "title", "entity", "description", "status"):
        if k in data:
            setattr(t, k, (str(data[k]).strip() or None) if data[k] is not None else None)
    for k in ("estimate", "pass_mark"):
        if k in data:
            setattr(t, k, float(data[k]) if data[k] not in (None, "") else None)
    if "closing_date" in data:
        t.closing_date = date.fromisoformat(str(data["closing_date"])[:10]) if data["closing_date"] else None
    if not t.title:
        raise HTTPException(422, "A competition needs a title")
    if t.pass_mark is not None and not (0 <= t.pass_mark <= 100):
        raise HTTPException(422, "The technical pass mark is between 0 and 100")


@router.get("/overview")
def overview(db: Session = DB, user=Reader):
    return {**svc.overview(db), "can_manage": _full(user), "llm": llm.is_on(db)}


@router.post("")
def create(data: dict = Body(...), db: Session = DB, user=Manager):
    t = m.Tender(title=str(data.get("title") or "").strip(), created_by=user.id, status="draft", pass_mark=60)
    _fields(t, data)
    db.add(t)
    db.flush()
    security.audit(db, user, "tender.create", "tender", t.id, None, {"title": t.title})
    db.commit()
    return svc.tender_view(t, True)


@router.get("/{tid}")
def detail(tid: int, db: Session = DB, user=Reader):
    return {**svc.tender_view(_get(db, tid), _full(user)), "can_manage": _full(user), "llm": llm.is_on(db)}


@router.patch("/{tid}")
def update(tid: int, data: dict = Body(...), db: Session = DB, user=Manager):
    t = _get(db, tid)
    _fields(t, data)
    if "pass_mark" in data:
        svc.recompute(db, t)
    security.audit(db, user, "tender.update", "tender", t.id, None, {"fields": sorted(data)})
    db.commit()
    return svc.tender_view(t, True)


@router.delete("/{tid}")
def remove(tid: int, db: Session = DB, user=Manager):
    t = _get(db, tid)
    security.audit(db, user, "tender.delete", "tender", t.id, None, {"title": t.title})
    db.delete(t)
    db.commit()
    return {"ok": True}


@router.post("/{tid}/rfp")
async def upload_rfp(tid: int, file: UploadFile = File(...), db: Session = DB, user=Manager):
    t = _get(db, tid)
    try:
        res = svc.attach_rfp(db, user, t, file.filename, await file.read())
    except svc.TenderError as e:
        raise HTTPException(422, str(e))
    db.commit()
    return {**svc.tender_view(t, True), "read": res}


@router.put("/{tid}/criteria")
def save_criteria(tid: int, data: dict = Body(...), db: Session = DB, user=Manager):
    t = _get(db, tid)
    try:
        svc.set_criteria(db, t, data.get("criteria") or [], "user")
    except (svc.TenderError, ValueError) as e:
        raise HTTPException(422, str(e))
    security.audit(db, user, "tender.criteria", "tender", t.id, None, {"count": len(t.criteria)})
    db.commit()
    return svc.tender_view(t, True)


@router.post("/{tid}/bids")
async def upload_bid(tid: int, file: UploadFile = File(...), bidder: str = Form(""), price: str = Form(""), db: Session = DB, user=Manager):
    t = _get(db, tid)
    try:
        svc.add_bid(db, user, t, file.filename, await file.read(), bidder, float(price) if price.strip() else None)
    except svc.TenderError as e:
        raise HTTPException(422, str(e))
    except ValueError:
        raise HTTPException(422, "The price must be a number")
    db.commit()
    return svc.tender_view(t, True)


def _bid(db: Session, bid_id: int) -> m.TenderBid:
    b = db.get(m.TenderBid, bid_id)
    if not b:
        raise HTTPException(404, "Bid not found")
    return b


@router.patch("/bids/{bid_id}")
def update_bid(bid_id: int, data: dict = Body(...), db: Session = DB, user=Manager):
    b = _bid(db, bid_id)
    t = _get(db, b.tender_id)
    if "bidder" in data and str(data["bidder"]).strip():
        b.bidder = str(data["bidder"]).strip()[:300]
    if "price" in data:
        try:
            b.price = float(data["price"]) if data["price"] not in (None, "") else None
        except (TypeError, ValueError):
            raise HTTPException(422, "The price must be a number")
        b.price_source = "user" if b.price is not None else None
        if t.engine:                       # price scores are arithmetic: refresh them at once
            low = min([x.price for x in t.bids if x.price and x.price > 0], default=None)
            fin = {c.id for c in t.criteria if c.kind == "financial"}
            for x in t.bids:
                for s in x.scores:
                    if s.criterion_id in fin and s.by != "user":
                        s.score = round(100 * low / x.price, 1) if x.price and low else 0.0
            svc.recompute(db, t)
    security.audit(db, user, "tender.bid_update", "tender", t.id, None, {"bid": b.id, "fields": sorted(data)})
    db.commit()
    return svc.tender_view(t, True)


@router.delete("/bids/{bid_id}")
def delete_bid(bid_id: int, db: Session = DB, user=Manager):
    b = _bid(db, bid_id)
    t = _get(db, b.tender_id)
    t.bids.remove(b)
    db.flush()
    svc.recompute(db, t)
    if not t.bids:
        t.status, t.engine = ("criteria" if t.criteria else "draft"), None
    security.audit(db, user, "tender.bid_delete", "tender", t.id, None, {"bidder": b.bidder})
    db.commit()
    return svc.tender_view(t, True)


@router.get("/bids/{bid_id}/file")
def bid_file(bid_id: int, db: Session = DB, user=Manager):
    b = _bid(db, bid_id)
    return FileResponse(b.path, filename=b.filename)


@router.post("/{tid}/analyse")
def analyse(tid: int, db: Session = DB, user=Manager):
    t = _get(db, tid)
    try:
        res = svc.analyse(db, user, t)
    except svc.TenderError as e:
        raise HTTPException(422, str(e))
    db.commit()
    return {**svc.tender_view(t, True), "run": res}


@router.patch("/scores/{sid}")
def override(sid: int, data: dict = Body(...), db: Session = DB, user=Manager):
    s = db.get(m.TenderScore, sid)
    if not s:
        raise HTTPException(404, "Score not found")
    b = _bid(db, s.bid_id)
    t = _get(db, b.tender_id)
    try:
        svc.override(db, user, s, float(data.get("score")), str(data.get("note") or ""))
    except (svc.TenderError, TypeError, ValueError) as e:
        raise HTTPException(422, str(e) if isinstance(e, svc.TenderError) else "A score is a number between 0 and 100")
    svc.recompute(db, t)
    security.audit(db, user, "tender.score_override", "tender", t.id, None, {"bid": b.bidder, "score": s.score, "was": s.model_score})
    db.commit()
    return svc.tender_view(t, True)
