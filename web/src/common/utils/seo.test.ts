import { describe, expect, it } from "vitest";
import { jsonLd } from "./seo";

const astroFiles = import.meta.glob<string>("/src/**/*.astro", { query: "?raw", import: "default", eager: true });

describe("jsonLd", () => {
  it.each([
    "Foarte frumos! </script><script>alert('cod din recenzie')</script>",
    '</SCRIPT ><script>alert("x")</script><!-- <b>Slavă</b> Domnului & "amin"',
    "I <3 radio",
  ])("keeps a review's text inside its <script>, unchanged for whoever parses it: %s", (reviewBody) => {
    const text = jsonLd({ reviewBody });
    expect(text).not.toContain("<");
    expect(JSON.parse(text)).toEqual({ reviewBody });
  });

  it("leaves a schema without \"<\" exactly as JSON.stringify writes it", () => {
    const schema = { name: "Radio Gosen", ratingValue: 4.9, reviewBody: 'Slavă Domnului & "amin"' };
    expect(jsonLd(schema)).toBe(JSON.stringify(schema));
  });

  it("writes every JSON-LD block of the site", () => {
    const blocks = Object.entries(astroFiles).flatMap(([file, source]) =>
      [...source.matchAll(/<script type="application\/ld\+json"([^>]*)/g)].map(([, attributes]) => {
        const value = attributes.match(/set:html=\{(\w+)(\(?)/);
        const safe =
          !!value && (value[2] ? value[1] === "jsonLd" : source.includes(`const ${value[1]} = jsonLd(`));
        return { file, attributes: attributes.trim(), safe };
      }),
    );
    expect(blocks.length).toBeGreaterThan(0);
    expect(blocks.filter((block) => !block.safe)).toEqual([]);
  });
});
