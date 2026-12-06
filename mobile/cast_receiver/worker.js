/**
 * Cloudflare Worker for cast.radiocrestin.ro: serves the Cast receiver page,
 * index.html (imported as text, see the rule in wrangler.toml).
 * Deploy: see wrangler.toml.
 */
import RECEIVER_HTML from "./index.html";

export default {
  async fetch(request) {
    const url = new URL(request.url);
    if (url.pathname === "/health") {
      return new Response("ok", { status: 200 });
    }
    return new Response(RECEIVER_HTML, {
      status: 200,
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-cache",
        "Access-Control-Allow-Origin": "*",
      },
    });
  },
};
