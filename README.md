# WDAWT – backend

*What Drugs Are We Taking*. The name is a joke: the site is about **food supplements**. Users list the supplements they take, anyone can browse their programs, and the site warns them one week before they run out.

This repository contains the API. The front end will live in its own repository.

## Run it locally

You need [uv](https://docs.astral.sh/uv/) and Docker.

```bash
cp .env.example .env          # local values, no real secret
docker compose up -d --wait   # PostgreSQL and S3 storage
uv sync
uv run uvicorn src.main:app --reload
```

- API documentation: <http://localhost:8000/docs>
- Health: <http://localhost:8000/health/live> and <http://localhost:8000/health/ready>
- Storage console: <http://localhost:9001>, with the `S3_*` credentials of `.env`

The API starts without the containers, but the features that need them will fail.

## Check your changes

```bash
uv run ruff format --check . && uv run ruff check .
uv run mypy
uv run lint-imports
uv run pytest tests/unit --cov=src/domain --cov-fail-under=80
```

## Configuration

Every variable is described in [`.env.example`](.env.example) and validated at startup by [`src/config.py`](src/config.py). If one is missing or invalid, the API stops and names it.

## Documentation

- [Architecture](docs/architecture.md)
- [Working rules](CLAUDE.md), for contributors and coding agents

## License

[MIT](LICENSE)
