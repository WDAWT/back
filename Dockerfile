FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.15.3-slim AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache

FROM python:3.15.3-slim
# The API never installs anything: pip and the libraries it bundles would only add vulnerabilities.
RUN python -m pip uninstall --yes --quiet --root-user-action=ignore pip
RUN useradd --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=build /app/.venv .venv
COPY src src
COPY alembic.ini .
COPY migrations migrations
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
LABEL org.opencontainers.image.source="https://github.com/WDAWT/back"
ARG APP_VERSION=0.0.0
ENV APP_VERSION=$APP_VERSION
# Numeric, so that Kubernetes can check runAsNonRoot.
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
