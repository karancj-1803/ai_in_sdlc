"""FastAPI application: middleware, static folders and routers."""
import os
from typing import List

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.context import ATTACHMENTS_DIR, STP_OUTPUT_DIR
from app.api.routes import approvals, files, runs, settings, tickets

app = FastAPI(
    title="SDLC Workflow Orchestrator API",
    description="Multi-Agent SDLC Automation System with LangGraph & FastAPI",
    version="1.0.0",
)


def allowed_origins() -> List[str]:
    """Browser origins that may call the API: the local UI unless CORS_ALLOWED_ORIGINS overrides it."""
    configured = os.getenv("CORS_ALLOWED_ORIGINS", "")
    origins = [origin.strip() for origin in configured.split(",") if origin.strip()]
    return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]


app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/attachments", StaticFiles(directory=str(ATTACHMENTS_DIR)), name="attachments")
app.mount("/stp-output", StaticFiles(directory=str(STP_OUTPUT_DIR)), name="stp-output")


@app.get("/")
def read_root():
    return {
        "status": "online",
        "system": "SDLC Agentic AI Orchestrator",
        "version": "1.0.0",
        "docs_url": "/docs",
    }


# Order matters: /api/v1/runs and /api/v1/settings must be registered before /api/v1/{ticket_id}.
for module in (files, runs, settings, tickets, approvals):
    app.include_router(module.router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", reload=True)
