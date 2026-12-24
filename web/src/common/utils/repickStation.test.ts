import { beforeEach, describe, expect, it } from "vitest";
import { PLAYBACK_STATE } from "@/models/enum";
import usePlaybackState from "@/store/usePlaybackState";
import { playIfPickedAgain } from "@/utils/repickStation";

const state = () => usePlaybackState.getState().playbackState;
const setState = (s: PLAYBACK_STATE) => usePlaybackState.getState().setPlaybackState(s);

describe("playIfPickedAgain", () => {
  beforeEach(() => setState(PLAYBACK_STATE.STOPPED));

  it("starts the selected station when it is stopped", () => {
    playIfPickedAgain("radio-vestea-buna", "radio-vestea-buna");
    expect(state()).toBe(PLAYBACK_STATE.STARTED);
  });

  it("leaves it alone while it connects or plays", () => {
    for (const s of [PLAYBACK_STATE.STARTED, PLAYBACK_STATE.BUFFERING, PLAYBACK_STATE.PLAYING]) {
      setState(s);
      playIfPickedAgain("radio-vestea-buna", "radio-vestea-buna");
      expect(state()).toBe(s);
    }
  });

  it("leaves another station, or the first one picked, to the player", () => {
    playIfPickedAgain("radio-gosen", "radio-vestea-buna");
    playIfPickedAgain("radio-gosen", undefined);
    expect(state()).toBe(PLAYBACK_STATE.STOPPED);
  });
});
