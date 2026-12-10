import { describe, expect, it } from "vitest";
import { isBlockedHere, isHlsUrl } from "./streamTest";

describe("the stream test", () => {
  it("plays HLS through hls.js, by the address's path", () => {
    expect(isHlsUrl("https://cdn.example.ro/live/index.m3u8?token=1")).toBe(true);
    expect(isHlsUrl("https://stream.example.ro:8000/live")).toBe(false);
    expect(isHlsUrl("not an address")).toBe(false);
  });

  it("knows an http:// stream can't play on an https:// page", () => {
    expect(isBlockedHere("http://stream.example.ro:8000/live", "https:")).toBe(true);
    expect(isBlockedHere("https://stream.example.ro/live", "https:")).toBe(false);
    expect(isBlockedHere("http://stream.example.ro/live", "http:")).toBe(false);
  });
});
