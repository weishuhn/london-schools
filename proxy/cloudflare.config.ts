import { defineConfig } from "cf/config";
import * as entrypoint from "./src/index.ts" with { type: "cf-worker" };

export default defineConfig({
	worker: {
		name: "london-schools-api",
		compatibilityDate: "2026-10-06",
		entrypoint,
		domains: ["london-schools-api.weishuhn.net"],
		workersDev: false,
	},
});
