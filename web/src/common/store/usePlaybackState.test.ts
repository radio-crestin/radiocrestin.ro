import { beforeEach, describe, expect, it } from "vitest";
import { PLAYBACK_STATE } from "@/models/enum";
import usePlaybackState from "@/store/usePlaybackState";

const { PLAYING, STOPPED } = PLAYBACK_STATE;
const set = usePlaybackState.getState().setPlaybackState;
const stoppedBy = () => usePlaybackState.getState().stoppedBy;

describe("stoppedBy", () => {
  beforeEach(() => set(PLAYING));

  it("is the listener unless the stop says otherwise", () => {
    set(STOPPED);
    expect(stoppedBy()).toBe("listener");
    set(PLAYING);
    set(STOPPED, "error");
    expect(stoppedBy()).toBe("error");
  });

  it("keeps the first of two stops: the audio element's pause event follows the listener's", () => {
    set(STOPPED, "media_controls");
    set(STOPPED, "browser");
    expect(stoppedBy()).toBe("media_controls");
    expect(usePlaybackState.getState().playbackState).toBe(STOPPED);
  });
});
