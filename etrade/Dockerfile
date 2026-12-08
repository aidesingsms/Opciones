# etrade v1 — puente MCP solo lectura para E*TRADE
FROM node:22-slim
WORKDIR /srv
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund && npm cache clean --force
ENV HOME=/datos ETRADE_CFG_DIR=/config TZ=America/New_York
CMD ["node", "/srv/app/puente.mjs"]
RUN sed -i "s/AbortSignal.timeout(1e4)/AbortSignal.timeout(40e3)/g" /srv/node_modules/etrade-mcp/dist/*.js
# etrade v3 — respuesta vacía de E*TRADE (sin posiciones / sin movimientos) = {} en vez de error de JSON
RUN sed -i 's/return await res.json();/const _t = await res.text(); return _t.trim() ? JSON.parse(_t) : {};/' /srv/node_modules/etrade-mcp/dist/mcp.js /srv/node_modules/etrade-mcp/dist/index.js \
 && ! grep -q "return await res.json();" /srv/node_modules/etrade-mcp/dist/mcp.js /srv/node_modules/etrade-mcp/dist/index.js \
 && node --check /srv/node_modules/etrade-mcp/dist/mcp.js && node --check /srv/node_modules/etrade-mcp/dist/index.js
