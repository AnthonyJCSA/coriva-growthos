FROM node:22-bookworm-slim
ENV DEBIAN_FRONTEND=noninteractive PUPPETEER_SKIP_DOWNLOAD=true
RUN apt-get update && apt-get install -y --no-install-recommends chromium git ca-certificates fonts-liberation fonts-noto-color-emoji && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY package.json ./
RUN npm install --omit=dev --no-audit --no-fund
COPY . .
RUN mkdir -p /app/.sessions && chown -R node:node /app
USER node
ENV PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium
EXPOSE 3099
CMD ["node","index.js"]
