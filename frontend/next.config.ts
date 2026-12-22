import type { NextConfig } from "next";

const backend = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  // Calls to the backend go through this site, so the login cookie belongs to it
  // and browsers that block other sites' cookies still let people log in.
  rewrites: async () => [{ source: "/api/:path*", destination: `${backend}/api/:path*` }],
};

export default nextConfig;
