// The likely intents a session can have (agentcake/data/intent.json: Shopping, Quick visit, Collecting content,
// Comparing products, Login, Browsing), in the order their rules are tried, read when the pages are built
// (vite.config.ts), so the filters name them as the API's answers do.
import type { IntentKey } from "@/data/types"

export const INTENTS: { key: IntentKey; label: string }[] = import.meta.env.VITE_INTENTS
export const INTENT_KEYS: IntentKey[] = INTENTS.map((intent) => intent.key)
