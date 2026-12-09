import { describe, expect, it } from "vitest";
import { codeFromLocation, isShown, normalizedName, SECTIONS, validateAgreement } from "./fields";

const CONSENTS = ["rights", "terms"];
const all = { platforms: new Set(["web", "ios"]), consents: new Set(CONSENTS) };
const none = { platforms: new Set<string>(), consents: new Set<string>() };

const accept = (overrides: Record<string, string> = {}) => ({
  decision: "accept",
  station_name: "Radio Speranța",
  owner_type: "organization",
  legal_name: "Asociația Speranța",
  tax_id: "RO123",
  address: "Str. Florilor 1",
  country: "România",
  representative_name: "Ion Popescu",
  representative_role: "Președinte",
  representative_email: "ion@example.com",
  signature: "ion popescu",
  ...overrides,
});

const field = (name: string) => SECTIONS.flatMap((s) => s.fields).find((f) => f.name === name)!;

describe("validateAgreement", () => {
  it("accepts a complete answer", () => {
    expect(validateAgreement(accept(), all, CONSENTS)).toEqual({});
  });

  it("asks for every confirmation", () => {
    const errors = validateAgreement(accept(), { ...all, consents: new Set(["rights"]) }, CONSENTS);
    expect(Object.keys(errors)).toEqual(["consent_terms"]);
  });

  it("asks for at least one platform", () => {
    expect(validateAgreement(accept(), { ...all, platforms: new Set() }, CONSENTS)).toEqual({
      platforms: { code: "platforms_required" },
    });
  });

  it("needs a tax id and role from organisations, not from individuals", () => {
    expect(validateAgreement(accept({ tax_id: "", representative_role: "" }), all, CONSENTS)).toEqual({
      tax_id: { code: "required" },
      representative_role: { code: "required" },
    });
    const individual = accept({ owner_type: "individual", tax_id: "", representative_role: "" });
    expect(validateAgreement(individual, all, CONSENTS)).toEqual({});
  });

  it("wants the representative's name as the signature", () => {
    expect(validateAgreement(accept({ signature: "Maria Ionescu" }), all, CONSENTS)).toEqual({
      signature: { code: "signature_mismatch" },
    });
  });

  it("checks formats and limits", () => {
    const errors = validateAgreement(
      accept({ representative_email: "nope", station_website: "http://", legal_name: "x".repeat(201) }),
      all,
      CONSENTS,
    );
    expect(errors.representative_email).toEqual({ code: "invalid_email" });
    expect(errors.station_website).toEqual({ code: "invalid_url" });
    expect(errors.legal_name).toEqual({ code: "too_long", params: { max: 200 } });
  });

  it("a decline needs only a name and an email", () => {
    expect(validateAgreement({ decision: "decline" }, none, CONSENTS)).toEqual({
      representative_name: { code: "required" },
      representative_email: { code: "required" },
    });
    const declined = { decision: "decline", representative_name: "Ion", representative_email: "ion@example.com" };
    expect(validateAgreement(declined, none, CONSENTS)).toEqual({});
  });
});

describe("isShown", () => {
  it("hides the entity fields for individuals and everything but the contact for a decline", () => {
    expect(isShown(field("tax_id"), { owner_type: "individual" })).toBe(false);
    expect(isShown(field("tax_id"), { owner_type: "company" })).toBe(true);
    expect(isShown(field("station_name"), { decision: "decline" })).toBe(false);
    expect(isShown(field("representative_email"), { decision: "decline" })).toBe(true);
    expect(isShown(field("decline_reason"), { decision: "accept" })).toBe(false);
  });
});

describe("normalizedName", () => {
  it("ignores case, diacritics and punctuation, as the API does", () => {
    expect(normalizedName("  Ștefan   Țurcanu-Mîndru ")).toBe("stefan turcanu mindru");
    expect(normalizedName("ION POPESCU")).toBe(normalizedName("ion popescu"));
  });
});

describe("codeFromLocation", () => {
  it("reads the code from the path, or from ?cod= in development", () => {
    expect(codeFromLocation("/acord-statie/k7m2x9p4qa/", "")).toBe("k7m2x9p4qa");
    expect(codeFromLocation("/acord-statie/k7m2x9p4qa", "")).toBe("k7m2x9p4qa");
    expect(codeFromLocation("/acord-statie/", "?cod=k7m2x9p4qa")).toBe("k7m2x9p4qa");
  });

  it("refuses anything that is not a code", () => {
    expect(codeFromLocation("/acord-statie/", "")).toBeNull();
    expect(codeFromLocation("/acord-statie/../etc/", "")).toBeNull();
    expect(codeFromLocation("/acord-statie/ABC_def/", "")).toBeNull();
  });
});
