// This file exists so the React demo can be compiled into static assets for FastAPI.
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  base: "/demo/",
  server: {
    proxy: {
      "/webrtc": "http://localhost:8000",
      "/sessions": "http://localhost:8000",
    },
  },
});

// Junior note: base=/demo/ matches FastAPI StaticFiles mount path.
