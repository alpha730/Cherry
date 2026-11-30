import fs from "node:fs";
import path from "node:path";
import { parse } from "dotenv";
import type { NextConfig } from "next";

/**
 * The repo has ONE env file: ../.env (backend + frontend). Next.js would only read
 * frontend/.env*, so we parse the root file ourselves and pass through ONLY NEXT_PUBLIC_* keys.
 * Backend secrets are parsed in memory here and never placed in process.env or the bundle.
 * In deployment (Vercel) the NEXT_PUBLIC_* values come from the platform's env settings.
 */
function publicEnvFromRoot(): Record<string, string> {
  const file = path.resolve(__dirname, "..", ".env");
  const fromFile = fs.existsSync(file) ? parse(fs.readFileSync(file)) : {};
  const merged: Record<string, string | undefined> = { ...fromFile, ...process.env };
  return Object.fromEntries(
    Object.entries(merged).filter(
      (e): e is [string, string] => e[0].startsWith("NEXT_PUBLIC_") && typeof e[1] === "string" && e[1] !== "",
    ),
  );
}

const nextConfig: NextConfig = {
  env: publicEnvFromRoot(),
  cacheComponents: true,
  partialPrefetching: true,
  experimental: {
    // Vercel restores .next/cache between deploys. With Turbopack's build cache on, a deploy served the
    // previous compiled globals.css (old theme, no wordmark font) with the new pages. Compile CSS fresh
    // on every build; this only costs build time, never correctness.
    turbopackFileSystemCacheForBuild: false,
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
