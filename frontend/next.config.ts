import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Docker sets NEXT_STANDALONE=1; local `next start` stays conventional.
  output: process.env.NEXT_STANDALONE === "1" ? "standalone" : undefined,
  reactStrictMode: true,
  poweredByHeader: false,
};

export default nextConfig;
