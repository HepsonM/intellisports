import type { NextConfig } from "next";

// O navegador só fala com o Next.js; as chamadas /api/* são repassadas à API.
// Assim o cookie de sessão é do mesmo site e a API não fica exposta.
const apiUrl = process.env.API_INTERNAL_URL ?? "http://localhost:18100";

const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  output: "standalone",
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  // Em dev, o Next.js só confia em "localhost"; sem isto, abrir por 127.0.0.1 bloqueia os scripts do painel.
  allowedDevOrigins: ["127.0.0.1"],
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
