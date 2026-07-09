# coding=utf-8
"""热榜平台 CRUD 路由。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..schemas.feeds import Platform, PlatformListResponse, ReorderRequest
from ..services.yaml_store import ensure_map, ensure_seq, get_default_store, new_entry

router = APIRouter(prefix="/api/platforms", tags=["platforms"])


def _sources_node(data):
    platforms = ensure_map(data, "platforms")
    return ensure_seq(platforms, "sources")


def _to_platform(item) -> dict:
    return {
        "id": item.get("id", ""),
        "name": item.get("name", ""),
        "expected_domain": item.get("expected_domain"),
        "enabled": item.get("enabled", True),
    }


@router.get("", response_model=PlatformListResponse)
def list_platforms():
    store = get_default_store()
    data = store.read_plain()
    platforms = data.get("platforms", {}) or {}
    sources = [_to_platform(s) for s in platforms.get("sources", []) or []]
    return PlatformListResponse(
        enabled=bool(platforms.get("enabled", True)),
        api_url=platforms.get("api_url", "") or "",
        sources=sources,
    )


def _upsert(platform: Platform):
    store = get_default_store()

    def mutate(data):
        sources = _sources_node(data)
        for entry in sources:
            if entry.get("id") == platform.id:
                entry["name"] = platform.name
                entry["expected_domain"] = platform.expected_domain or ""
                entry["enabled"] = platform.enabled
                break
        else:
            new = new_entry(
                id=platform.id, name=platform.name,
                expected_domain=platform.expected_domain or "",
                enabled=platform.enabled,
            )
            sources.append(new)

    return store.update(mutate)


@router.post("")
def add_platform(platform: Platform):
    _upsert(platform)
    return {"ok": True}


@router.put("/{platform_id}")
def update_platform(platform_id: str, platform: Platform):
    if platform_id != platform.id:
        raise HTTPException(400, "路径 id 与 body id 不一致")
    _upsert(platform)
    return {"ok": True}


@router.delete("/{platform_id}")
def delete_platform(platform_id: str):
    store = get_default_store()

    def mutate(data):
        sources = _sources_node(data)
        for i, entry in enumerate(sources):
            if entry.get("id") == platform_id:
                del sources[i]
                return
        raise HTTPException(404, f"未找到平台 id={platform_id}")

    store.update(mutate)
    return {"ok": True}


@router.post("/reorder")
def reorder_platforms(req: ReorderRequest):
    store = get_default_store()

    def mutate(data):
        sources = _sources_node(data)
        current = {e.get("id"): e for e in sources}
        ordered = []
        for pid in req.ids:
            if pid in current:
                ordered.append(current.pop(pid))
        for e in sources:
            if e.get("id") in current:
                ordered.append(e)
        sources.clear()
        for e in ordered:
            sources.append(e)

    store.update(mutate)
    return {"ok": True}


@router.put("/settings")
def update_platforms_settings(body: dict):
    """更新 platforms.enabled / platforms.api_url。"""
    store = get_default_store()

    def mutate(data):
        platforms = ensure_map(data, "platforms")
        if "enabled" in body:
            platforms["enabled"] = bool(body["enabled"])
        if "api_url" in body:
            platforms["api_url"] = body["api_url"] or ""

    store.update(mutate)
    return {"ok": True}
