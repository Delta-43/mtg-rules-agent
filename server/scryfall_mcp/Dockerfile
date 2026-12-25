# Dockerfile for this repo's local fork of bmurdock/scryfall-mcp
# (https://github.com/bmurdock/scryfall-mcp, vendored at fd585a0, MIT licensed
# -- see LICENSE and README.md for what's been changed since).
# Built on the machine's own processor: the result is plain JavaScript, the same
# everywhere, and npm crashes at times under the emulation used for ARM images.
FROM --platform=$BUILDPLATFORM node:26-slim AS build

WORKDIR /app

COPY package.json package-lock.json ./

RUN npm ci

COPY tsconfig.json ./
COPY src/ ./src/

RUN npx tsc && npm prune --omit=dev

FROM node:26-slim

WORKDIR /app

COPY --from=build /app/package.json ./
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/dist ./dist

ENV NODE_ENV=production
EXPOSE 3000

CMD ["node", "--env-file-if-exists=.env", "dist/http.js"]
