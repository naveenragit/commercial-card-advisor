const SESSION_ID_KEY = "midmarket-cards.session-id";
const MODE_KEY = "midmarket-cards.mode";

export type OrchestrationMode = "voice-live" | "speech-cascade";

export function saveSessionPreferences(
  storage: Storage,
  sessionId: string,
  mode: OrchestrationMode,
): void {
  storage.setItem(SESSION_ID_KEY, sessionId);
  storage.setItem(MODE_KEY, mode);
}

export function clearSessionPreferences(storage: Storage): void {
  storage.removeItem(SESSION_ID_KEY);
  storage.removeItem(MODE_KEY);
}

export function readSessionPreferences(
  storage: Storage,
): { sessionId: string | null; mode: OrchestrationMode } {
  const mode = storage.getItem(MODE_KEY);
  return {
    sessionId: storage.getItem(SESSION_ID_KEY),
    mode: mode === "speech-cascade" ? mode : "voice-live",
  };
}