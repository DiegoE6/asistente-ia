import type { NextConfig } from "next";

// A dónde reenvía Next las llamadas a /api/*. En local la API corre en el puerto 8000; en
// Docker se pasa API_URL=http://api:8000 al construir la imagen (los rewrites se fijan en build).
const apiUrl = (process.env.API_URL ?? "http://localhost:8000").replace(/\/$/, "");

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  // Imagen de Docker pequeña: solo el servidor y lo que usa.
  output: "standalone",
  // Sin el header X-Powered-By: no anuncia qué servidor corre (fase 11).
  poweredByHeader: false,
  // Sin gzip de Next: el compresor junta pedazos antes de mandarlos y el texto del agente (SSE)
  // llegaría de golpe en vez de token por token. Las páginas son pocas y livianas.
  compress: false,
  experimental: {
    // El proxy de los rewrites corta a los 30 s sin actividad. Convertir una base de 20 MB tarda
    // casi un minuto y un paso largo del agente puede pasar ese tiempo sin mandar eventos.
    proxyTimeout: 300_000,
    // Next guarda en memoria el cuerpo de lo que reenvía y por defecto corta en 10 MB: un manual o
    // una base más grandes llegaban recortados. 55 MB deja pasar el máximo del backend (50 MB).
    proxyClientMaxBodySize: "55mb",
  },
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
