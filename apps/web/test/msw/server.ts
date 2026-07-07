import { setupServer } from "msw/node";

import { handlers } from "./handlers";

// Node-side MSW server for Vitest. Playwright uses `page.route`, not MSW.
export const server = setupServer(...handlers);
