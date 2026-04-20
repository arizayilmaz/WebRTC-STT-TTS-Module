// This file is the compiled JavaScript for the React + TypeScript demo source.
const { useEffect, useRef, useState } = React;

function VoiceAssistantDemo() {
  const peerRef = useRef(null);
  const channelRef = useRef(null);
  const streamRef = useRef(null);
  const sessionIdRef = useRef(null);
  const audioRef = useRef(null);
  const [connectionState, setConnectionState] = useState("idle");
  const [sessionId, setSessionId] = useState(null);
  const [sessionState, setSessionState] = useState("Not connected");
  const [partialTranscript, setPartialTranscript] = useState("");
  const [lastUserText, setLastUserText] = useState("");
  const [finalTranscript, setFinalTranscript] = useState("");
  const [assistantText, setAssistantText] = useState("");
  const [debugLines, setDebugLines] = useState([]);
  const [isStoppingTurn, setIsStoppingTurn] = useState(false);
  const [micEnabled, setMicEnabled] = useState(false);
  const [audioDevices, setAudioDevices] = useState([]);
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
    if (isBusy || isConnected) return;
    try {
      setConnectionState("connecting");
      setSessionState("Requesting microphone...");
      pushDebug("requesting microphone");
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error("Microphone API is unavailable. Use http://localhost or HTTPS.");
      }
      const audioConstraint = {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      };
      if (selectedAudioDeviceId) audioConstraint.deviceId = { exact: selectedAudioDeviceId };
      const localStream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraint });
      await refreshAudioDevices();
      const audioTrack = localStream.getAudioTracks()[0];
      if (audioTrack) pushDebug(`microphone selected: ${audioTrack.label || "unknown"}`);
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
        if (peer.connectionState === "connected") setConnectionState("connected");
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
      channel.onmessage = (message) => handleServerEvent(JSON.parse(message.data));
      peer.ontrack = (event) => {
        pushDebug(`remote track: ${event.track.kind}`);
        if (audioRef.current) audioRef.current.srcObject = event.streams[0];
      };
      for (const track of localStream.getAudioTracks()) peer.addTrack(track, localStream);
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
      if (!response.ok) throw new Error(`Offer failed: ${response.status} ${await response.text()}`);
      const answer = await response.json();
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
    if (channel?.readyState === "open") channel.send("stop_turn");
    else if (id) await fetch(`/sessions/${id}/stop-turn`, { method: "POST" });
    setMicrophoneEnabled(false);
    setSessionState("Finishing current speech...");
    window.setTimeout(() => setIsStoppingTurn(false), 700);
  }

  function handleServerEvent(event) {
    pushDebug(`${event.sequence_no} ${event.event_type}`);
    const payload = event.payload || {};
    if (event.event_type === "session_state_changed") setSessionState(String(payload.state ?? ""));
    if (event.event_type === "partial_transcript") setPartialTranscript(String(payload.text ?? ""));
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

  function pushDebug(line) {
    setDebugLines((current) => [`${new Date().toLocaleTimeString()} ${line}`, ...current].slice(0, 80));
  }

  async function cleanupLocalResources() {
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) track.stop();
    }
    if (peerRef.current && peerRef.current.connectionState !== "closed") peerRef.current.close();
    streamRef.current = null;
    peerRef.current = null;
    channelRef.current = null;
    setMicEnabled(false);
    setMicLevel(0);
  }

  function setMicrophoneEnabled(enabled) {
    if (streamRef.current) {
      for (const track of streamRef.current.getAudioTracks()) track.enabled = enabled;
    }
    setMicEnabled(enabled);
    if (!enabled) setMicLevel(0);
  }

  async function refreshAudioDevices() {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    const devices = await navigator.mediaDevices.enumerateDevices();
    setAudioDevices(devices.filter((device) => device.kind === "audioinput"));
  }

  function startMicLevelMeter(stream) {
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextClass) return;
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

  return React.createElement(
    "main",
    { className: "shell" },
    React.createElement(
      "section",
      { className: "controlBand" },
      React.createElement(
        "div",
        null,
        React.createElement("p", { className: "eyebrow" }, "Realtime voice assistant"),
        React.createElement("h1", null, "Press play, then speak."),
        React.createElement("p", { className: "status" }, sessionState),
        sessionId ? React.createElement("p", { className: "sessionId" }, `Session: ${sessionId}`) : null,
        React.createElement(
          "label",
          { className: "devicePicker" },
          "Mikrofon",
          React.createElement(
            "select",
            {
              value: selectedAudioDeviceId,
              onChange: (event) => setSelectedAudioDeviceId(event.target.value),
              disabled: isConnected || isBusy,
            },
            React.createElement("option", { value: "" }, "Varsayilan mikrofon"),
            ...audioDevices.map((device, index) =>
              React.createElement("option", { key: device.deviceId, value: device.deviceId }, device.label || `Mikrofon ${index + 1}`),
            ),
          ),
        ),
        React.createElement("div", { className: "levelMeter", "aria-label": "Microphone level" }, React.createElement("span", { style: { width: `${micLevel}%` } })),
      ),
      React.createElement(
        "div",
        { className: "controls", "aria-label": "Voice controls" },
        React.createElement(
          "button",
          {
            className: `roundButton playButton ${isConnected ? "active" : ""}`,
            onClick: startMicrophoneSession,
            disabled: isBusy || (isConnected && micEnabled),
            "aria-label": isConnected && !micEnabled ? "Resume microphone" : "Start microphone",
          },
          React.createElement("span", { className: "playIcon", "aria-hidden": "true" }),
        ),
        React.createElement(
          "button",
          {
            className: "roundButton stopButton",
            onClick: stopCurrentTurn,
            disabled: (!isConnected && !isBusy) || isStoppingTurn,
            "aria-label": "Finish current speech",
          },
          React.createElement("span", { className: "stopIcon", "aria-hidden": "true" }),
        ),
      ),
    ),
    React.createElement("audio", { ref: audioRef, autoPlay: true, playsInline: true, controls: true, className: "audioPlayer" }),
    React.createElement(
      "section",
      { className: "panels" },
      panel("Partial transcript", React.createElement("p", null, partialTranscript || "Waiting for speech...")),
      panel("Ollama'ya gönderilen metin", React.createElement("pre", null, lastUserText || "Henüz final konuşma metni yok.")),
      panel("Konuşma geçmişi", React.createElement("pre", null, finalTranscript || "Henüz finalize edilmiş konuşma yok.")),
      panel("Assistant", React.createElement("pre", null, assistantText || "No assistant response yet.")),
      panel("Debug", React.createElement("pre", null, debugLines.join("\n") || "No events yet.")),
    ),
  );
}

function panel(title, content) {
  return React.createElement("article", null, React.createElement("h2", null, title), content);
}

function waitForIceGatheringComplete(peer) {
  if (peer.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve) => {
    const timeout = window.setTimeout(resolve, 3000);
    peer.addEventListener("icegatheringstatechange", () => {
      if (peer.iceGatheringState === "complete") {
        window.clearTimeout(timeout);
        resolve();
      }
    });
  });
}

ReactDOM.createRoot(document.getElementById("root")).render(React.createElement(VoiceAssistantDemo));
