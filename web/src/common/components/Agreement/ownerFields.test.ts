import { describe, expect, it } from "vitest";
import type { AgreementPage, AgreementStation } from "@/services/agreement";
import {
  afterRemoving,
  cardOf,
  fieldByName,
  fromOwnerServerErrors,
  initialArtwork,
  isOwnerPage,
  ownerAnswerFields,
  ownerAnswerFiles,
  ownerContactPlaceholders,
  ownerFieldOrder,
  ownerInitialValues,
  scoped,
  validateOwnerAgreement,
  withoutNewStation,
  type OwnerFormShape,
} from "./ownerFields";

const station = (id: number, values: Record<string, string> = {}, pending = false, remove = false): AgreementStation => ({
  id,
  slug: `radio-${id}`,
  title: `Radio ${id}`,
  thumbnail_url: `https://cdn.example/${id}.png`,
  artwork: { pending },
  values: {
    name: `Radio ${id}`,
    website: `https://radio${id}.ro`,
    facebook: "",
    stream_url: `https://stream.radio${id}.ro/live`,
    public_email: "",
    phone: "",
    whatsapp: "",
    ...values,
  },
  remove,
});

const page = (stations: AgreementStation[] | undefined, overrides: Partial<AgreementPage> = {}): AgreementPage => ({
  kind: "station",
  status: "opened",
  subject: { title: "Radio 12", thumbnail_url: "" },
  values: { name: "Radio 12", country: "România", owner_type: "", legal_name: "", representative_name: "" },
  answer: null,
  consents: [
    { key: "rights", text: "…" },
    { key: "terms", text: "…" },
  ],
  terms: { version: "2026-12-09", url: "", privacy_url: "", operator: "", contact_email: "" },
  owner: { name: "Asociația Speranța", values: { public_email: "contact@speranta.ro", phone: "0264 123 456", whatsapp: "0264 123 456" } },
  stations,
  max_new_stations: 5,
  ...overrides,
});

const CONSENTS = ["rights", "terms"];
const ALL_TICKED = new Set(CONSENTS);

const shape = (stationIds: number[], newCount = 0, extra: Partial<OwnerFormShape> = {}): OwnerFormShape => ({
  stationIds,
  newCount,
  ticked: ALL_TICKED,
  consentKeys: CONSENTS,
  ...extra,
});

const legal = {
  decision: "accept",
  owner_type: "organization",
  legal_name: "Asociația Speranța",
  tax_id: "RO123",
  address: "Str. Florilor 1",
  country: "România",
  representative_name: "Ion Popescu",
  representative_role: "Președinte",
  representative_email: "ion@example.com",
};

const twoStations = page([station(12), station(13, { phone: "0712 345 678" })]);
const startValues = (p: AgreementPage, overrides: Record<string, string> = {}) => ({
  ...ownerInitialValues(p),
  ...legal,
  ...overrides,
});

describe("isOwnerPage", () => {
  it("is the new format only for a station agreement that sends its stations", () => {
    expect(isOwnerPage(twoStations)).toBe(true);
    expect(isOwnerPage(page([]))).toBe(true);
    // An older API (no `stations`) keeps the single station's form; a producer has no owner page.
    expect(isOwnerPage(page(undefined))).toBe(false);
    expect(isOwnerPage(page([station(1)], { kind: "producer" }))).toBe(false);
  });
});

