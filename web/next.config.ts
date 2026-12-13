import type { NextConfig } from "next";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { buildContentSecurityPolicy } from "./security-policy.mjs";

const publicUi = readFileSync(join(process.cwd(), "public", "index.html"), "utf8");
const contentSecurityPolicy = buildContentSecurityPolicy(publicUi);

const nextConfig: NextConfig = {
  turbopack: { root: process.cwd() },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Content-Security-Policy", value: contentSecurityPolicy },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        ],
      },
    ];
  },
};

export default nextConfig;
