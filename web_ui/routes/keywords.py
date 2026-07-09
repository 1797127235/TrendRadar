# coding=utf-8
"""关键词（frequency_words.txt）路由。"""

from __future__ import annotations

from fastapi import APIRouter

from ..schemas.feeds import KeywordsResponse, KeywordsUpdateRequest
from ..services.frequency_store import get_default_store

router = APIRouter(prefix="/api/keywords", tags=["keywords"])


@router.get("", response_model=KeywordsResponse)
def get_keywords():
    store = get_default_store()
    return store.read_dict()


@router.put("")
def update_keywords(req: KeywordsUpdateRequest):
    store = get_default_store()
    groups_data = [g.model_dump() for g in req.groups]
    result = store.write_groups(groups_data, global_filters=req.global_filters)
    return {"ok": True, "data": result}


@router.get("/raw")
def get_keywords_raw():
    store = get_default_store()
    if not store.path.exists():
        return {"content": ""}
    return {"content": store.path.read_text(encoding="utf-8")}


@router.put("/raw")
def update_keywords_raw(body: dict):
    store = get_default_store()
    store.write_raw(body.get("content", ""))
    return {"ok": True}
