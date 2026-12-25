import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const proxy = {
  "/api/": { target: process.env.APEX_API_PROXY_TARGET || "http://127.0.0.1:8000", ws: true },
};

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    host: "127.0.0.1",
    proxy,
  },
  preview: { proxy },
});
