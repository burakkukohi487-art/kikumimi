FROM node:22-slim

WORKDIR /app

# 依存だけを先に入れて、ソースの変更でイメージの層を作り直さないようにする。
# 開発用の依存も残すのは、`docker compose exec frontend npm run lint` と `npx tsc --noEmit` を動かすため。
COPY package.json package-lock.json ./
RUN npm ci

COPY . .

# rewrites の転送先は next build の時点で確定するので、ビルド引数で受け取る(R1)
ARG BACKEND_URL=http://backend:8000
ENV BACKEND_URL=${BACKEND_URL} \
    NEXT_TELEMETRY_DISABLED=1

RUN npm run build

EXPOSE 3000

CMD ["npm", "run", "start", "--", "--hostname", "0.0.0.0", "--port", "3000"]
