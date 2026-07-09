# coding=utf-8
"""鉴权路由：登录。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import auth

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str


@router.post("/login")
def login(req: LoginRequest):
    if not auth.is_auth_enabled():
        raise HTTPException(503, "Web UI 未设置密码（WEB_UI_PASSWORD），拒绝登录")
    if not auth.verify_password(req.password):
        raise HTTPException(401, "密码错误")
    token = auth.create_token()
    return {"token": token}


@router.get("/status")
def auth_status():
    """前端探测：鉴权是否就绪。"""
    return {"auth_required": True, "auth_enabled": auth.is_auth_enabled()}
