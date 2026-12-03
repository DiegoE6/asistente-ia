import type { NextConfig } from "next";

// A dónde reenvía Next las llamadas a /api/*. En local la API corre en el puerto 8000; en
// Docker se pasa API_URL=http://api:8000 al construir la imagen (los rewrites se fijan en build).
const apiUrl = (process.env.API_URL ?? "http://localhost:8000").replace(/\/$/, "");

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  // Imagen de Docker pequeña: solo el servidor y lo que usa.
  output: "standalone",
  // Sin gzip de Next: el compresor junta pedazos antes de mandarlos y el texto del agente (SSE)
  // llegaría de golpe en vez de token por token. Las páginas son pocas y livianas.
  compress: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/:path*` }];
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
