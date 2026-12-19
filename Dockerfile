FROM ghcr.io/astral-sh/uv:0.10.8 AS uv
FROM python:3.14-slim AS backend
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache && useradd --system --uid 10001 dblens && install -d -o dblens -m 700 /data /uploads
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY src/ src/
COPY alembic/ alembic/
COPY main.py create_user.py alembic.ini ./
USER dblens
EXPOSE 8090
CMD ["sh","-c","alembic upgrade head && exec python main.py"]

FROM node:22-bookworm-slim AS frontend-build
WORKDIR /frontend
COPY dblens/package*.json ./
RUN npm ci
COPY dblens/ ./
RUN npm run build

FROM nginx:stable-alpine AS frontend
ENV DBLENS_BODY_SIZE=262208k NGINX_ENVSUBST_FILTER=^DBLENS_BODY_SIZE$
RUN sed -i 's/^worker_processes .*/worker_processes 1;/' /etc/nginx/nginx.conf
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=frontend-build /frontend/dist/ /usr/share/nginx/html/
