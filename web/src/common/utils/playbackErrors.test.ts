import { beforeEach, describe, expect, it, vi } from "vitest";

const { captureException } = vi.hoisted(() => ({ captureException: vi.fn() }));
vi.mock("@/utils/posthog", () => ({ captureException }));

describe("reportPlaybackError", () => {
  let reportPlaybackError: typeof import("@/utils/playbackErrors").reportPlaybackError;

  beforeEach(async () => {
    captureException.mockClear();
    vi.resetModules(); // a new page load
    ({ reportPlaybackError } = await import("@/utils/playbackErrors"));
  });

  it("reports the same error once, however often it happens", () => {
    for (let i = 0; i < 50; i++) reportPlaybackError(new Error("Audio error - station: Radio Gosen, code: 4"));
    expect(captureException).toHaveBeenCalledTimes(1);
  });

  it("reports another error, another station and another context", () => {
    reportPlaybackError(new Error("Audio error - station: Radio Gosen, code: 4"));
    reportPlaybackError(new Error("Audio error - station: Radio Gosen, code: 2"));
    reportPlaybackError(new Error("Audio error - station: Aripi Spre Cer, code: 4"));
    const failed = new Error("Failed to load");
    reportPlaybackError(failed, "Stream error [direct_stream] - station: Radio Gosen");
    reportPlaybackError(failed, "Stream error [proxied_stream] - station: Radio Gosen");
    expect(captureException).toHaveBeenCalledTimes(5);
    expect(captureException).toHaveBeenLastCalledWith(failed, "Stream error [proxied_stream] - station: Radio Gosen");
  });
});
