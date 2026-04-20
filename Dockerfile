# This file exists to build the FastAPI/WebRTC app with native audio dependencies.
FROM python:3.11-slim-bookworm AS whisper-builder

ARG WHISPER_CPP_REF=master
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential cmake git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt
RUN git clone --depth 1 --branch ${WHISPER_CPP_REF} https://github.com/ggerganov/whisper.cpp.git
WORKDIR /opt/whisper.cpp
RUN cmake -B build -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_EXAMPLES=ON \
    && cmake --build build --config Release -j 2

FROM python:3.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
      curl \
      espeak-ng \
      ffmpeg \
      gcc \
      libc6-dev \
      libavdevice59 \
      libavfilter8 \
      libopus0 \
      libvpx7 \
      libsrtp2-1 \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --shell /usr/sbin/nologin appuser

WORKDIR /app
COPY pyproject.toml README.md ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir ".[dev]" piper-tts

COPY --from=whisper-builder /opt/whisper.cpp /opt/whisper.cpp
COPY src ./src
COPY frontend_demo/dist ./frontend_demo

RUN mkdir -p /models/whisper /models/piper /tmp/voice-assistant \
    && chown -R appuser:appuser /app /models /tmp/voice-assistant

USER appuser

HEALTHCHECK --interval=20s --timeout=5s --retries=5 CMD curl -fsS http://127.0.0.1:8000/health || exit 1

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# Junior note: models are not baked into the image; mount them as volumes.
