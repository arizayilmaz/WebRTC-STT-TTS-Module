// This file exists to provide a small React + TypeScript WebRTC voice client.
import { useEffect, useRef, useState } from "react";

type ConnectionState = "idle" | "connecting" | "connected" | "failed" | "closed";

type ClientEvent = {
  event_type: string;
  session_id: string;
  sequence_no: number;
  timestamp: string;
  payload: Record<string, unknown>;
};

type WebRtcAnswer = {
  session_id: string;
  sdp: string;
  type: RTCSdpType;
};

type WindowWithWebkitAudio = Window &
  typeof globalThis & {
    webkitAudioContext?: typeof AudioContext;
  };

export function VoiceAssistantDemo() {
  const peerRef = useRef<RTCPeerConnection | null>(null);
  const channelRef = useRef<RTCDataChannel | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const sessionIdRef = useRef<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const [connectionState, setConnectionState] = useState<ConnectionState>("idle");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessionState, setSessionState] = useState("Not connected");
  const [partialTranscript, setPartialTranscript] = useState("");
  const [lastUserText, setLastUserText] = useState("");
  const [finalTranscript, setFinalTranscript] = useState("");
  const [assistantText, setAssistantText] = useState("");
  const [debugLines, setDebugLines] = useState<string[]>([]);
  const [isStoppingTurn, setIsStoppingTurn] = useState(false);
  const [micEnabled, setMicEnabled] = useState(false);
  const [audioDevices, setAudioDevices] = useState<MediaDeviceInfo[]>([]);
  const [selectedAudioDeviceId, setSelectedAudioDeviceId] = useState("");
  const [micLevel, setMicLevel] = useState(0);

  const isConnected = connectionState === "connected";
  const isBusy = connectionState === "connecting";

  useEffect(() => {
    void refreshAudioDevices();
  }, []);

  async function startMicrophoneSession() {
    if (isConnected && !micEnabled) {
      setMicrophoneEnabled(true);
      setSessionState("Connected. Speak when ready.");
      pushDebug("microphone resumed");
      return;
    }
    if (isBusy || isConnected) {
      return;
    }

    try {
      setConnectionState("connecting");
      setSessionState("Requesting microphone...");
      pushDebug("requesting microphone");

      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error("Microphone API is unavailable. Use http://localhost or HTTPS.");
      }

      const audioConstraint: MediaTrackConstraints = {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      };
      if (selectedAudioDeviceId) {
        audioConstraint.deviceId = { exact: selectedAudioDeviceId };
      }

      const localStream = await navigator.mediaDevices.getUserMedia({
        audio: audioConstraint,
      });
      await refreshAudioDevices();
      const audioTrack = localStream.getAudioTracks()[0];
      if (audioTrack) {
        pushDebug(`microphone selected: ${audioTrack.label || "unknown"}`);
      }
      streamRef.current = localStream;
      setMicEnabled(true);
      startMicLevelMeter(localStream);
      pushDebug(`microphone tracks: ${localStream.getAudioTracks().length}`);

      const peer = new RTCPeerConnection();
      peerRef.current = peer;

      peer.onicegatheringstatechange = () => pushDebug(`ice gathering: ${peer.iceGatheringState}`);
      peer.oniceconnectionstatechange = () => pushDebug(`ice connection: ${peer.iceConnectionState}`);
      peer.onconnectionstatechange = () => {
        pushDebug(`peer connection: ${peer.connectionState}`);
        if (peer.connectionState === "connected") {
          setConnectionState("connected");
        }
        if (peer.connectionState === "failed") {
          setConnectionState("failed");
          setSessionState("Connection failed");
        }
        if (peer.connectionState === "closed") {
          setConnectionState("closed");
          setSessionState("Closed");
        }
      };

      const channel = peer.createDataChannel("events");
      channelRef.current = channel;
      channel.onopen = () => pushDebug("data channel open");
      channel.onclose = () => pushDebug("data channel closed");
      channel.onerror = () => pushDebug("data channel error");
      channel.onmessage = (message) => handleServerEvent(JSON.parse(message.data) as ClientEvent);

      peer.ontrack = (event) => {
        pushDebug(`remote track: ${event.track.kind}`);
        if (audioRef.current) {
          audioRef.current.srcObject = event.streams[0];
        }
      };

      for (const track of localStream.getAudioTracks()) {
        peer.addTrack(track, localStream);
      }

      setSessionState("Creating WebRTC offer...");
      const offer = await peer.createOffer();
      await peer.setLocalDescription(offer);
      await waitForIceGatheringComplete(peer);

      setSessionState("Connecting to backend...");
      pushDebug("posting /webrtc/offer");
      const response = await fetch("/webrtc/offer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(peer.localDescription),
      });
      if (!response.ok) {
        throw new Error(`Offer failed: ${response.status} ${await response.text()}`);
      }

      const answer = (await response.json()) as WebRtcAnswer;
      sessionIdRef.current = answer.session_id;
      setSessionId(answer.session_id);
      await peer.setRemoteDescription({ type: answer.type, sdp: answer.sdp });

      setSessionState("Connected. Speak when ready.");
      setConnectionState("connected");
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      pushDebug(`connect error: ${message}`);
      setSessionState(message);
      setConnectionState("failed");
      await cleanupLocalResources();
    }
  }

  async function stopCurrentTurn() {
    const id = sessionIdRef.current;
    const channel = channelRef.current;

    pushDebug("stop pressed");
    setIsStoppingTurn(true);
    if (channel?.readyState === "open") {
      channel.send("stop_turn");
    } else if (id) {
      await fetch(`/sessions/${id}/stop-turn`, { method: "POST" });
    }
    setMicrophoneEnabled(false);
    setSessionState("Finishing current speech...");
    window.setTimeout(() => setIsStoppingTurn(false), 700);
  }

  function handleServerEvent(event: ClientEvent) {
    pushDebug(`${event.sequence_no} ${event.event_type}`);
    const payload = event.payload;

    if (event.event_type === "session_state_changed") {
      setSessionState(String(payload.state ?? ""));
    }
    if (event.event_type === "partial_transcript") {
      setPartialTranscript(String(payload.text ?? ""));
    }
    if (event.event_type === "final_transcript") {
      const text = String(payload.text ?? "");
      const ignored = Boolean(payload.ignored);
      setLastUserText(ignored ? `${text}\n\nBu metin Ollama'ya gonderilmedi: Whisper bunu konusma degil arka plan sesi olarak algiladi.` : text);
      setFinalTranscript((current) => `${current}${ignored ? "[IGNORED] " : ""}${text}\n`);
      setPartialTranscript("");
      setAssistantText("");
      setMicrophoneEnabled(false);
    }
    if (event.event_type === "llm_chunk") {
      setAssistantText((current) => `${current}${String(payload.text ?? "")}`);
    }
    if (event.event_type === "error") {
      setSessionState(`Error: ${String(payload.message ?? "unknown")}`);
    }
    if (event.event_type === "input_idle_timeout") {
      setMicrophoneEnabled(false);
      setSessionState(String(payload.message ?? "No speech detected."));
      pushDebug("microphone paused after input idle timeout");
    }
  }

  function pushDebug(line: string) {
    setDebugLines((current) => [`${new Date().toLocaleTimeString()} ${line}`, ...current].slice(0, 80));
  }

  async function cleanupLocalResources() {
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.stop();
      }
    }
    if (peerRef.current && peerRef.current.connectionState !== "closed") {
      peerRef.current.close();
    }
    streamRef.current = null;
    peerRef.current = null;
    channelRef.current = null;
    setMicEnabled(false);
    setMicLevel(0);
  }

  function setMicrophoneEnabled(enabled: boolean) {
    if (streamRef.current) {
      for (const track of streamRef.current.getAudioTracks()) {
        track.enabled = enabled;
      }
    }
    setMicEnabled(enabled);
    if (!enabled) {
      setMicLevel(0);
    }
  }

  async function refreshAudioDevices() {
    if (!navigator.mediaDevices?.enumerateDevices) {
      return;
    }
    const devices = await navigator.mediaDevices.enumerateDevices();
    setAudioDevices(devices.filter((device) => device.kind === "audioinput"));
  }

  function startMicLevelMeter(stream: MediaStream) {
    const AudioContextClass = window.AudioContext || (window as WindowWithWebkitAudio).webkitAudioContext;
    if (!AudioContextClass) {
      return;
    }
    const context = new AudioContextClass();
    const source = context.createMediaStreamSource(stream);
    const analyser = context.createAnalyser();
    analyser.fftSize = 512;
    source.connect(analyser);
    const data = new Uint8Array(analyser.fftSize);

    const tick = () => {
      if (!streamRef.current || streamRef.current !== stream) {
        void context.close();
        return;
      }
      analyser.getByteTimeDomainData(data);
      let sum = 0;
      for (const value of data) {
        const centered = value - 128;
        sum += centered * centered;
      }
      setMicLevel(Math.min(100, Math.round(Math.sqrt(sum / data.length) * 4)));
      window.requestAnimationFrame(tick);
    };
    tick();
  }

  return (
    <main className="shell">
      <section className="controlBand">
        <div>
          <p className="eyebrow">Realtime voice assistant</p>
          <h1>Press play, then speak.</h1>
          <p className="status">{sessionState}</p>
          {sessionId ? <p className="sessionId">Session: {sessionId}</p> : null}
          <label className="devicePicker">
            Mikrofon
            <select
              value={selectedAudioDeviceId}
              onChange={(event) => setSelectedAudioDeviceId(event.target.value)}
              disabled={isConnected || isBusy}
            >
              <option value="">Varsayilan mikrofon</option>
              {audioDevices.map((device, index) => (
                <option key={device.deviceId} value={device.deviceId}>
                  {device.label || `Mikrofon ${index + 1}`}
                </option>
              ))}
            </select>
          </label>
          <div className="levelMeter" aria-label="Microphone level">
            <span style={{ width: `${micLevel}%` }} />
          </div>
        </div>

        <div className="controls" aria-label="Voice controls">
          <button
            className={`roundButton playButton ${isConnected ? "active" : ""}`}
            onClick={startMicrophoneSession}
            disabled={isBusy || (isConnected && micEnabled)}
            aria-label={isConnected && !micEnabled ? "Resume microphone" : "Start microphone"}
          >
            <span className="playIcon" aria-hidden="true" />
          </button>
          <button
            className="roundButton stopButton"
            onClick={stopCurrentTurn}
            disabled={(!isConnected && !isBusy) || isStoppingTurn}
            aria-label="Finish current speech"
          >
            <span className="stopIcon" aria-hidden="true" />
          </button>
        </div>
      </section>

      <audio ref={audioRef} autoPlay playsInline controls className="audioPlayer" />

      <section className="panels">
        <article>
          <h2>Partial transcript</h2>
          <p>{partialTranscript || "Waiting for speech..."}</p>
        </article>
        <article>
          <h2>Ollama'ya gönderilen metin</h2>
          <pre>{lastUserText || "Henüz final konuşma metni yok."}</pre>
        </article>
        <article>
          <h2>Konuşma geçmişi</h2>
          <pre>{finalTranscript || "Henüz finalize edilmiş konuşma yok."}</pre>
        </article>
        <article>
          <h2>Assistant</h2>
          <pre>{assistantText || "No assistant response yet."}</pre>
        </article>
        <article>
          <h2>Debug</h2>
          <pre>{debugLines.join("\n") || "No events yet."}</pre>
        </article>
      </section>
    </main>
  );
}

function waitForIceGatheringComplete(peer: RTCPeerConnection) {
  if (peer.iceGatheringState === "complete") {
    return Promise.resolve();
  }
  return new Promise<void>((resolve) => {
    const timeout = window.setTimeout(resolve, 3000);
    peer.addEventListener("icegatheringstatechange", () => {
      if (peer.iceGatheringState === "complete") {
        window.clearTimeout(timeout);
        resolve();
      }
    });
  });
}

// Junior note: one component is enough here; split it only when behavior grows.