describe("ownerInitialValues", () => {
  it("prefixes the owner's contacts and each station's details, and ticks what was already the same", () => {
    const values = ownerInitialValues(twoStations);
    expect(scoped(values, "owner-")).toEqual({
      public_email: "contact@speranta.ro",
      phone: "0264 123 456",
      whatsapp: "0264 123 456",
      whatsapp_same: "1",
    });
    expect(values["station-12-name"]).toBe("Radio 12");
    expect(values["station-12-stream_url"]).toBe("https://stream.radio12.ro/live");
    expect(values.decision).toBe("accept");
  });

  it("starts a station removed when the last answer asked to take it out", () => {
    const values = ownerInitialValues(page([station(12), station(13, {}, false, true)]));
    expect(values["station-12-remove"]).toBe("");
    expect(values["station-13-remove"]).toBe("1");
  });

  it("starts the titular's country from the API's, Romania when it sends none", () => {
    expect(ownerInitialValues(twoStations).country).toBe("România");
    const abroad = page([station(12)], { values: { name: "Radio 12", country: "Austria" } });
    expect(ownerInitialValues(abroad).country).toBe("Austria");
    expect(ownerInitialValues(page([station(12)], { values: { name: "Radio 12" } })).country).toBe("România");
  });

  it("starts from the last decision and keeps a pending logo chosen", () => {
    const declined = page([station(12, {}, true), station(13)], { answer: { decision: "decline", at: "2026-12-10T10:00:00Z" } });
    expect(ownerInitialValues(declined).decision).toBe("decline");
    expect(initialArtwork(declined)).toEqual({ 12: { kind: "pending" }, 13: { kind: "current" } });
  });
});

describe("validateOwnerAgreement", () => {
  it("accepts a complete answer", () => {
    expect(validateOwnerAgreement(startValues(twoStations), shape([12, 13]))).toEqual({});
  });

  it("asks every station for its name and a stream address, under the API's names", () => {
    const values = startValues(twoStations, { "station-13-name": " ", "station-12-stream_url": "rtmp://x.ro/live" });
    expect(validateOwnerAgreement(values, shape([12, 13]))).toEqual({
      "station-12-stream_url": { code: "invalid_url" },
      "station-13-name": { code: "required" },
    });
  });

  it("always checks a station's own contacts, and nothing of a station to take out", () => {
    const values = startValues(twoStations, { "station-12-phone": "call me", "station-12-public_email": "x@" });
    expect(validateOwnerAgreement(values, shape([12, 13]))).toEqual({
      "station-12-public_email": { code: "invalid_email" },
      "station-12-phone": { code: "invalid_phone" },
    });
    const removed = { ...values, "station-12-remove": "1", "station-12-name": "", "station-12-stream_url": "" };
    expect(validateOwnerAgreement(removed, shape([12, 13]))).toEqual({});
  });

  it("checks the owner's contacts; its WhatsApp on the phone is checked as the phone", () => {
    const bad = startValues(twoStations, { "owner-phone": "12", "owner-whatsapp": "x", "owner-whatsapp_same": "" });
    expect(validateOwnerAgreement(bad, shape([12, 13]))).toEqual({
      "owner-phone": { code: "invalid_phone" },
      "owner-whatsapp": { code: "invalid_phone" },
    });
    const same = { ...bad, "owner-phone": "0264 123 456", "owner-whatsapp_same": "1" };
    expect(validateOwnerAgreement(same, shape([12, 13]))).toEqual({});
  });

  it("checks a station to add as the contact form does", () => {
    const values = startValues(twoStations, { "new-0-station_name": "Radio Nou", "new-1-denomination": "other" });
    expect(validateOwnerAgreement(values, shape([12, 13], 2))).toEqual({
      "new-0-denomination": { code: "required" },
      "new-0-listen_url": { code: "need_website_or_listen_url" },
      "new-1-station_name": { code: "required" },
      "new-1-denomination_other": { code: "required" },
      "new-1-listen_url": { code: "need_website_or_listen_url" },
    });
    const complete = { ...values, "new-0-denomination": "baptist", "new-0-website": "radionou.ro" };
    expect(validateOwnerAgreement(complete, shape([12, 13], 1))).toEqual({});
  });

  it("asks for every confirmation, and a removal only for the representative", () => {
    const missing = validateOwnerAgreement(startValues(twoStations), shape([12, 13], 0, { ticked: new Set(["rights"]) }));
    expect(missing).toEqual({ consent_terms: { code: "consent_required" } });
    const decline = { decision: "decline", representative_name: "Ion", representative_email: "", "station-12-name": "" };
    expect(validateOwnerAgreement(decline, shape([12, 13], 1, { ticked: new Set() }))).toEqual({
      representative_email: { code: "required" },
    });
  });
});

