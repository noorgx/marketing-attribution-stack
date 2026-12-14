# One image for every role: collector, worker, reports API and the pipeline job.
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --extra bigquery --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --extra bigquery

FROM python:3.13-slim
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall -y pip setuptools \
    && useradd --uid 10001 --create-home app
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY --from=build /app/src /app/src
COPY dbt /app/dbt
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 ATTRIB_DATA_DIR=/data ATTRIB_DBT_PROJECT_DIR=/app/dbt \
    DBT_LOG_PATH=/tmp/dbt-logs DBT_TARGET_PATH=/tmp/dbt-target
RUN mkdir -p /data && chown app /data
USER 10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz')"
CMD ["attrib", "serve", "collector", "--port", "8080"]
