import { describe, expect, it } from "vitest";
import Hls from "hls.js";
import {
  HLS_ERROR,
  MAX_TRIES,
  STREAM_TYPE,
  TRY_INTERVAL_MS,
  createSoundMeter,
  firstStreamType,
  hlsAnswerIsMaintenance,
  hlsErrorAction,
  nextStreamType,
  streamTypeToPlay,
  waitBeforeNextTry,
  type HlsErrorFacts,
} from "@/utils/playerStreams";

const { HLS, PROXY, ORIGINAL } = STREAM_TYPE;
const ALL = [HLS, PROXY, ORIGINAL];

const MAINTENANCE_JSON = JSON.stringify({
  error: "maintenance",
  message: "Serverele Radio Creștin sunt în mentenanță.",
  errors: [{ extensions: { maintenance: true } }],
});

describe("HLS_ERROR", () => {
  it("matches hls.js's own error types and details", () => {
    expect(HLS_ERROR.NETWORK).toBe(Hls.ErrorTypes.NETWORK_ERROR);
    expect(HLS_ERROR.MEDIA).toBe(Hls.ErrorTypes.MEDIA_ERROR);
    expect(HLS_ERROR.MANIFEST_LOAD_ERROR).toBe(Hls.ErrorDetails.MANIFEST_LOAD_ERROR);
    expect(HLS_ERROR.MANIFEST_LOAD_TIMEOUT).toBe(Hls.ErrorDetails.MANIFEST_LOAD_TIMEOUT);
    expect(HLS_ERROR.MANIFEST_PARSING_ERROR).toBe(Hls.ErrorDetails.MANIFEST_PARSING_ERROR);
    expect(HLS_ERROR.FRAG_PARSING_ERROR).toBe(Hls.ErrorDetails.FRAG_PARSING_ERROR);
  });
});

describe("firstStreamType", () => {
  it("starts from HLS, then the proxy, then the station's own stream", () => {
    expect(firstStreamType(ALL)).toBe(HLS);
    expect(firstStreamType([ORIGINAL, PROXY])).toBe(PROXY);
    expect(firstStreamType([ORIGINAL])).toBe(ORIGINAL);
    expect(firstStreamType([])).toBeNull();
  });

  it("skips HLS while the API is in maintenance", () => {
    expect(firstStreamType(ALL, true)).toBe(PROXY);
    expect(firstStreamType([HLS, ORIGINAL], true)).toBe(ORIGINAL);
  });

  it("still tries HLS when it is the station's only stream", () => {
    expect(firstStreamType([HLS], true)).toBe(HLS);
  });
});

describe("nextStreamType", () => {
  it("cycles through the station's streams in order, wrapping around", () => {
    expect(nextStreamType(ALL, HLS)).toBe(PROXY);
    expect(nextStreamType(ALL, PROXY)).toBe(ORIGINAL);
    expect(nextStreamType(ALL, ORIGINAL)).toBe(HLS);
    expect(nextStreamType([HLS, ORIGINAL], HLS)).toBe(ORIGINAL);
    expect(nextStreamType([HLS, ORIGINAL], ORIGINAL)).toBe(HLS);
  });

  it("retries the only stream", () => {
    expect(nextStreamType([ORIGINAL], ORIGINAL)).toBe(ORIGINAL);
    expect(nextStreamType([HLS], HLS)).toBe(HLS);
  });

  it("never comes back to HLS while the API is in maintenance", () => {
    expect(nextStreamType(ALL, HLS, true)).toBe(PROXY);
    expect(nextStreamType(ALL, PROXY, true)).toBe(ORIGINAL);
    expect(nextStreamType(ALL, ORIGINAL, true)).toBe(PROXY);
    expect(nextStreamType([HLS, ORIGINAL], ORIGINAL, true)).toBe(ORIGINAL);
  });

  it("starts from the first stream when there is no current one, null when there is none", () => {
    expect(nextStreamType([PROXY, ORIGINAL], null)).toBe(PROXY);
    expect(nextStreamType([], HLS)).toBeNull();
  });
});

