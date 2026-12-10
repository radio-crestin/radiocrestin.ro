import { describe, expect, it } from "vitest";
import {
  allFields,
  codeFromLocation,
  isFacebookPage,
  isPhone,
  isShown,
  newSessionId,
  touchedErrors,
  validateAgreement,
  type Kind,
} from "./fields";

const CONSENTS = ["rights", "terms"];
const ALL_TICKED = new Set(CONSENTS);

const accept = (overrides: Record<string, string> = {}) => ({
  decision: "accept",
  name: "Radio Speranța",
  stream_url: "https://stream.radiosperanta.ro/live",
  owner_type: "organization",
  legal_name: "Asociația Speranța",
  tax_id: "RO123",
  address: "Str. Florilor 1",
  country: "România",
  representative_name: "Ion Popescu",
  representative_role: "Președinte",
  representative_email: "ion@example.com",
  ...overrides,
});

const field = (kind: Kind, name: string) => allFields(kind).find((f) => f.name === name)!;

describe("validateAgreement", () => {
  it("accepts a complete answer", () => {
    expect(validateAgreement("station", accept(), ALL_TICKED, CONSENTS)).toEqual({});
  });

  it("asks a station for one stream address, a web address, and checks the public email", () => {
    const missing = validateAgreement("station", accept({ stream_url: "" }), ALL_TICKED, CONSENTS);
    expect(missing).toEqual({ stream_url: { code: "required" } });
    const wrong = validateAgreement(
      "station",
      accept({ stream_url: "rtmp://stream.radiosperanta.ro/live", public_email: "contact@" }),
      ALL_TICKED,
      CONSENTS,
    );
    expect(wrong).toEqual({ stream_url: { code: "invalid_url" }, public_email: { code: "invalid_email" } });
    expect(allFields("producer").map((f) => f.name)).not.toContain("stream_url");
  });

  it("checks a station's public phones and Facebook page; WhatsApp on the phone is checked as the phone", () => {
    const bad = accept({ phone: "call me", whatsapp: "12", facebook: "example.com/radio" });
    expect(validateAgreement("station", bad, ALL_TICKED, CONSENTS)).toEqual({
      phone: { code: "invalid_phone" },
      whatsapp: { code: "invalid_phone" },
      facebook: { code: "invalid_facebook" },
    });
    const same = accept({ phone: "0264 123 456", whatsapp: "12", whatsapp_same: "1", facebook: "fb.com/rs" });
    expect(validateAgreement("station", same, ALL_TICKED, CONSENTS)).toEqual({});
  });

  it("before the first save, shows only the errors of fields the user has left", () => {
    const errors = validateAgreement("station", accept({ stream_url: "", public_email: "x" }), ALL_TICKED, CONSENTS);
    expect(touchedErrors(errors, new Set(["public_email"]))).toEqual({ public_email: { code: "invalid_email" } });
    expect(touchedErrors(errors, new Set())).toEqual({});
  });

  it("asks for every confirmation", () => {
    const errors = validateAgreement("station", accept(), new Set(["rights"]), CONSENTS);
    expect(Object.keys(errors)).toEqual(["consent_terms"]);
  });

  it("needs no typed signature", () => {
    expect(allFields("station").map((f) => f.name)).not.toContain("signature");
  });

  it("asks a company for its tax id and role, an individual for neither", () => {
    const company = validateAgreement("station", accept({ tax_id: "", representative_role: "" }), ALL_TICKED, CONSENTS);
    expect(Object.keys(company).sort()).toEqual(["representative_role", "tax_id"]);
    const person = accept({ owner_type: "individual", tax_id: "", representative_role: "" });
    expect(validateAgreement("station", person, ALL_TICKED, CONSENTS)).toEqual({});
  });

  it("checks emails, links and lengths", () => {
    const errors = validateAgreement(
      "station",
      accept({ representative_email: "nope", website: "http://", legal_name: "x".repeat(201) }),
      ALL_TICKED,
      CONSENTS,
    );
    expect(errors.representative_email?.code).toBe("invalid_email");
    expect(errors.website?.code).toBe("invalid_url");
    expect(errors.legal_name?.code).toBe("too_long");
  });

  it("asks a removal only for a name and an email, without confirmations", () => {
    const decline = { decision: "decline", representative_name: "Ion", representative_email: "" };
    expect(validateAgreement("station", decline, new Set(), CONSENTS)).toEqual({
      representative_email: { code: "required" },
    });
  });

  it("asks a producer where its songs are; a station has no such field", () => {
    expect(validateAgreement("producer", accept(), ALL_TICKED, CONSENTS)).toEqual({ catalogue: { code: "required" } });
    expect(validateAgreement("producer", accept({ catalogue: "https://youtube.com/@cor" }), ALL_TICKED, CONSENTS)).toEqual({});
    expect(allFields("station").map((f) => f.name)).not.toContain("catalogue");
    expect(allFields("producer").map((f) => f.name)).not.toContain("stream_url");
  });
});

