import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  experimental: {
    // TypeScript 5.9 exposes the compiler API required by Next's in-process
    // checker. Keeping the CLI checker disabled avoids a Next 16.3 parsing
    // failure in constrained build environments.
    useTypeScriptCli: false,
  },
};

export default nextConfig;
