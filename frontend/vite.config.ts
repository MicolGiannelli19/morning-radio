/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react-swc"
import { defineConfig } from "vite"

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // The browser only talks to Vite; /api is forwarded to FastAPI, so the
    // backend needs no CORS setup.
    proxy: {
      "/api": process.env.VITE_API_URL ?? "http://localhost:8000",
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
  },
})
