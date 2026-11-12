FROM python:3.13-slim

# uv の公式イメージから実行ファイルだけを取り込む(pip で入れるより速く、版も固定できる)
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /uvx /usr/local/bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 依存だけを先に入れて、ソースの変更でイメージの層を作り直さないようにする。
# 開発用の依存も入れるのは、`docker compose exec backend uv run pytest` と ruff をコンテナ内で動かすため。
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen

COPY . .

EXPOSE 8000

# 起動のたびにマイグレーションを適用し、compose の一度の起動でデモ環境が整うようにする(R14)
CMD ["sh", "-c", "uv run alembic upgrade head && uv run uvicorn app.main:app --host 0.0.0.0 --port 8000"]
