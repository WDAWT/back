# WDAWT – backend

*What Drugs Are We Taking*. The name is a joke: the site is about **food supplements**. Users list the supplements they take, anyone can browse their programs, and the site warns them one week before they run out, or earlier by e-mail and in their own calendar. They also build their meals, their workouts and their days, and the site adds up what the meals bring. When they validate a workout, they write what they really lifted, and their own charts show how they progress. They can also note their weight and how they feel, every day or every week, follow it on their own charts, and choose whether the other members read their entries. Members suggest ideas, report bugs and vote for those that matter to them.

This repository contains the API. The front end lives in [its own repository](https://github.com/WDAWT/front).

## Run it

You need Docker.

```bash
docker compose up
```

This builds the API from the branch you are on, starts it with PostgreSQL, the S3 storage and a mailbox, and prepares the tables and the bucket of the images.

- API documentation, where you can try every route: <http://localhost:8000/docs>
- Health: <http://localhost:8000/health/live> and <http://localhost:8000/health/ready>
- Mailbox: <http://localhost:8025>. It catches every e-mail that the API sends, and forwards none.
- Storage console: <http://localhost:9001/rustfs/console/>, with the `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY` of `.env.example`

To try the routes that require an account, create one with `POST /api/v1/auth/register`. Then click **Authorize** at the top of the page, and enter the same e-mail address and password. The access lasts 15 minutes.

To create an admin, leave `docker compose up` running and type this in another terminal:

```bash
docker compose exec api python -m src.entrypoints.cli create-admin --email admin@example.com --username Admin
```

The links of the e-mails lead to the front end, which must run too. Without it, copy what follows `#token=` and send it to `POST /api/v1/auth/verify-email` or `POST /api/v1/auth/reset-password`.

The restock reminders are created every day at 8:00, French time, for the users who turned them on in their profile. To see them right away, call `POST /api/v1/admin/jobs/restock-reminders` as an admin.

The restock e-mails leave at the same hour, for the users with a confirmed address who turned them on with `PATCH /api/v1/users/me/restock-emails`. To receive them right away in the mailbox, call `POST /api/v1/admin/jobs/restock-emails` as an admin. The calendar is then at `http://localhost:8000/calendars/<token>.ics`, with the token that `GET /api/v1/users/me/restock-emails` gives.

After switching to another branch, stop with Ctrl+C and run the same command again: the API is rebuilt every time. `docker compose down` removes the containers and keeps the data. Add `-v` to delete the data too.

If `migrate` stops with `Can't locate revision`, the database comes from a branch with a newer schema: delete the data and start again.

## Work on the code

You also need [uv](https://docs.astral.sh/uv/). Keep the services in Docker and run the API on your machine, so that it reloads on every change:

```bash
cp .env.example .env
docker compose up -d --wait postgres storage mail
uv sync
uv run alembic upgrade head
uv run python -m src.entrypoints.cli create-bucket # once
uv run uvicorn src.main:app --reload
```

If the `api` container is running, stop it first with `docker compose stop api`: both use port 8000.

## Check your changes

```bash
uv run ruff format --check . && uv run ruff check .
uv run mypy
uv run lint-imports
uv run pytest tests/unit --cov=src/domain --cov-fail-under=80
uv run pytest tests/integration # needs the services: docker compose up -d --wait postgres storage mail
```

The integration tests create their own database next to yours, and delete it at the end.

Every pull request goes through the same checks, then builds, starts and scans the image on both architectures.

## Configuration

Every variable is described in [`.env.example`](.env.example) and validated at startup by [`src/config.py`](src/config.py). If one is missing or invalid, the API stops and names it.

## Documentation

- [Architecture](docs/architecture.md)
- [Database](docs/database.md): tables, constraints, run-out date, restock e-mails and nutrition
- [Deployment](docs/deployment.md): everything needed to write the manifests
- [Default images](tools/default-images/README.md) of the supplements: how to add or draw one
- [GitHub settings](docs/github-settings.md) the delivery relies on
- [Working rules](CLAUDE.md), for contributors and coding agents

## Credits

The catalogue of foods comes from the [Ciqual table 2025](https://ciqual.anses.fr) of Anses, the French agency for food safety. What one piece weighs comes from [FoodData Central](https://fdc.nal.usda.gov) of the USDA, the department of agriculture of the United States. [What was changed](migrations/data/README.md).

## License

[MIT](LICENSE)
