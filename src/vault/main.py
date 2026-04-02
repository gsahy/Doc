"""
OBIS Vault Service — FastAPI 主入口
对应白皮书 Section 4.4

统一提供：PKI + KMS + BatchAuth + EdgeHSM 管理
"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import logging
import os

from .pki.pki_routes import router as pki_router
from .kms.kms_routes import router as kms_router
from .edge_hsm.batch_auth_routes import router as batch_auth_router
from .edge_hsm.edge_hsm_routes import router as edge_hsm_router
from .hsm.hsm_client import get_hsm_client

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper())
log = logging.getLogger("vault")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动：初始化 HSM 连接
    hsm = get_hsm_client()
    log.info(f"Vault Service started | HSM provider: {os.getenv('HSM_PROVIDER', 'softhsm')}")
    yield
    # 关闭：释放 HSM session
    hsm.close()
    log.info("Vault Service shutting down")


app = FastAPI(
    title="OBIS Vault Service",
    description="Cryptographic infrastructure: PKI, KMS, Batch Authorization",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type"],
)

# 路由注册
app.include_router(pki_router,        prefix="/api/v1")
app.include_router(kms_router,        prefix="/api/v1")
app.include_router(batch_auth_router, prefix="/api/v1")
app.include_router(edge_hsm_router,   prefix="/api/v1")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "vault",
        "hsmProvider": os.getenv("HSM_PROVIDER", "softhsm"),
        "fipsCompliant": os.getenv("HSM_PROVIDER") in ("cloudhsm", "thales_luna"),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=3001, reload=True)
