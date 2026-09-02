# syntax=docker/dockerfile:1
#
# Single-image deployment for Hugging Face Spaces (Docker SDK).
# Bundles the frontend build + the whole backend runtime (Redis, RQ worker,
# FastAPI, Nginx) so the free CPU tier serves the app on one public port (7860).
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

# Hugging Face Spaces runs the container as UID 1000 — create that user and run
# everything (nginx and redis included) under it.
RUN useradd -m -u 1000 user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    DATABASE_URL=sqlite:////home/user/app/demo.db \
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

USER user
EXPOSE 7860
CMD ["./start.sh"]
