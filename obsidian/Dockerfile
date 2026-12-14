# obsidian v1 — servidor MCP del vault (Streamable HTTP, sin sesión)
FROM node:22-slim
WORKDIR /srv
COPY package.json ./
RUN npm install --omit=dev --no-audit --no-fund && npm cache clean --force
CMD ["node", "/srv/app/servidor.mjs"]