describe("ownerAnswerFields", () => {
  it("sends the stations, the owner's contacts and each station's details by the API's names", () => {
    const values = startValues(twoStations, {
      "station-12-facebook": "facebook.com/radio12",
      "station-13-whatsapp": " 0700 000 000 ",
    });
    const fields = ownerAnswerFields(values, shape([12, 13]));
    expect(fields).toMatchObject({
      decision: "accept",
      stations: "12,13",
      legal_name: "Asociația Speranța",
      country: "România",
      "owner-public_email": "contact@speranta.ro",
      "owner-whatsapp": "0264 123 456",
      "station-12-name": "Radio 12",
      "station-12-facebook": "https://facebook.com/radio12",
      "station-12-stream_url": "https://stream.radio12.ro/live",
      // Empty: the station uses the owner's contacts; filled: its own.
      "station-12-public_email": "",
      "station-12-phone": "",
      "station-13-phone": "0712 345 678",
      "station-13-whatsapp": "0700 000 000",
    });
    expect(Object.keys(fields).some((name) => name.includes("whatsapp_same") || name.endsWith("-remove"))).toBe(false);
  });

  it("sends the titular's country as typed, and its rights and licences", () => {
    const values = startValues(twoStations, { country: " Austria ", rights_info: "UCMR-ADA nr. 1" });
    const fields = ownerAnswerFields(values, shape([12, 13]));
    expect(fields.country).toBe("Austria");
    expect(fields.rights_info).toBe("UCMR-ADA nr. 1");
    expect(validateOwnerAgreement({ ...values, country: "" }, shape([12, 13]))).toEqual({ country: { code: "required" } });
  });

  it("sends only remove=1 for a station to take out, and keeps it in the stations", () => {
    const values = startValues(twoStations, { "station-13-remove": "1", "station-13-name": "" });
    const fields = ownerAnswerFields(values, shape([12, 13]));
    expect(fields.stations).toBe("12,13");
    expect(fields["station-13-remove"]).toBe("1");
    expect(Object.keys(fields).filter((name) => name.startsWith("station-13-"))).toEqual(["station-13-remove"]);
    expect(fields["station-12-name"]).toBe("Radio 12");
  });

  it("sends the stations to add with the shown fields only", () => {
    const values = startValues(twoStations, {
      "new-0-station_name": " Radio Nou ",
      "new-0-website": "radionou.ro",
      "new-0-denomination": "baptist",
      "new-0-denomination_other": "hidden",
    });
    const fields = ownerAnswerFields(values, shape([12, 13], 1));
    expect(fields["new-0-station_name"]).toBe("Radio Nou");
    expect(fields["new-0-website"]).toBe("https://radionou.ro");
    expect(fields).not.toHaveProperty("new-0-denomination_other");
    expect(fields).not.toHaveProperty("new-0-logo");
  });

  it("sends a removal with the representative and the stations, nothing of theirs", () => {
    const values = startValues(twoStations, { decision: "decline", decline_reason: "Închidem." });
    const fields = ownerAnswerFields(values, shape([12, 13]));
    expect(fields).toEqual({
      decision: "decline",
      stations: "12,13",
      representative_name: "Ion Popescu",
      representative_role: "Președinte",
      representative_email: "ion@example.com",
      representative_phone: "",
      decline_reason: "Închidem.",
    });
  });
});

