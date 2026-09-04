# syntax=docker/dockerfile:1
#
# Single-image deployment for SAMANVAY.
# Bundles the frontend build + the whole backend runtime (Redis, RQ worker,
# FastAPI, Nginx) so one container serves the entire app on one port (7860).
# Publish it locally with `docker run -p 7860:7860` and expose it publicly with
# `cloudflared tunnel --url http://localhost:7860`.
#
# The runtime DB path is SQLite: the only PostGIS call in the code sits behind
# an `if IS_SQLITE` guard, so no database server is required.

# ---- Stage 1: build the React / Vite frontend -----------------------------
FROM node:20-slim AS frontend
WORKDIR /build
# Install deps against the lockfile first for layer caching.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Vite reads VITE_API_BASE_URL at build time; its default of "/api" is exactly
# what Nginx proxies, so no build arg is needed.
RUN npm run build   # -> /build/dist

# ---- Stage 2: python runtime ----------------------------------------------
FROM python:3.11-slim

# System services: nginx (public reverse proxy), redis-server (+ redis-cli, the
# queue broker), curl (startup health check).
RUN apt-get update \
    && apt-get install -y --no-install-recommends nginx redis-server curl \
    && rm -rf /var/lib/apt/lists/*

# Run everything (nginx and redis included) as a non-root user.
RUN useradd -m -u 1000 user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    DATABASE_URL=sqlite:////tmp/demo.db \
    REDIS_URL=redis://localhost:6379/0 \
    APP_ENV=production

WORKDIR /home/user/app

# Python dependencies (installed system-wide as root, then run as the user).
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Application code — mirror the layout the backend expects (app/, data/, ...).
COPY --chown=user:user backend/ ./
COPY --chown=user:user optimization/ ./optimization/
COPY --chown=user:user simulation/ ./simulation/
COPY --chown=user:user data/ ./data/
COPY --chown=user:user conftest.py ./conftest.py

# Built SPA -> the directory Nginx serves.
COPY --chown=user:user --from=frontend /build/dist ./static

# Deployment config (reverse proxy + process supervisor).
COPY --chown=user:user deploy/nginx.conf ./nginx.conf
COPY --chown=user:user deploy/start.sh ./start.sh
RUN chmod +x ./start.sh

# Mount point for a persistent database (deploy/oracle/docker-compose.yml sets
# DATABASE_URL=sqlite:////data/demo.db against a named volume). Created and
# chowned here because Docker copies an image directory's ownership into a fresh
# volume: without this the volume arrives root-owned and SQLite fails with
# "unable to open database file". Left unused by the default /tmp path.
RUN mkdir -p /data && chown user:user /data

USER user
EXPOSE 7860
CMD ["./start.sh"]
