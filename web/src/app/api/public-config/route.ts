import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

export function GET() {
  const configuredUrl = process.env.CHROME_WEB_STORE_URL?.trim() ?? "";
  let chromeWebStoreUrl = "";

  if (configuredUrl) {
    try {
      const parsed = new URL(configuredUrl);
      const supportedStoreHosts = new Set([
        "chromewebstore.google.com",
        "chrome.google.com",
      ]);
      const isListingPath = parsed.hostname === "chromewebstore.google.com"
        ? /^\/detail\/[^/]+\/[^/]+\/?$/.test(parsed.pathname)
        : /^\/webstore\/detail\/[^/]+\/[^/]+\/?$/.test(parsed.pathname);
      if (parsed.protocol === "https:" && supportedStoreHosts.has(parsed.hostname) && isListingPath) {
        chromeWebStoreUrl = parsed.toString();
      }
    } catch {
      // An invalid or placeholder URL is deliberately not exposed to visitors.
    }
  }

  return NextResponse.json(
    { chromeWebStoreUrl },
    { headers: { "Cache-Control": "no-store" } },
  );
}
