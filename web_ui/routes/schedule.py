# coding=utf-8
"""报告模式、调度系统、推送显示区域的路由。

这些是 config.yaml 里的 report / schedule / display / filter 段。
timeline.yaml 不直接编辑（README 明确说大多数人不需要碰），这里只允许切换
``schedule.preset`` 和 ``schedule.enabled``。
"""

from __future__ import annotations

from fastapi import APIRouter

from ..services.yaml_store import ensure_map, ensure_seq, get_default_store

router = APIRouter(prefix="/api/schedule", tags=["schedule"])


@router.get("")
def get_schedule_display():
    """返回 report / schedule / display / filter 段。"""
    store = get_default_store()
    data = store.read_plain()
    report = data.get("report", {}) or {}
    schedule = data.get("schedule", {}) or {}
    display = data.get("display", {}) or {}
    filt = data.get("filter", {}) or {}
    standalone = display.get("standalone", {}) or {}

    return {
        "report": {
            "mode": report.get("mode", "current"),
            "display_mode": report.get("display_mode", "keyword"),
            "sort_by_position_first": bool(report.get("sort_by_position_first", False)),
            "rank_threshold": report.get("rank_threshold", 5),
            "max_news_per_keyword": report.get("max_news_per_keyword", 0),
        },
        "schedule": {
            "enabled": bool(schedule.get("enabled", False)),
            "preset": schedule.get("preset", "morning_evening"),
        },
        "filter": {
            "method": filt.get("method", "keyword"),
            "priority_sort_enabled": bool(filt.get("priority_sort_enabled", True)),
        },
        "display": {
            "region_order": display.get("region_order", ["hotlist", "rss", "new_items", "standalone", "ai_analysis"]),
            "regions": (display.get("regions", {}) or {}),
            "standalone": {
                "platforms": standalone.get("platforms", []),
                "rss_feeds": standalone.get("rss_feeds", []),
                "max_items": standalone.get("max_items", 20),
            },
        },
    }


@router.put("/report")
def update_report(body: dict):
    """更新 report 段。"""
    store = get_default_store()

    def mutate(data):
        report = ensure_map(data, "report")
        for k in ("mode", "display_mode", "sort_by_position_first", "rank_threshold", "max_news_per_keyword"):
            if k in body:
                report[k] = body[k]

    store.update(mutate)
    return {"ok": True}


@router.put("/schedule")
def update_schedule(body: dict):
    """更新 schedule 段（仅 enabled / preset）。"""
    store = get_default_store()

    def mutate(data):
        schedule = ensure_map(data, "schedule")
        if "enabled" in body:
            schedule["enabled"] = bool(body["enabled"])
        if "preset" in body:
            schedule["preset"] = body["preset"]

    store.update(mutate)
    return {"ok": True}


@router.put("/filter")
def update_filter(body: dict):
    """更新 filter 段（method / priority_sort_enabled）。"""
    store = get_default_store()

    def mutate(data):
        filt = ensure_map(data, "filter")
        if "method" in body:
            filt["method"] = body["method"]
        if "priority_sort_enabled" in body:
            filt["priority_sort_enabled"] = bool(body["priority_sort_enabled"])

    store.update(mutate)
    return {"ok": True}


@router.put("/display")
def update_display(body: dict):
    """更新 display 段（region_order / regions / standalone）。"""
    store = get_default_store()

    def mutate(data):
        display = ensure_map(data, "display")
        if "region_order" in body:
            seq = ensure_seq(display, "region_order")
            seq.clear()
            for r in body["region_order"]:
                seq.append(r)
        if "regions" in body:
            regions = ensure_map(display, "regions")
            for k, v in (body["regions"] or {}).items():
                regions[k] = bool(v)
        if "standalone" in body:
            sa = ensure_map(display, "standalone")
            sa_body = body["standalone"] or {}
            if "platforms" in sa_body:
                seq = ensure_seq(sa, "platforms")
                seq.clear()
                for p in sa_body["platforms"]:
                    seq.append(p)
            if "rss_feeds" in sa_body:
                seq = ensure_seq(sa, "rss_feeds")
                seq.clear()
                for p in sa_body["rss_feeds"]:
                    seq.append(p)
            if "max_items" in sa_body:
                sa["max_items"] = int(sa_body["max_items"])

    store.update(mutate)
    return {"ok": True}