describe("isShown", () => {
  it("hides the details when asking for removal", () => {
    const decline = { decision: "decline" };
    expect(isShown("station", field("station", "legal_name"), decline)).toBe(false);
    expect(isShown("station", field("station", "stream_url"), decline)).toBe(false);
    expect(isShown("station", field("station", "decline_reason"), decline)).toBe(true);
    expect(isShown("station", field("station", "representative_email"), decline)).toBe(true);
  });

  it("shows the tax id only to an organization", () => {
    expect(isShown("station", field("station", "tax_id"), accept())).toBe(true);
    expect(isShown("station", field("station", "tax_id"), accept({ owner_type: "individual" }))).toBe(false);
  });
});

describe("the titular", () => {
  it("is most often an organization: its type is first", () => {
    expect(field("station", "owner_type").options).toEqual(["organization", "individual", "company"]);
  });

  it("gives its country, and may give its rights and licences, last in its card", () => {
    const owner = (kind: Kind) => allFields(kind).map((f) => f.name);
    expect(owner("station").slice(owner("station").indexOf("address"), owner("station").indexOf("representative_name")))
      .toEqual(["address", "country", "rights_info"]);
    expect(validateAgreement("station", accept({ country: " " }), ALL_TICKED, CONSENTS)).toEqual({
      country: { code: "required" },
    });
    expect(validateAgreement("producer", accept({ catalogue: "x", rights_info: "" }), ALL_TICKED, CONSENTS)).toEqual({});
  });
});

describe("codeFromLocation", () => {
  it("reads the code after the slug, for a station and a producer", () => {
    expect(codeFromLocation("/actualizare-radio/radio-speranta/4stds8bfef/", "")).toBe("4stds8bfef");
    expect(codeFromLocation("/actualizare-radio/radio-speranta/4stds8bfef", "")).toBe("4stds8bfef");
    expect(codeFromLocation("/actualizare-producator/grupul-speranta/4stds8bfef/", "")).toBe("4stds8bfef");
  });

  it("falls back to ?cod= and refuses anything else", () => {
    expect(codeFromLocation("/actualizare-radio/", "?cod=4stds8bfef")).toBe("4stds8bfef");
    expect(codeFromLocation("/actualizare-radio/", "")).toBeNull();
    expect(codeFromLocation("/actualizare-radio/x/NOT_A-CODE/", "")).toBeNull();
    expect(codeFromLocation("/acord-statie/4stds8bfef/", "")).toBeNull();
  });
});

describe("newSessionId", () => {
  it("is new for every page and fits the API's rule", () => {
    const first = newSessionId();
    expect(first).toMatch(/^[A-Za-z0-9-]{8,64}$/);
    expect(newSessionId()).not.toBe(first);
  });
});

describe("isPhone and isFacebookPage", () => {
  it("take numbers and pages as people write them", () => {
    expect(["0712 345 678", "+40 (264) 123-456", "0264.123.456"].every(isPhone)).toBe(true);
    expect(["12345", "0712 abc", "+40 712 345 678 901 234"].some(isPhone)).toBe(false);
    expect(["facebook.com/rs", "https://www.facebook.com/rs/", "m.facebook.com/rs", "fb.me/rs"].every(isFacebookPage))
      .toBe(true);
    expect(["facebook.com", "facebook.com/", "example.com/rs", "notfacebook.com/rs"].some(isFacebookPage)).toBe(false);
  });
});
