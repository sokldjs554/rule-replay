import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 3000,
    strictPort: true,
    proxy: {
      "/v1": process.env.RR_API_TARGET || "http://127.0.0.1:8765",
      "/healthz": process.env.RR_API_TARGET || "http://127.0.0.1:8765",
    },
    allowedHosts: process.env.RR_PREVIEW_HOST
      ? [process.env.RR_PREVIEW_HOST]
      : [],
  },
});
