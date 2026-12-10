import { readFileSync } from "node:fs"
import path from "node:path"
import { defineConfig, type Plugin } from "vite"
import react from "@vitejs/plugin-react"
import tailwindcss from "@tailwindcss/vite"
import { cakeStatic } from "./scripts/cake-static.mjs"
import { fixtureApi } from "./scripts/fixture-api.mjs"
import { thirdPartyNotices } from "./scripts/notices.mjs"

/** `npm run dev` and `npm run preview` answer /api from src/data/fixtures (scripts/fixture-api.mjs), and serve the replay
 *  player's files under /static/ (scripts/cake-static.mjs) as cake does. The
 *  build includes none of them: in the release, cake (Python) answers /api and serves /static/. */
function fixtureApiForDev(): Plugin {
  const handlers = () => [fixtureApi(), cakeStatic()]
  return {
    name: "cake-fixture-api",
    configureServer: (server) => { for (const handler of handlers()) server.middlewares.use(handler) },
    configurePreviewServer: (server) => { for (const handler of handlers()) server.middlewares.use(handler) },
  }
}

/** The product's name, from AgentCake's own data file, the one place it is written: the pages read it as
 *  import.meta.env.VITE_PRODUCT_NAME (src/lib/product.ts) and index.html as %VITE_PRODUCT_NAME% (the browser title). */
const product = JSON.parse(readFileSync(path.resolve(__dirname, "../agentcake/data/product.json"), "utf8"))
/** The repository at this version's tag, where the documents a page names are (SERVER.md): product.json's "source" with
 *  the version of agentcake/__init__.py, as agentcake/wording.py fills it for the command line. The pages read it as
 *  import.meta.env.VITE_SOURCE (src/lib/product.ts); a page only links to it and loads nothing from it. */
const version = /^__version__ = "([^"]+)"/m.exec(readFileSync(path.resolve(__dirname, "../agentcake/__init__.py"), "utf8"))?.[1]
if (!version) throw new Error("agentcake/__init__.py has no __version__")
const source = product.source.replace("{version}", version)
/** The names of the session categories and a sentence on each, from the one file the API's words
 *  use too (agentcake/data/judging.en.json): the pages read them as import.meta.env.VITE_TAXONOMY (src/lib/taxonomy.ts). */
const judging = JSON.parse(readFileSync(path.resolve(__dirname, "../agentcake/data/judging.en.json"), "utf8"))
const TAXONOMY_KEYS = ["title", "counted", "verdicts", "unsure", "evidence", "turns", "names"]
/** {name} in these words is the product's name, filled in here as the API fills in its own words. */
const taxonomy = JSON.parse(JSON.stringify(Object.fromEntries(TAXONOMY_KEYS.map((key) => [key, judging[key]]))).replaceAll("{name}", product.name))

/** The likely intents' keys and names, in the order their rules are tried, from the file the API's intents come from
 *  (agentcake/data/intent.json names): the pages read them as import.meta.env.VITE_INTENTS (src/lib/intents.ts). */
const intentNames: Record<string, string> = JSON.parse(readFileSync(path.resolve(__dirname, "../agentcake/data/intent.json"), "utf8")).names
const intents = Object.entries(intentNames).map(([key, label]) => ({ key, label }))

/** The month names and "{month} {year}" the Trends chart's time axis writes months with ("Nov 2026"), from the words the
 *  API writes its days and hours with (agentcake/data/api.en.json "when"): the pages read them as
 *  import.meta.env.VITE_MONTHS (src/components/cake/trends-chart.tsx). */
const when = JSON.parse(readFileSync(path.resolve(__dirname, "../agentcake/data/api.en.json"), "utf8")).when
const months = { months: when.months, monthYear: when.month_year }

// Built to dist/ as static files; cake (Python) serves them and a JSON API. Relative base so it works under any path.
// The build also writes the bundled packages' licence notices into dist/ (scripts/notices.mjs, settings in notices.json).
export default defineConfig({
  base: "./",
  define: {
    "import.meta.env.VITE_PRODUCT_NAME": JSON.stringify(product.name),
    "import.meta.env.VITE_SOURCE": JSON.stringify(source),
    "import.meta.env.VITE_TAXONOMY": JSON.stringify(taxonomy),
    "import.meta.env.VITE_MONTHS": JSON.stringify(months),
    "import.meta.env.VITE_INTENTS": JSON.stringify(intents),
  },
  plugins: [react(), tailwindcss(), fixtureApiForDev(), thirdPartyNotices({ root: __dirname, settingsFile: path.resolve(__dirname, "notices.json") })],
  resolve: { alias: { "@": path.resolve(__dirname, "./src") } },
  build: {
    outDir: "dist",
    assetsInlineLimit: 0,
    rolldownOptions: { input: { main: path.resolve(__dirname, "index.html") } },
  },
})
