import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

/** The dashboard is built into the Python package, so people who install it need no Node. */
export default defineConfig({
  root: "dashboard",
  publicDir: "../public",
  plugins: [react()],
  build: { outDir: "../../../src/mukhauta/dashboard/page", emptyOutDir: true, assetsInlineLimit: 0, modulePreload: { polyfill: false } },
  server: { proxy: { "/api": "http://127.0.0.1:8484" } },
});
