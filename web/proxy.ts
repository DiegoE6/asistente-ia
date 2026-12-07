// Fase 10: si la API exige API keys (REQUIERE_API_KEY=true), la interfaz manda la suya desde el
// servidor de Next. La key vive en la variable API_KEY del lado servidor (nunca NEXT_PUBLIC_):
// el navegador nunca la ve. El proxy corre antes de los rewrites de next.config.ts, así que el
// header llega a FastAPI junto con la petición reenviada a /api/*.
//
// La key de la interfaz necesita los permisos lectura, agente y admin:
//   uv run python -m scripts.api_keys crear --nombre interfaz-web --permisos lectura,agente,admin
import { NextResponse, type NextRequest } from "next/server";

export function proxy(request: NextRequest) {
  const apiKey = process.env.API_KEY;
  const headers = new Headers(request.headers);
  // Lo que mande el navegador en X-API-Key no se reenvía: solo la key del servidor.
  headers.delete("x-api-key");
  if (apiKey) headers.set("x-api-key", apiKey);
  return NextResponse.next({ request: { headers } });
}

export const config = {
  matcher: "/api/:path*",
};