describe("streamTypeToPlay", () => {
  it("plays the picked stream again after a pause", () => {
    expect(streamTypeToPlay(ALL, { type: ORIGINAL, maintenance: false }, false)).toBe(ORIGINAL);
  });

  it("starts from the best stream after the player gave up", () => {
    expect(streamTypeToPlay(ALL, { type: ORIGINAL, maintenance: false, gaveUp: true }, false)).toBe(HLS);
    expect(streamTypeToPlay(ALL, { type: ORIGINAL, maintenance: true, gaveUp: true }, true)).toBe(PROXY);
    expect(streamTypeToPlay([ORIGINAL], { type: ORIGINAL, maintenance: false, gaveUp: true }, false)).toBe(ORIGINAL);
  });

  it("starts from the best stream once maintenance began or ended", () => {
    expect(streamTypeToPlay(ALL, { type: HLS, maintenance: false }, true)).toBe(PROXY);
    expect(streamTypeToPlay(ALL, { type: ORIGINAL, maintenance: true }, false)).toBe(HLS);
  });

  it("starts from the best stream when none was picked", () => {
    expect(streamTypeToPlay(ALL, null, false)).toBe(HLS);
    expect(streamTypeToPlay([], null, false)).toBeNull();
  });
});

describe("waitBeforeNextTry", () => {
  it("spreads the tries when the servers refuse at once, all of them within 5 s", () => {
    expect(waitBeforeNextTry(0)).toBe(TRY_INTERVAL_MS);
    expect(waitBeforeNextTry(100)).toBe(TRY_INTERVAL_MS - 100);
    expect((MAX_TRIES - 1) * TRY_INTERVAL_MS).toBeLessThan(5000);
  });

  it("does not wait after a slow try or a stream that played", () => {
    expect(waitBeforeNextTry(3000)).toBe(0);
    expect(waitBeforeNextTry(3_600_000)).toBe(0);
  });
});

describe("createSoundMeter", () => {
  it("counts the seconds the playhead moves", () => {
    const meter = createSoundMeter();
    expect(meter.move(0, 1000)).toBe(0);
    expect(meter.move(0.25, 1250)).toBeCloseTo(0.25);
    expect(meter.move(10, 11_000)).toBeCloseTo(10);
  });

  it("does not take a jump or a stall for sound", () => {
    const meter = createSoundMeter();
    meter.move(0, 0);
    expect(meter.move(1700, 250)).toBeCloseTo(0.25); // hls.js seeks to its start position
    expect(meter.move(1700, 20_250)).toBeCloseTo(0.25); // stalled for 20 s
    expect(meter.move(0, 20_500)).toBeCloseTo(0.25); // another stream loads
  });

  it("starts again after a failure, so short bursts of sound never add up", () => {
    const meter = createSoundMeter();
    for (let failure = 0; failure < 10; failure++) {
      meter.move(0, 0);
      expect(meter.move(5, 5000)).toBe(5);
      meter.restart();
    }
  });
});

