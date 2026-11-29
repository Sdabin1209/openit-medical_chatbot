# The app image: the Python package, its data directories and the built web app.
# No secrets here: every OPENIT_* secret arrives at run time from the compose file.
# Pins: docs/research/compose-bundle.md section 7.

FROM node:24.22.3-trixie-slim@sha256:4d00acb4bcc42c454c4eb801526f7ad7f772ea3bd4fd168c5cc2e384abcbb9d4 AS web
# web/package.json needs npm >= 11.10 (older npm ignores min-release-age in web/.npmrc).
RUN npm install --global npm@11.19.1 && npm --version
WORKDIR /web
COPY web/package.json web/package-lock.json web/.npmrc ./
RUN npm ci --ignore-scripts
COPY web/ ./
RUN npm run build

FROM python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS python
RUN pip install --no-cache-dir uv==0.13.7
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
# Locked runtime dependencies only; the package itself is installed, not linked to src/.
RUN UV_PROJECT_ENVIRONMENT=/app/.venv uv sync --locked --no-dev --no-editable --no-cache

FROM python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin openit
WORKDIR /app
COPY --from=python /app/.venv /app/.venv
COPY questionnaires/ /app/questionnaires/
COPY model-prompts/ /app/model-prompts/
COPY --from=web /web/dist /app/web/dist
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    OPENIT_WEB_DIR=/app/web/dist \
    OPENIT_QUESTIONNAIRE_DIR=/app/questionnaires/national-health-screening \
    OPENIT_PROMPTS_DIR=/app/model-prompts/national-health-screening-1118
USER openit
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python3", "-I", "-c", "import urllib.request as u;u.urlopen('http://127.0.0.1:8000/healthz',timeout=3)"]
CMD ["openit-serve", "--host", "0.0.0.0"]
