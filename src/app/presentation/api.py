"""FastAPI routes: thin HTTP layer over application services and WebRTC adapter."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.infrastructure.repository import InMemorySessionRepository
from app.infrastructure.webrtc import WebRtcTransportAdapter
from app.presentation.schemas import SessionResponse, WebRtcOfferRequest, WebRtcOfferResponse


def create_router(
    sessions: InMemorySessionRepository,
    webrtc: WebRtcTransportAdapter,
) -> APIRouter:
    router = APIRouter()

    async def session_repo() -> InMemorySessionRepository:
        return sessions

    @router.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/metrics")
    async def metrics(repo: InMemorySessionRepository = Depends(session_repo)) -> dict[str, int]:
        active_sessions = await repo.list()
        return {"active_sessions": len(active_sessions)}

    @router.post("/webrtc/offer", response_model=WebRtcOfferResponse)
    async def offer(payload: WebRtcOfferRequest) -> WebRtcOfferResponse:
        answer = await webrtc.handle_offer(payload.sdp, payload.type)
        return WebRtcOfferResponse(**answer)

    @router.get("/sessions/{session_id}", response_model=SessionResponse)
    async def get_session(
        session_id: str,
        repo: InMemorySessionRepository = Depends(session_repo),
    ) -> SessionResponse:
        session = await repo.get(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail="session not found")
        return SessionResponse(
            id=session.id,
            state=session.state.value,
            vad_state=session.vad_state.value,
            sequence_no=session.sequence_no,
            is_closed=session.is_closed,
        )

    @router.post("/sessions/{session_id}/interrupt")
    async def interrupt(session_id: str) -> dict[str, str]:
        await webrtc.service.interrupt_current_reply(session_id)
        return {"status": "interrupted"}

    @router.post("/sessions/{session_id}/stop-turn")
    async def stop_turn(session_id: str) -> dict[str, str]:
        await webrtc.service.stop_current_turn(session_id)
        return {"status": "stopped"}

    @router.post("/sessions/{session_id}/close")
    async def close(session_id: str) -> dict[str, str]:
        await webrtc.close(session_id)
        return {"status": "closed"}

    @router.get("/", response_class=HTMLResponse)
    async def demo_page() -> str:
        return '<meta http-equiv="refresh" content="0; url=/demo/index.html">'

    return router


def mount_demo(app: object) -> None:
    app.mount("/demo", StaticFiles(directory="frontend_demo", html=True), name="demo")


# Junior note: controllers should translate inputs/outputs, not own voice workflow logic.
