"""WebRTC adapter that connects browser tracks/data channels to the session service."""

from __future__ import annotations

import asyncio
import contextlib
import time
from typing import Any

import av
from aiortc import RTCPeerConnection, RTCSessionDescription
from aiortc.mediastreams import MediaStreamError
from av.audio.resampler import AudioResampler

from app.application.session_service import VoiceSessionService
from app.domain.audio import AudioFrame
from app.infrastructure.event_stream import ClientEventStreamAdapter
from app.infrastructure.settings import Settings
from app.infrastructure.tts_track import QueuedTtsAudioTrack


class WebRtcTransportAdapter:
    def __init__(
        self,
        settings: Settings,
        service: VoiceSessionService,
        events: ClientEventStreamAdapter,
    ) -> None:
        self.settings = settings
        self.service = service
        self.events = events
        self._peers: dict[str, RTCPeerConnection] = {}

    async def handle_offer(self, sdp: str, offer_type: str) -> dict[str, str]:
        session = await self.service.create_session()
        peer = RTCPeerConnection()
        self._peers[session.id] = peer
        self.service.logger.info("webrtc offer received", session_id=session.id)

        tts_track = QueuedTtsAudioTrack(
            sample_rate=self.settings.audio_sample_rate,
            frame_duration_ms=self.settings.audio_frame_duration_ms,
        )
        peer.addTrack(tts_track)

        @peer.on("datachannel")
        def on_datachannel(channel: Any) -> None:
            asyncio.create_task(self.events.attach_channel(session.id, channel))

            @channel.on("message")
            def on_message(message: str) -> None:
                if message == "interrupt":
                    asyncio.create_task(self.service.interrupt_current_reply(session.id))
                if message == "stop_turn":
                    asyncio.create_task(self.service.stop_current_turn(session.id))
                if message == "close":
                    asyncio.create_task(self.close(session.id))

        @peer.on("track")
        def on_track(track: Any) -> None:
            if track.kind == "audio":
                task = asyncio.create_task(self._consume_audio_track(session.id, track))
                session.register_transport_task(task)

        @peer.on("connectionstatechange")
        async def on_connectionstatechange() -> None:
            if peer.connectionState in {"failed", "closed", "disconnected"}:
                await self.close(session.id)

        await peer.setRemoteDescription(RTCSessionDescription(sdp=sdp, type=offer_type))
        await self.service.mark_ready(session.id, audio_output=tts_track)
        answer = await peer.createAnswer()
        await peer.setLocalDescription(answer)
        self.service.logger.info("webrtc answer created", session_id=session.id)
        return {
            "session_id": session.id,
            "sdp": peer.localDescription.sdp,
            "type": peer.localDescription.type,
        }

    async def close(self, session_id: str) -> None:
        peer = self._peers.pop(session_id, None)
        await self.events.detach_channel(session_id)
        if peer:
            await peer.close()
        with contextlib.suppress(KeyError):
            await self.service.close_session(session_id)

    async def _consume_audio_track(self, session_id: str, track: Any) -> None:
        resampler = AudioResampler(
            format="s16",
            layout="mono",
            rate=self.settings.audio_sample_rate,
        )
        started_at = time.monotonic()
        carry = b""
        bytes_per_frame = int(
            self.settings.audio_sample_rate
            * 2
            * self.settings.audio_frame_duration_ms
            / 1000
        )
        while True:
            try:
                media_frame = await track.recv()
            except MediaStreamError:
                self.service.logger.info("audio track ended", session_id=session_id)
                return
            for audio_frame in resampler.resample(media_frame):
                pcm = _audio_frame_to_pcm(audio_frame)
                carry += pcm
                while len(carry) >= bytes_per_frame:
                    chunk = carry[:bytes_per_frame]
                    carry = carry[bytes_per_frame:]
                    timestamp_ms = int((time.monotonic() - started_at) * 1000)
                    await self.service.consume_incoming_audio_frame(
                        session_id,
                        AudioFrame(
                            pcm=chunk,
                            sample_rate=self.settings.audio_sample_rate,
                            channels=1,
                            duration_ms=self.settings.audio_frame_duration_ms,
                            timestamp_ms=timestamp_ms,
                        ),
                    )


def _audio_frame_to_pcm(frame: av.AudioFrame) -> bytes:
    # Use ndarray instead of raw plane bytes so padded frame buffers cannot leak into PCM.
    return frame.to_ndarray().astype("int16", copy=False).reshape(-1).tobytes()


# Junior note: WebRTC uses a data channel for JSON events and an audio track for TTS playback.
