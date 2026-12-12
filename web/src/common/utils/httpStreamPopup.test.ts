import { describe, expect, it, vi } from "vitest";

vi.mock("@/utils/posthog", () => ({ getUserId: () => "user_1" }));

import { needsOwnWindow, ownWindowStreamUrl } from "@/utils/httpStreamPopup";
import { STREAM_TYPE } from "@/utils/playerStreams";

const rveSatuMare = {
  slug: "rve-satu-mare",
  station_streams: [
    { type: "HLS", stream_url: "https://hls.radiocrestin.ro/hls/rve-satu-mare/index.m3u8" },
    { type: "direct_stream", stream_url: "http://162.244.80.37:7560/;stream.mp3" },
  ],
};

describe("needsOwnWindow", () => {
  it("only a plain-http stream on the https site", () => {
    expect(needsOwnWindow("http://162.244.80.37:7560/;stream.mp3", "https:")).toBe(true);
    expect(needsOwnWindow("https://sp.totalstreaming.net/8125/stream", "https:")).toBe(false);
    expect(needsOwnWindow("http://162.244.80.37:7560/;stream.mp3", "http:")).toBe(false);
  });
});

describe("ownWindowStreamUrl", () => {
  it("is the http stream the station starts with on the https site", () => {
    expect(ownWindowStreamUrl(rveSatuMare, STREAM_TYPE.ORIGINAL, "https:")).toBe(
      "http://162.244.80.37:7560/;stream.mp3",
    );
  });

  it("is null for HLS, an https stream, an http page or no stream", () => {
    expect(ownWindowStreamUrl(rveSatuMare, STREAM_TYPE.HLS, "https:")).toBeNull();
    expect(ownWindowStreamUrl(rveSatuMare, STREAM_TYPE.ORIGINAL, "http:")).toBeNull();
    expect(ownWindowStreamUrl(rveSatuMare, STREAM_TYPE.PROXY, "https:")).toBeNull();
    expect(ownWindowStreamUrl(rveSatuMare, null, "https:")).toBeNull();
    const https = { slug: "a", station_streams: [{ type: "direct_stream", stream_url: "https://x/stream" }] };
    expect(ownWindowStreamUrl(https, STREAM_TYPE.ORIGINAL, "https:")).toBeNull();
  });
});
