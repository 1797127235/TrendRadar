# coding=utf-8
"""配置总览路由：读取整份 config.yaml、查看环境变量覆盖、查看版本信息。"""

from __future__ import annotations

from fastapi import APIRouter

from ..services import env_overlay
from ..services.yaml_store import get_default_store

router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("")
def get_config_overview():
    """返回完整的 config.yaml（纯 dict）+ 环境变量覆盖清单。"""
    store = get_default_store()
    data = store.read_plain()
    return {
        "config": data,
        "env_overrides": env_overlay.list_env_overrides(),
    }


@router.get("/raw")
def get_config_raw():
    """返回 config.yaml 的原始文本（供前端"源码查看"）。"""
    store = get_default_store()
    if not store.path.exists():
        return {"content": ""}
    return {"content": store.path.read_text(encoding="utf-8")}


@router.put("/raw")
def update_config_raw(body: dict):
    """直接覆盖整份 config.yaml 文本（先校验再原子写）。"""
    content = body.get("content", "")
    store = get_default_store()
    store.write_raw(content)
    return {"ok": True}
