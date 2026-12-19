# Retired: the website's update page

What the docs said about the website's update page (`/actualizare-radio/…`) before the partner portal replaced it
([partner-portal.md](partner-portal.md)). Kept for history; none of it is how things work now.

From [station-owner-agreements.md](station-owner-agreements.md):

## Server-side rendering

The website renders the update page on a Cloudflare Worker, which asks the API for the page's data. All its
requests come from Cloudflare's addresses, so it says whose request it is: `X-Agreement-Proxy-Key` (the shared
secret `AGREEMENT_PROXY_KEY`, set in the Worker and in the backend) and `X-Agreement-Client-IP` (the visitor's
IP). With the right key, the API counts its rate limits against that IP; without it, the headers are ignored.
