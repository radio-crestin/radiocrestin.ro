# Stage 1: Install dependencies
FROM mirror.gcr.io/library/node:22-alpine3.25 AS deps
WORKDIR /app
COPY package.json ./
RUN npm install --omit=dev

# Stage 2: Production image
FROM mirror.gcr.io/library/node:22-alpine3.25
WORKDIR /app

# Alpine's fixes reach its package repository before the base image does.
# Sharp needs these at runtime on Alpine
RUN apk upgrade --no-cache && apk add --no-cache vips-dev

# The server runs with plain node; drop the package managers the base image
# bundles (npm ships its own cross-spawn, tar, ... with known CVEs).
RUN rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack \
      /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
      /opt/yarn-* /usr/local/bin/yarn /usr/local/bin/yarnpkg

COPY --from=deps /app/node_modules ./node_modules
COPY server.js source.js ./

ENV NODE_ENV=production
ENV PORT=3000

EXPOSE 3000

USER node

CMD ["node", "server.js"]