describe("hlsErrorAction", () => {
  // A fatal 404 on the playlist before anything played: the maintenance case
  const manifest404: HlsErrorFacts = {
    type: HLS_ERROR.NETWORK,
    details: HLS_ERROR.MANIFEST_LOAD_ERROR,
    fatal: true,
    httpStatus: 404,
    manifestParsed: false,
    startVariant: false,
    maintenance: false,
    recoveries: 0,
    bufferedAhead: 0,
  };
  const playing: HlsErrorFacts = { ...manifest404, manifestParsed: true, bufferedAhead: 90 };

  it("goes to the next stream at once when the playlist 404s with the maintenance JSON", () => {
    expect(hlsErrorAction({ ...manifest404, startVariant: true, maintenance: true })).toBe("next-stream");
    expect(hlsErrorAction({ ...manifest404, maintenance: true })).toBe("next-stream");
  });

  it("loads index.m3u8 when only the 2-minute start variant is missing", () => {
    expect(hlsErrorAction({ ...manifest404, startVariant: true })).toBe("load-live-playlist");
  });

  it("goes to the next stream when index.m3u8 404s too (the case that used to wait 15 s)", () => {
    expect(hlsErrorAction(manifest404)).toBe("next-stream");
  });

  it("goes to the next stream at once for any other failure to load the playlist", () => {
    for (const httpStatus of [400, 401, 403, 410, 451, 500, 503]) {
      expect(hlsErrorAction({ ...manifest404, httpStatus, startVariant: true })).toBe("next-stream");
    }
    expect(hlsErrorAction({ ...manifest404, details: HLS_ERROR.MANIFEST_LOAD_TIMEOUT, httpStatus: undefined })).toBe(
      "next-stream",
    );
    expect(hlsErrorAction({ ...manifest404, details: HLS_ERROR.MANIFEST_PARSING_ERROR, httpStatus: 200 })).toBe(
      "next-stream",
    );
  });

  it("also leaves a playing stream at once when its origin answers with the maintenance JSON", () => {
    expect(hlsErrorAction({ ...playing, details: "levelLoadError", fatal: false, maintenance: true })).toBe("next-stream");
    expect(hlsErrorAction({ ...playing, details: "fragLoadError", fatal: false, maintenance: true })).toBe("next-stream");
  });

  it("keeps today's in-place recovery for segment 404s during playback (transcoder restarts)", () => {
    const frag404 = { ...playing, details: "fragLoadError" };
    expect(hlsErrorAction(frag404)).toBe("recover-network"); // 90 s buffered: free
    expect(hlsErrorAction({ ...frag404, bufferedAhead: 5, recoveries: 2 })).toBe("recover-network");
    expect(hlsErrorAction({ ...frag404, bufferedAhead: 5, recoveries: 3 })).toBe("next-stream");
    expect(hlsErrorAction({ ...frag404, httpStatus: 403 })).toBe("next-stream");
    expect(hlsErrorAction({ ...frag404, httpStatus: 410 })).toBe("next-stream");
  });

  it("leaves non-fatal errors to hls.js", () => {
    expect(hlsErrorAction({ ...playing, details: "fragLoadError", fatal: false })).toBe("ignore");
    expect(hlsErrorAction({ ...manifest404, fatal: false })).toBe("ignore");
  });

  it("keeps today's media-error handling", () => {
    const media = { ...playing, type: HLS_ERROR.MEDIA, details: "bufferStalledError", httpStatus: undefined };
    expect(hlsErrorAction(media)).toBe("recover-media");
    expect(hlsErrorAction({ ...media, recoveries: 3 })).toBe("next-stream");
    expect(hlsErrorAction({ ...media, details: HLS_ERROR.FRAG_PARSING_ERROR })).toBe("next-stream");
    // A media error never reads as maintenance: only a network answer has a body
    expect(hlsErrorAction({ ...media, maintenance: true })).toBe("recover-media");
  });
});

describe("hlsAnswerIsMaintenance", () => {
  const encode = (text: string) => new TextEncoder().encode(text).buffer as ArrayBuffer;

  it("reads a playlist request's text", () => {
    expect(hlsAnswerIsMaintenance({ responseType: "text", responseText: MAINTENANCE_JSON })).toBe(true);
    expect(hlsAnswerIsMaintenance({ responseType: "", responseText: MAINTENANCE_JSON })).toBe(true);
    expect(hlsAnswerIsMaintenance({ responseType: "text", responseText: "<html>404</html>" })).toBe(false);
  });

  it("reads a segment request's ArrayBuffer", () => {
    expect(hlsAnswerIsMaintenance({ responseType: "arraybuffer", response: encode(MAINTENANCE_JSON) })).toBe(true);
    expect(hlsAnswerIsMaintenance({ responseType: "arraybuffer", response: encode("not found") })).toBe(false);
  });

  it("is false without a readable body", () => {
    expect(hlsAnswerIsMaintenance(null)).toBe(false);
    expect(hlsAnswerIsMaintenance(undefined)).toBe(false);
    expect(hlsAnswerIsMaintenance({ responseType: "json", response: {} })).toBe(false);
    const throwing = {
      responseType: "text",
      get responseText(): string {
        throw new DOMException("not readable", "InvalidStateError");
      },
    };
    expect(hlsAnswerIsMaintenance(throwing)).toBe(false);
  });
});
