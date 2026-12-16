import type { NextConfig } from "next";

const proxyTarget = process.env.API_PROXY_TARGET ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  experimental: {
    // El proxy de rewrites en desarrollo corta a los 30 s por defecto. Una
    // consulta en caliente tarda ~15 s, pero la primera tras arrancar el
    // backend mide ~110 s (carga del modelo de embeddings y del LLM en
    // memoria). 180 s cubre el arranque en frío sin tapar cuelgues reales.
    proxyTimeout: 180_000,
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*",
        destination: `${proxyTarget}/api/v1/:path*`,
      },
    ];
  },
};

export default nextConfig;
