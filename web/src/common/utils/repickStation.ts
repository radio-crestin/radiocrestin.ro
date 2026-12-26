import { PLAYBACK_STATE } from "@/models/enum";
import usePlaybackState from "@/store/usePlaybackState";

/**
 * Call from the click that picks a station. Another station starts by itself,
 * from the player's station change; the one already selected changes nothing
 * there, so when it is stopped, its card has to start it. One that plays or
 * connects is left alone: a card never stops the radio.
 */
export const playIfPickedAgain = (pickedSlug: string, selectedSlug?: string) => {
  if (pickedSlug !== selectedSlug) return;
  const { playbackState, setPlaybackState } = usePlaybackState.getState();
  if (playbackState === PLAYBACK_STATE.STOPPED) setPlaybackState(PLAYBACK_STATE.STARTED);
};

/** The station's address, once: picking it again adds no second Back step. */
export const pushStationUrl = (slug: string) => {
  const path = `/${slug}/`;
  if (window.location.pathname !== path) window.history.pushState(null, "", path);
};
