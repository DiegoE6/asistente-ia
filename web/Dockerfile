# Interfaz web (Next.js, output standalone). Se construye en dos etapas: la primera instala y
# compila; la final solo lleva el servidor de Node y los archivos que usa. Corre con el usuario
# `node` (sin privilegios). La key de la API (API_KEY) se pasa al correr, nunca al construir.
FROM node:22-alpine AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Los rewrites de /api se fijan al construir: dentro de compose la API se llama "api".
ARG API_URL=http://api:8000
ENV API_URL=$API_URL NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:22-alpine
# El servidor no usa npm ni corepack: se quitan (traían todas las vulnerabilidades que reportaba
# Trivy en esta imagen) y se aplican los parches de Alpine.
RUN apk upgrade --no-cache \
    && rm -rf /usr/local/lib/node_modules /usr/local/bin/npm /usr/local/bin/npx \
        /usr/local/bin/corepack
WORKDIR /web
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build /web/.next/standalone ./
COPY --from=build /web/.next/static ./.next/static
COPY --from=build /web/public ./public
USER node
EXPOSE 3000
# wget viene en Alpine (busybox): revisa que el servidor de Next responda.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["wget", "-q", "--spider", "http://127.0.0.1:3000/"]
CMD ["node", "server.js"]