describe("ownerAnswerFiles", () => {
  it("sends each station's new logo, keeps a pending one, and a new station's logo", () => {
    const logo = new Blob(["png"]);
    const framed = new Blob(["png 2"]);
    const { fields, files } = ownerAnswerFiles(
      {},
      { 12: { kind: "new", logo, preview: "blob:1", source: "blob:0" }, 13: { kind: "pending" } },
      { "new-0-logo": framed },
      { stationIds: [12, 13], newCount: 1 },
    );
    expect(fields).toEqual({ "station-13-artwork_keep": "1" });
    expect(files).toEqual([
      { name: "station-12-artwork", file: logo, filename: "sigla.png" },
      { name: "new-0-logo", file: framed, filename: "sigla.png" },
    ]);
  });

  it("sends nothing of a station to take out", () => {
    const logo = new Blob(["png"]);
    const { fields, files } = ownerAnswerFiles(
      { "station-12-remove": "1" },
      { 12: { kind: "new", logo, preview: "blob:1", source: "blob:0" } },
      {},
      { stationIds: [12], newCount: 0 },
    );
    expect(fields).toEqual({});
    expect(files).toEqual([]);
  });
});

describe("the API's errors", () => {
  it("land on the right card and field, with the limits", () => {
    const errors = fromOwnerServerErrors({
      "station-12-stream_url": "invalid_url",
      "new-0-station_name": "too_long",
      "owner-phone": "invalid_phone",
      legal_name: "too_long",
      consent_rights: "required",
      consents: "required",
    });
    expect(errors).toEqual({
      "station-12-stream_url": { code: "invalid_url" },
      "new-0-station_name": { code: "too_long", params: { max: 120 } },
      "owner-phone": { code: "invalid_phone" },
      legal_name: { code: "too_long", params: { max: 200 } },
      consent_rights: { code: "consent_required" },
    });
    expect(cardOf("station-12-stream_url")).toBe("station-12");
    expect(cardOf("new-0-logo")).toBe("new-0");
    expect(cardOf("owner-phone")).toBeNull();
    expect(fieldByName("station-12-whatsapp")?.type).toBe("tel");
  });

  it("are focused in the page's order", () => {
    const order = ownerFieldOrder({ stationIds: [12, 13], newCount: 1, consentKeys: CONSENTS });
    const at = (name: string) => order.indexOf(name);
    expect(at("legal_name")).toBeLessThan(at("owner-phone"));
    expect(at("owner-phone")).toBeLessThan(at("station-12-name"));
    expect(at("station-12-name")).toBeLessThan(at("station-12-artwork"));
    expect(at("station-12-artwork")).toBeLessThan(at("station-12-stream_url"));
    expect(at("station-12-whatsapp")).toBeLessThan(at("station-13-name"));
    expect(at("station-13-name")).toBeLessThan(at("new-0-station_name"));
    expect(at("new-0-note")).toBeLessThan(at("representative_name"));
    expect(at("representative_email")).toBeLessThan(at("consent_rights"));
  });
});

describe("removing a station to add", () => {
  it("moves the ones after it up and forgets its own answers", () => {
    const values = { "new-0-station_name": "A", "new-1-station_name": "B", "new-2-station_name": "C", legal_name: "X" };
    expect(withoutNewStation(values, 1)).toEqual({ "new-0-station_name": "A", "new-1-station_name": "C", legal_name: "X" });
    expect(afterRemoving("new-1-logo", 1)).toBeNull();
    expect(afterRemoving("new-0-logo", 1)).toBe("new-0-logo");
    expect(afterRemoving("station-12-name", 0)).toBe("station-12-name");
  });
});

describe("ownerContactPlaceholders", () => {
  it("are the owner's contacts as typed now; WhatsApp on its phone shows the phone", () => {
    const values = { "owner-public_email": " contact@speranta.ro ", "owner-phone": "0264 123 456", "owner-whatsapp": "" };
    expect(ownerContactPlaceholders(values)).toEqual({
      public_email: "contact@speranta.ro",
      phone: "0264 123 456",
      whatsapp: "",
    });
    expect(ownerContactPlaceholders({ ...values, "owner-whatsapp_same": "1" }).whatsapp).toBe("0264 123 456");
  });
});
