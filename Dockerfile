FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /usr/src/app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
COPY --from=web /web/dist ./frontend/dist
# Mount storage at /usr/src/app/media (or set MEDIA_DIR) so uploads survive a new container.
EXPOSE 8000
# Python hands freed memory back sooner this way, which small hosts need.
ENV MALLOC_ARENA_MAX=2 MALLOC_TRIM_THRESHOLD_=1000000
# One worker only: live updates are passed between people in this process.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
