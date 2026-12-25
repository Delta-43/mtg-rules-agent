# Dockerfile for this repo's local fork of bmurdock/scryfall-mcp
# (https://github.com/bmurdock/scryfall-mcp, vendored at fd585a0, MIT licensed
# -- see LICENSE and README.md for what's been changed since).
FROM node:26-slim

WORKDIR /app

COPY package.json package-lock.json ./

RUN npm ci

COPY tsconfig.json ./
COPY src/ ./src/

# Compile TypeScript to dist/
# Then drop the compiler, linter and test runner: the image only runs dist/.
RUN npx tsc && npm prune --omit=dev

ENV NODE_ENV=production
EXPOSE 3000

CMD ["node", "--env-file-if-exists=.env", "dist/http.js"]
