import deckyPlugin from "@decky/rollup";
import { existsSync, readFileSync } from "node:fs";

// The third-party notices travel at the top of the bundle itself.
const thirdPartyNotices = {
  name: "third-party-notices",
  banner() {
    const file = new URL("../THIRD_PARTY_NOTICES.md", import.meta.url);
    if (!existsSync(file)) return "";
    return "/*!\n" + readFileSync(file, "utf8").replace(/\*\//g, "* /") + "\n*/";
  },
};

// 12/12/2026 (optimisation): Decky never reads dist/index.js.map, yet it was 1.75 MB (491 KB compressed, 48 % of the
// Decky ZIP), carrying the full react-icons source. @decky/rollup forces `sourcemap: true` after merging our options, so
// the output options are rewritten here: no map file, no sourceMappingURL comment in index.js.
const noSourceMap = {
  name: "no-source-map",
  outputOptions(options) {
    return { ...options, sourcemap: false };
  },
};

export default deckyPlugin({ plugins: [thirdPartyNotices, noSourceMap] });
