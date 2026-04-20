// This file exists as the React application entrypoint.
import React from "react";
import ReactDOM from "react-dom/client";
import "./styles.css";
import { VoiceAssistantDemo } from "./voice-assistant-demo";

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <VoiceAssistantDemo />
  </React.StrictMode>,
);

// Junior note: keep bootstrapping separate from WebRTC logic.
