# coding=utf-8
"""AI 配置路由。

管理四部分：
    - ai：共享模型配置（model / api_key / api_base / 超时 / temperature 等）
    - ai_analysis：分析功能开关与参数
    - ai_translation：翻译功能开关与参数
    - ai_filter：智能筛选参数（兴趣文件 ai_interests.txt 也在此管理）

api_key 等敏感字段同样走掩码 + env 覆盖逻辑。
ai_interests.txt 是纯文本（自然语言兴趣描述），单独提供 raw 读写。
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, HTTPException

from ..services import env_overlay
from ..services.atomic_io import atomic_write_text
from ..services.yaml_store import ensure_map, get_default_store
from ..utils import mask_sensitive, is_masked

router = APIRouter(prefix="/api/ai", tags=["ai"])

# ai 段的字段及敏感标记
_AI_FIELDS = [
    ("model", "AI_MODEL", False),
    ("api_key", "AI_API_KEY", True),
    ("api_base", "AI_API_BASE", False),
    ("timeout", "AI_TIMEOUT", False),
    ("temperature", None, False),
    ("max_tokens", None, False),
    ("num_retries", None, False),
    ("fallback_models", None, False),
]

_ANALYSIS_BOOL_FIELDS = [("enabled", "AI_ANALYSIS_ENABLED"), ("include_rss", None),
                         ("include_standalone", None), ("include_rank_timeline", None)]
_ANALYSIS_STR_FIELDS = [("language", None), ("prompt_file", None), ("mode", None)]
_ANALYSIS_INT_FIELDS = [("max_news_for_analysis", None)]

_TRANSLATION_BOOL_FIELDS = [("enabled", "AI_TRANSLATION_ENABLED")]
_TRANSLATION_STR_FIELDS = [("language", "AI_TRANSLATION_LANGUAGE"), ("prompt_file", None)]
_TRANSLATION_SCOPE_BOOL = [("hotlist", None), ("rss", None), ("standalone", None)]
_TRANSLATION_INT_FIELDS = [("batch_size", None), ("batch_interval", None)]


def _interests_path() -> Path:
    """ai_interests.txt 路径（与 trendradar 解析逻辑一致）。"""
    custom = os.environ.get("AI_FILTER_INTERESTS_FILE")
    if custom:
        return Path(custom)
    config_dir = Path(os.environ.get("CONFIG_PATH", "config/config.yaml")).parent
    interests_file = os.environ.get("AI_INTERESTS_FILE")
    if interests_file:
        return config_dir / interests_file
    return config_dir / "ai_interests.txt"


@router.get("")
def get_ai_config():
    """返回 AI 模型 / 分析 / 翻译 / 筛选配置（敏感字段掩码）。"""
    store = get_default_store()
    data = store.read_plain()

    # --- ai 共享模型 ---
    ai_yaml = data.get("ai", {}) or {}
    ai_result = {}
    for field, env_var, sensitive in _AI_FIELDS:
        file_val = ai_yaml.get(field)
        if env_var:
            overlay = env_overlay.resolve_with_source(
                env_overlay.FieldSpec(("ai", field), env_var, "str", sensitive),
                file_val, None,
            )
            display = overlay["value"]
            source = overlay["source"]
        else:
            display = file_val
            source = "file" if file_val is not None else "default"
        if sensitive and display:
            display = mask_sensitive(str(display))
        ai_result[field] = {"value": display, "source": source, "sensitive": sensitive}

    # --- ai_analysis ---
    analysis_yaml = data.get("ai_analysis", {}) or {}
    analysis_result = _build_section(analysis_yaml, "ai_analysis",
                                     _ANALYSIS_BOOL_FIELDS, _ANALYSIS_STR_FIELDS, _ANALYSIS_INT_FIELDS)

    # --- ai_translation ---
    trans_yaml = data.get("ai_translation", {}) or {}
    translation_result = _build_section(trans_yaml, "ai_translation",
                                        _TRANSLATION_BOOL_FIELDS, _TRANSLATION_STR_FIELDS, _TRANSLATION_INT_FIELDS)
    scope_yaml = trans_yaml.get("scope", {}) or {}
    translation_result["scope"] = {
        k: bool(scope_yaml.get(k, True)) for k, _ in _TRANSLATION_SCOPE_BOOL
    }

    # --- ai_filter ---
    filter_yaml = data.get("ai_filter", {}) or {}
    ai_filter_result = {
        "batch_size": filter_yaml.get("batch_size", 200),
        "batch_interval": filter_yaml.get("batch_interval", 2),
        "min_score": filter_yaml.get("min_score", 0.7),
        "reclassify_threshold": filter_yaml.get("reclassify_threshold", 0.6),
        "interests_file": filter_yaml.get("interests_file"),
    }

    return {
        "ai": ai_result,
        "ai_analysis": analysis_result,
        "ai_translation": translation_result,
        "ai_filter": ai_filter_result,
    }


def _build_section(yaml_data, section_name, bool_fields, str_fields, int_fields):
    result = {}
    for field, env_var in bool_fields:
        file_val = yaml_data.get(field)
        if env_var:
            ov = env_overlay.resolve_with_source(
                env_overlay.FieldSpec((section_name, field), env_var, "bool"),
                file_val, None,
            )
            result[field] = {"value": ov["value"], "source": ov["source"]}
        else:
            result[field] = {"value": bool(file_val) if file_val is not None else None,
                             "source": "file" if file_val is not None else "default"}
    for field, env_var in str_fields:
        file_val = yaml_data.get(field)
        if env_var:
            ov = env_overlay.resolve_with_source(
                env_overlay.FieldSpec((section_name, field), env_var, "str"),
                file_val, None,
            )
            result[field] = {"value": ov["value"], "source": ov["source"]}
        else:
            result[field] = {"value": file_val, "source": "file" if file_val is not None else "default"}
    for field, env_var in int_fields:
        file_val = yaml_data.get(field)
        result[field] = {"value": file_val, "source": "file" if file_val is not None else "default"}
    return result


@router.put("/model")
def update_ai_model(body: dict):
    """更新 ai 段（共享模型配置）。"""
    store = get_default_store()

    def mutate(data):
        ai = ensure_map(data, "ai")
        for field, _env, sensitive in _AI_FIELDS:
            if field not in body:
                continue
            new_val = body[field]
            # fallback_models 是列表
            if field == "fallback_models":
                ai[field] = new_val if isinstance(new_val, list) else []
                continue
            if sensitive and isinstance(new_val, str) and is_masked(new_val):
                continue
            ai[field] = new_val

    store.update(mutate)
    return {"ok": True}


@router.put("/analysis")
def update_ai_analysis(body: dict):
    """更新 ai_analysis 段。"""
    store = get_default_store()
    _update_section(body, "ai_analysis", _ANALYSIS_BOOL_FIELDS, _ANALYSIS_STR_FIELDS, _ANALYSIS_INT_FIELDS)
    return {"ok": True}


@router.put("/translation")
def update_ai_translation(body: dict):
    """更新 ai_translation 段（含 scope）。"""
    store = get_default_store()

    def mutate(data):
        trans = ensure_map(data, "ai_translation")
        scope_body = body.pop("scope", None)
        for field, _env in _TRANSLATION_BOOL_FIELDS + _TRANSLATION_STR_FIELDS + _TRANSLATION_INT_FIELDS:
            if field in body:
                trans[field] = body[field]
        if scope_body:
            scope = ensure_map(trans, "scope")
            for field, _ in _TRANSLATION_SCOPE_BOOL:
                if field in scope_body:
                    scope[field] = bool(scope_body[field])

    store.update(mutate)
    return {"ok": True}


@router.put("/filter")
def update_ai_filter(body: dict):
    """更新 ai_filter 段。"""
    store = get_default_store()

    def mutate(data):
        af = ensure_map(data, "ai_filter")
        for k in ("batch_size", "batch_interval", "min_score", "reclassify_threshold", "interests_file"):
            if k in body:
                af[k] = body[k]

    store.update(mutate)
    return {"ok": True}


def _update_section(body, section, bool_fields, str_fields, int_fields):
    """通用段落更新（读改写）。"""
    store = get_default_store()

    def mutate(data):
        sec = ensure_map(data, section)
        for field, _env in bool_fields + str_fields + int_fields:
            if field in body:
                sec[field] = body[field]

    store.update(mutate)


# --- ai_interests.txt ---

@router.get("/interests")
def get_interests():
    """读取 ai_interests.txt 原文。"""
    p = _interests_path()
    if not p.exists():
        return {"content": "", "path": str(p)}
    return {"content": p.read_text(encoding="utf-8"), "path": str(p)}


@router.put("/interests")
def update_interests(body: dict):
    """写入 ai_interests.txt（用于 AI 智能筛选的兴趣描述）。"""
    content = body.get("content", "")
    p = _interests_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(p, content, backup=True)
    return {"ok": True}
