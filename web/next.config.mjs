// The browser talks only to this app; /api/* is forwarded to the FastAPI host (contracts section 16),
// so there is no cross-origin request. Compression is off so server-sent events stream at once.
const api = process.env.TELLER_API_URL || "http://api:8000";

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  compress: false,
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${api}/:path*` }];
  },
};

export default nextConfig;
