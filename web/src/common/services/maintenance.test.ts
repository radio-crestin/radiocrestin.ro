import { describe, expect, it, vi } from "vitest";
import {
  maintenanceFromBody,
  maintenanceFromResponse,
  maintenanceFromText,
  maintenanceNotice,
  onMaintenance,
  reportMaintenance,
} from "@/services/maintenance";

const RO = "Serverele Radio Creștin sunt în mentenanță. Posturile vor reveni în curând — îți mulțumim pentru răbdare.";
const EN = "Radio Crestin's servers are under maintenance. The stations will be back shortly — thank you for your patience.";

// What Cloudflare answers, byte for byte, on every GET while the API is in maintenance
const CLOUDFLARE_BODY = JSON.stringify({
  error: "maintenance",
  message: RO,
  messages: { ro: RO, en: EN },
  retry_after_seconds: 300,
  until: null,
  data: null,
  errors: [
    {
      message: RO,
      extensions: { code: "SERVICE_UNAVAILABLE", maintenance: true, retry_after_seconds: 300, until: null },
    },
  ],
  "data-maintenance-page": true,
});

const response = (status: number, body: string): Response =>
  new Response(body, { status, headers: { "Content-Type": "application/json; charset=utf-8" } });

describe("maintenanceFromBody / maintenanceFromText", () => {
  it("reads Cloudflare's maintenance answer", () => {
    expect(maintenanceFromText(CLOUDFLARE_BODY)).toEqual({
      message: RO,
      messages: { ro: RO, en: EN },
      retryAfterSeconds: 300,
      until: null,
    });
  });

  it('accepts a GraphQL-style body: only errors[].extensions.maintenance === true', () => {
    const body = { data: null, errors: [{ message: "x", extensions: { maintenance: true } }] };
    expect(maintenanceFromBody(body)).toEqual({ message: "", messages: {}, retryAfterSeconds: null, until: null });
  });

  it("keeps until when the API knows it", () => {
    expect(maintenanceFromBody({ error: "maintenance", until: "2026-12-12T18:00:00Z" })?.until).toBe(
      "2026-12-12T18:00:00Z",
    );
  });

  it("is null for any other body: ordinary errors, real data, HTML, junk", () => {
    for (const body of [
      '{"error":"not_found"}',
      '{"errors":[{"message":"x","extensions":{"maintenance":false}}]}',
      '{"errors":[{"message":"maintenance"}]}',
      '{"data":{"stations":[{"slug":"maintenance"}]}}',
      "<html>503 Service Temporarily Unavailable</html>",
      "maintenance",
      "",
    ]) {
      expect(maintenanceFromText(body)).toBeNull();
    }
    expect(maintenanceFromText(null)).toBeNull();
    expect(maintenanceFromBody(null)).toBeNull();
    expect(maintenanceFromBody(["maintenance"])).toBeNull();
  });
});

describe("maintenanceFromResponse", () => {
  it("reads the 404 Cloudflare serves, and leaves the body readable", async () => {
    const answer = response(404, CLOUDFLARE_BODY);
    expect((await maintenanceFromResponse(answer))?.message).toBe(RO);
    expect(await answer.text()).toBe(CLOUDFLARE_BODY);
  });

  it("never takes a 5xx, a timeout page or another 404 for maintenance", async () => {
    expect(await maintenanceFromResponse(response(503, "<html>503</html>"))).toBeNull();
    expect(await maintenanceFromResponse(response(502, ""))).toBeNull();
    expect(await maintenanceFromResponse(response(404, '{"detail":"Not found."}'))).toBeNull();
  });

  it("ignores successful answers", async () => {
    expect(await maintenanceFromResponse(response(200, CLOUDFLARE_BODY))).toBeNull();
  });

  it("is null when the body can't be read", async () => {
    const broken = { ok: false, status: 404, text: () => Promise.reject(new TypeError("aborted")) };
    expect(await maintenanceFromResponse(broken as unknown as Response)).toBeNull();
  });
});

describe("maintenanceNotice", () => {
  const info = maintenanceFromText(CLOUDFLARE_BODY);

  it("shows the API's text in the page's language", () => {
    expect(maintenanceNotice(info, "ro")).toBe(RO);
    expect(maintenanceNotice(info, "en")).toBe(EN);
  });

  it("falls back to the API's main message, then to the built-in text", () => {
    expect(maintenanceNotice({ ...info!, messages: {} }, "en")).toBe(RO);
    expect(maintenanceNotice({ message: "", messages: {}, retryAfterSeconds: null, until: null }, "en")).toBe(EN);
    expect(maintenanceNotice(null)).toBe(RO);
    expect(maintenanceNotice(null, "de")).toBe(RO);
  });
});

describe("onMaintenance", () => {
  it("tells every listener until it unsubscribes", () => {
    const listener = vi.fn();
    const stop = onMaintenance(listener);
    const info = maintenanceFromText(CLOUDFLARE_BODY)!;
    reportMaintenance(info);
    expect(listener).toHaveBeenCalledWith(info);
    stop();
    reportMaintenance(info);
    expect(listener).toHaveBeenCalledTimes(1);
  });
});
