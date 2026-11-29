FROM node:22-bookworm-slim
WORKDIR /motor
RUN npm init -y >/dev/null && npm install playwright@1.49.1 && npx playwright install --with-deps chromium && npm cache clean --force
COPY motor.js .
RUN sed -i 's/"main": "index.js"/"main": "motor.js", "type": "module"/' package.json
ENV TZ=America/New_York
CMD ["node", "motor.js"]
