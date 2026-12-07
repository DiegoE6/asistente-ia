# web: interfaz del copiloto de mantenimiento

Next.js (App Router) + TypeScript estricto + Tailwind v4. Habla con la API de FastAPI por
`/api/*`, que Next reenvía a `API_URL` (por defecto `http://localhost:8000`).

Si la API exige API keys (`REQUIERE_API_KEY=true`, fase 10), define `API_KEY` en el entorno del
servidor de Next (en `web/.env.local`, o `WEB_API_KEY` en Docker). `proxy.ts` la agrega como
`X-API-Key` a cada `/api/*` antes del rewrite; el navegador nunca la ve. Necesita los permisos
`lectura`, `agente` y `admin` (`uv run python -m scripts.api_keys crear --nombre interfaz-web
--permisos lectura,agente,admin`).

```bash
npm ci              # instala dependencias
npm run dev         # http://localhost:3000 (la API debe estar en el puerto 8000)
npm run lint        # ESLint
npm run typecheck   # tsc --noEmit
npm test            # Vitest: parser SSE, estado del chat, formatos
npm run build       # build de producción (output standalone)
```

- Pantallas: chat (`/`), órdenes (`/ordenes`), manuales (`/manuales`) y fuentes (`/fuentes`).
- Fotos con licencia libre: `public/img/CREDITOS.md`.
- Cómo funciona y decisiones: `../docs/fase-6-frontend.md`.
