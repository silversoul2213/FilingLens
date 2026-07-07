import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tsconfigPaths from "vite-tsconfig-paths";

export default defineConfig({
  plugins: [react(), tsconfigPaths()],
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./test/setup.ts"],
    // Component/unit tests only. Playwright (e2e/) runs a separate binary and must
    // never be collected by Vitest — its `test`/`expect` globals would collide.
    include: ["{app,components,lib}/**/*.test.{ts,tsx}"],
    exclude: ["node_modules", "e2e", ".next"],
    css: false,
  },
});
