"""HTTP request/response schemas for the FastAPI layer."""

from pydantic import BaseModel


class WebRtcOfferRequest(BaseModel):
    sdp: str
    type: str


class WebRtcOfferResponse(BaseModel):
    session_id: str
    sdp: str
    type: str


class SessionResponse(BaseModel):
    id: str
    state: str
    vad_state: str
    sequence_no: int
    is_closed: bool


# Junior note: API schemas keep HTTP validation out of the domain objects.
