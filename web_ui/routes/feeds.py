# coding=utf-8
"""RSS 订阅源 CRUD 路由。"""

from __future__ import annotations

import requests
from fastapi import APIRouter, HTTPException

from ..schemas.feeds import Feed, FeedListResponse, ReorderRequest
from ..services.yaml_store import ensure_map, ensure_seq, get_default_store, new_entry

router = APIRouter(prefix="/api/feeds", tags=["feeds"])


def _feeds_node(data):
    """确保 rss.feeds 是 CommentedSeq 并返回它。"""
    rss = ensure_map(data, "rss")
    return ensure_seq(rss, "feeds")


def _to_feed(item) -> dict:
    return {
        "id": item.get("id", ""),
        "name": item.get("name", ""),
        "url": item.get("url", ""),
        "enabled": item.get("enabled", True),
        "max_age_days": item.get("max_age_days"),
    }


@router.get("", response_model=FeedListResponse)
def list_feeds():
    store = get_default_store()
    data = store.read_plain()
    rss = data.get("rss", {}) or {}
    ff = rss.get("freshness_filter", {}) or {}
    feeds = [_to_feed(f) for f in rss.get("feeds", []) or []]
    return FeedListResponse(
        enabled=bool(rss.get("enabled", False)),
        freshness_filter={
            "enabled": bool(ff.get("enabled", True)),
            "max_age_days": ff.get("max_age_days", 3),
        },
        feeds=feeds,
    )


def _upsert(feed: Feed):
    """新增或更新（按 id 匹配）。返回写入后的纯 dict。"""
    store = get_default_store()

    def mutate(data):
        feeds = _feeds_node(data)
        # 查找同 id
        for entry in feeds:
            if entry.get("id") == feed.id:
                entry["name"] = feed.name
                entry["url"] = feed.url
                entry["enabled"] = feed.enabled
                if feed.max_age_days is None:
                    if "max_age_days" in entry:
                        del entry["max_age_days"]
                else:
                    entry["max_age_days"] = feed.max_age_days
                break
        else:
            new = new_entry(id=feed.id, name=feed.name, url=feed.url, enabled=feed.enabled)
            if feed.max_age_days is not None:
                new["max_age_days"] = feed.max_age_days
            feeds.append(new)

    return store.update(mutate)


@router.post("")
def add_feed(feed: Feed):
    result = _upsert(feed)
    return {"ok": True, "feed": _to_last(result, feed.id)}


@router.put("/{feed_id}")
def update_feed(feed_id: str, feed: Feed):
    if feed_id != feed.id:
        raise HTTPException(400, "路径 id 与 body id 不一致")
    _upsert(feed)
    return {"ok": True}


@router.delete("/{feed_id}")
def delete_feed(feed_id: str):
    store = get_default_store()

    def mutate(data):
        feeds = _feeds_node(data)
        for i, entry in enumerate(feeds):
            if entry.get("id") == feed_id:
                del feeds[i]
                return
        raise HTTPException(404, f"未找到订阅源 id={feed_id}")

    store.update(mutate)
    return {"ok": True}


@router.put("")
def replace_all_feeds(body: dict):
    """用整份列表替换所有订阅源（保留 rss 其余配置）。"""
    items = body.get("feeds", [])
    store = get_default_store()

    def mutate(data):
        rss = ensure_map(data, "rss")
        feeds = ensure_seq(rss, "feeds")
        feeds.clear()
        for it in items:
            entry = new_entry(
                id=it["id"], name=it["name"], url=it["url"],
                enabled=it.get("enabled", True),
            )
            if it.get("max_age_days") is not None:
                entry["max_age_days"] = it["max_age_days"]
            feeds.append(entry)

    store.update(mutate)
    return {"ok": True}


@router.post("/reorder")
def reorder_feeds(req: ReorderRequest):
    """按 ids 列表的新顺序重排订阅源。"""
    store = get_default_store()

    def mutate(data):
        feeds = _feeds_node(data)
        current = {e.get("id"): e for e in feeds}
        ordered = []
        for fid in req.ids:
            if fid in current:
                ordered.append(current.pop(fid))
        # 未在 ids 里列出的，保持原顺序追加到末尾
        for e in feeds:
            if e.get("id") in current:
                ordered.append(e)
        feeds.clear()
        for e in ordered:
            feeds.append(e)

    store.update(mutate)
    return {"ok": True}


@router.post("/{feed_id}/test")
def test_feed(feed_id: str):
    """测试订阅源 URL 是否可达（HEAD/GET，超时 15s）。"""
    store = get_default_store()
    data = store.read_plain()
    rss = data.get("rss", {}) or {}
    target = None
    for f in rss.get("feeds", []) or []:
        if f.get("id") == feed_id:
            target = f
            break
    if not target:
        raise HTTPException(404, f"未找到订阅源 id={feed_id}")

    url = target.get("url", "")
    if not url:
        raise HTTPException(400, "该源未配置 URL")

    try:
        resp = requests.get(url, timeout=15, headers={"User-Agent": "TrendRadar-WebUI/1.0"})
        ok = resp.status_code < 400
        return {
            "ok": ok,
            "status_code": resp.status_code,
            "content_type": resp.headers.get("Content-Type", ""),
            "length": len(resp.content),
        }
    except requests.RequestException as e:
        return {"ok": False, "error": str(e)}


@router.put("/settings")
def update_rss_settings(body: dict):
    """更新 rss.enabled / rss.freshness_filter。"""
    store = get_default_store()

    def mutate(data):
        rss = ensure_map(data, "rss")
        if "enabled" in body:
            rss["enabled"] = bool(body["enabled"])
        if "freshness_filter" in body:
            ff = ensure_map(rss, "freshness_filter")
            ffc = body["freshness_filter"] or {}
            if "enabled" in ffc:
                ff["enabled"] = bool(ffc["enabled"])
            if "max_age_days" in ffc:
                ff["max_age_days"] = int(ffc["max_age_days"])

    store.update(mutate)
    return {"ok": True}


def _to_last(result: dict, feed_id: str):
    for f in result.get("rss", {}).get("feeds", []) or []:
        if f.get("id") == feed_id:
            return f
    return None
