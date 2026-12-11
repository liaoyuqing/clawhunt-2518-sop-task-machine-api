"""FastAPI 应用装配。"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes import router as sop_router
from app.sop.errors import SopError


def create_app() -> FastAPI:
    app = FastAPI(
        title="会员空间平台 · SOP 待办状态机与执行接口",
        version="1.0.0",
        description="S3-SOP-009：状态机、执行接口、sop_task_event 事件与审计。",
    )
    app.include_router(sop_router)

    @app.exception_handler(SopError)
    async def _sop_error_handler(_request: Request, exc: SopError) -> JSONResponse:
        """业务异常统一映射为 HTTP 状态码 + 机器可读错误码。"""

        body: Dict[str, Any] = {
            "code": exc.code,
            "message": exc.message,
            "detail": exc.detail,
        }
        return JSONResponse(status_code=exc.status_code, content=body)

    @app.get("/healthz", include_in_schema=False)
    async def _healthz() -> Dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()