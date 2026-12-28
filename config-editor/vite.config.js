import { defineConfig } from "vite";
import { sveltekit } from "@sveltejs/kit/vite";

// @ts-expect-error process is a nodejs global
const host = process.env.TAURI_DEV_HOST;

// Alpha and beta builds show the Assistant (src/lib/features.ts). CI sets
// MCM_VERSION for every build. A release candidate matches the stable release,
// so it doesn't.
// @ts-expect-error process is a nodejs global
process.env.VITE_MCM_ASSISTANT ??= /-(alpha|beta)/.test(process.env.MCM_VERSION ?? "") ? "1" : "0";

// https://vite.dev/config/
export default defineConfig(async () => ({
  plugins: [sveltekit()],

  test: {
    // e2e/ holds Playwright specs (npm run test:e2e) — not runnable by vitest.
    exclude: ["e2e/**", "node_modules/**"],
  },

  // Vite options tailored for Tauri development and only applied in `tauri dev` or `tauri build`
  //
  // 1. prevent Vite from obscuring rust errors
  clearScreen: false,
  // 2. tauri expects a fixed port, fail if that port is not available
  server: {
    port: 1420,
    strictPort: true,
    host: host || false,
    hmr: host
      ? {
          protocol: "ws",
          host,
          port: 1421,
        }
      : undefined,
    fs: {
      // SvelteKit only lets the dev server read src/ and node_modules. The
      // assistant's tool definitions and prompt live in agent/, shared with the
      // Rust MCP server (src/lib/agent.ts imports them).
      allow: ["agent"],
    },
    watch: {
      // 3. tell Vite to ignore watching `src-tauri`
      ignored: ["**/src-tauri/**"],
    },
  },
}));
