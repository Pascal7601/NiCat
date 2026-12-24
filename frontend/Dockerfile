
FROM node:22-alpine AS deps

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json ./

RUN npm ci

FROM deps AS local
ENV NEXT_TELEMETRY_DISABLED=1
COPY --chown=node:node frontend/ ./
RUN chown node:node /app
USER node
EXPOSE 3000
CMD ["npm", "run", "dev"]

FROM node:22-alpine AS builder

WORKDIR /app

COPY --from=deps /app/node_modules ./node_modules

COPY frontend/ ./

ENV NEXT_TELEMETRY_DISABLED=1

RUN NEXT_PUBLIC_NICAT_DEMO_MODE=false npm run build

FROM node:22-alpine AS runner

WORKDIR /app

ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
ENV HOSTNAME=0.0.0.0
ENV PORT=3000

RUN mkdir -p .next && chown node:node .next

COPY --from=builder --chown=node:node \
    /app/.next/standalone ./

COPY --from=builder --chown=node:node \
    /app/.next/static ./.next/static

USER node

EXPOSE 3000

CMD ["node", "server.js"]