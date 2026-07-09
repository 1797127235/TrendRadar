# coding=utf-8
"""
TrendRadar Web UI 服务入口。

启动一个 FastAPI 应用：
    - /api/auth/*           登录/状态
    - /api/config           配置总览
    - /api/feeds            RSS 订阅源 CRUD
    - /api/platforms        热榜平台 CRUD
    - /api/keywords         关键词读写
    - /api/system           系统信息
    - /（其余路径）          前端 SPA 静态文件

所有 /api/* （除 /api/auth/*）都要求携带合法 JWT。
"""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from . import auth
from .routes import auth as auth_routes
from .routes import (
    ai as ai_routes,
    config as config_routes,
    feeds as feeds_routes,
    keywords as keywords_routes,
    notification as notification_routes,
    platforms as platforms_routes,
    schedule as schedule_routes,
    system as system_routes,
)

_PUBLIC_PATHS = {"/api/auth/login", "/api/auth/status", "/api/system/health"}


class JwtAuthMiddleware(BaseHTTPMiddleware):
    """对 /api/* 做 JWT 校验（放行 auth 与 health）。

    若鉴权未启用（未设密码），放行所有请求（开发模式）。
    """

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)
        if path in _PUBLIC_PATHS:
            return await call_next(request)

        if not auth.is_auth_enabled():
            # 未设密码：仅允许本机访问 API（防裸奔）
            client = request.client.host if request.client else ""
            if client not in ("127.0.0.1", "::1", "localhost"):
                return JSONResponse(status_code=503, content={"detail": "Web UI 未设置密码，仅允许本机访问"})
            return await call_next(request)

        token = request.headers.get("Authorization", "")
        if token.lower().startswith("bearer "):
            token = token[7:]
        if not token:
            return JSONResponse(status_code=401, content={"detail": "未提供 token"})
        payload = auth.decode_token(token)
        if payload is None:
            return JSONResponse(status_code=401, content={"detail": "token 无效或已过期"})
        return await call_next(request)


def create_app() -> FastAPI:
    app = FastAPI(title="TrendRadar Web UI", version="0.1.0", docs_url="/api/docs", redoc_url=None)

    app.add_middleware(JwtAuthMiddleware)

    app.include_router(auth_routes.router)
    app.include_router(config_routes.router)
    app.include_router(feeds_routes.router)
    app.include_router(platforms_routes.router)
    app.include_router(keywords_routes.router)
    app.include_router(notification_routes.router)
    app.include_router(ai_routes.router)
    app.include_router(schedule_routes.router)
    app.include_router(system_routes.router)

    # 前端静态文件：web_ui/static/dist（构建产物）
    static_dir = Path(__file__).parent / "static" / "dist"
    if static_dir.exists():
        # 挂载静态资源目录（js/css/图片等）
        assets_dir = static_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        index_file = static_dir / "index.html"

        # SPA fallback：根路径和任何非 /api 的未知路径都返回 index.html
        from fastapi.responses import FileResponse, HTMLResponse

        def _serve_spa(full_path: str):
            # 优先返回真实存在的静态文件（favicon 等）
            candidate = static_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            # 否则返回 SPA 入口（Vue Router 接管路由）
            if index_file.exists():
                return HTMLResponse(index_file.read_text(encoding="utf-8"))
            return JSONResponse(status_code=404, content={"detail": "index.html not found"})

        @app.get("/")
        async def spa_root():
            return _serve_spa("")

        @app.get("/{full_path:path}")
        async def spa_fallback(full_path: str):
            return _serve_spa(full_path)
    else:
        @app.get("/")
        async def no_frontend():
            return JSONResponse(
                status_code=200,
                content={
                    "message": "Web UI 后端已启动，但前端未构建。",
                    "hint": "在 web_frontend/ 执行 npm install && npm run build，并将 dist 复制到 web_ui/static/dist/",
                },
            )

    return app


def main():
    """CLI 入口：trendradar-web"""
    import argparse

    parser = argparse.ArgumentParser(description="TrendRadar Web UI")
    parser.add_argument("--host", default=os.environ.get("WEB_UI_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("WEB_UI_PORT", "8088")))
    parser.add_argument("--reload", action="store_true", help="开发模式热重载")
    args = parser.parse_args()

    if not auth.is_auth_enabled():
        # 友好的启动提示，但不阻断（开发本机可用）
        print("=" * 60)
        print("⚠️  警告：未设置 WEB_UI_PASSWORD 环境变量。")
        print("   此时仅允许本机 (127.0.0.1) 访问 API。")
        print("   生产部署请务必设置：export WEB_UI_PASSWORD=你的密码")
        print("=" * 60)

    print(f"🌐 TrendRadar Web UI 启动于 http://{args.host}:{args.port}")

    app = create_app()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
