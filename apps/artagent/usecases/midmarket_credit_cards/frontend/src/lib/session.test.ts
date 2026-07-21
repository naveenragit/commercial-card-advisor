import { describe, expect, it } from "vitest";

import {
  clearSessionPreferences,
  readSessionPreferences,
  saveSessionPreferences,
} from "./session";

describe("session storage privacy", () => {
  it("stores only opaque session identity and non-sensitive mode", () => {
    const storage = window.sessionStorage;
    storage.clear();

    saveSessionPreferences(storage, "session_contract", "speech-cascade");

    expect(Object.keys(storage).sort()).toEqual([
      "midmarket-cards.mode",
      "midmarket-cards.session-id",
    ]);
    expect(readSessionPreferences(storage)).toEqual({
      sessionId: "session_contract",
      mode: "speech-cascade",
    });
    expect(JSON.stringify(storage)).not.toContain("account");
    expect(JSON.stringify(storage)).not.toContain("recommendation");
  });

  it("clears every browser-owned session hint", () => {
    const storage = window.sessionStorage;
    saveSessionPreferences(storage, "session_contract", "speech-cascade");

    clearSessionPreferences(storage);

    expect(Object.keys(storage)).toEqual([]);
    expect(readSessionPreferences(storage)).toEqual({
      sessionId: null,
      mode: "voice-live",
    });
  });
});