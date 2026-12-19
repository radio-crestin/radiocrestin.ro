import { describe, expect, it } from "vitest";
import { phoneUrl, whatsappUrl } from "./stationContacts";

describe("phoneUrl", () => {
  it("keeps the digits and a leading +", () => {
    expect(phoneUrl("0264 123 456")).toBe("tel:0264123456");
    expect(phoneUrl("+40 (264) 123-456")).toBe("tel:+40264123456");
  });

  it("is null without a number to dial", () => {
    expect(phoneUrl("")).toBeNull();
    expect(phoneUrl(undefined)).toBeNull();
    expect(phoneUrl("12 34")).toBeNull();
  });
});

describe("whatsappUrl", () => {
  it("keeps a country code the station wrote", () => {
    expect(whatsappUrl("+40 712 345 678")).toBe("https://wa.me/40712345678");
    expect(whatsappUrl("+1 (312) 555-0100")).toBe("https://wa.me/13125550100");
    expect(whatsappUrl("0040 712 345 678")).toBe("https://wa.me/40712345678");
  });

  it("gives a Romanian number written from home its country code", () => {
    expect(whatsappUrl("0712 345 678")).toBe("https://wa.me/40712345678");
  });

  it("is null without a number", () => {
    expect(whatsappUrl("")).toBeNull();
    expect(whatsappUrl(null)).toBeNull();
  });
});
