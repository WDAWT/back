# Architecture

The backend follows a hexagonal architecture: business rules know nothing about the web, the database or the storage.

```text
        entrypoints                domain                 adapters
   (what triggers the app)     (business rules)     (technical details)

   api, scheduler, cli  ──▶  services ──▶ ports  ◀──  sqlalchemy, s3, pillow, security
                                  │
                                  ▼
                                model
```

| Folder | Content | May import |
|---|---|---|
| `src/domain` | entities, use cases, ports (interfaces), business errors | the standard library only |
| `src/adapters` | implementations of the ports | the domain, technical libraries |
| `src/entrypoints` | API, daily job, command line | the domain, the container |
| `src/container.py` | the only place where dependencies are assembled | everything above except the entrypoints |
| `src/config.py` | environment variables, validated once at startup | Pydantic |

`lint-imports` checks that the domain imports no other layer and no framework, and that adapters do not import entrypoints. The contracts are in `pyproject.toml`; add any new framework to the forbidden list.

The tables and the calculations, run-out date and nutrition, are described in [Database](database.md).

## Starting up

`src/main.py` loads the settings, builds the container and passes it to `create_app`. Building the container opens no connection. Apart from `src/main.py`, only the migrations and the commands of `src/entrypoints/cli` read the environment. Tests call `create_app` with their own container.

The API also starts the daily job of `src/entrypoints/scheduler`, and stops it when it stops itself.

## Transactions

A use case opens one unit of work, and everything it writes is saved together:

```python
async with self._unit_of_work() as work:
    ...
    await work.commit()
```

Leaving the block without `commit`, because of an error or an oversight, saves nothing.

To change something, a use case first reads it with `lock`. A simultaneous change waits for the end of this transaction, then starts from its result, so neither overwrites the other. `lock` raises `NotFoundError` if the row does not exist, or not any more.

To lock several rows, start with the user, then the supplement, the restock, the food, the meal and the diet day, and sort those of the same table by identifier. In another order, two transactions could wait for each other, and one of them would fail.

Changing or deleting something that a meal or a day contains starts with the lock of its owner. Deleting a food also deletes its rows in the meals: without this lock, a meal saved at the same time could write them again.

A use case that relies on a row without changing it calls `hold` instead: the row can neither change nor disappear before the end of the transaction, but several transactions can hold it together. A meal holds its foods and supplements this way, so that no unit changes at the same time. `hold` leaves out the rows that do not exist: the use case decides what it means.

`lock` does not refresh a row that the same unit of work already read. Read it with `lock` first, or in another unit of work.

The repositories are attributes of the unit of work and share its transaction. They inherit from `SqlAlchemyRepository`, which provides `get`, `lock`, `add`, `update` and `delete`, and only describe how an entity becomes a row and back. `conflicts` gives the business error to raise when a unique constraint is broken. Use cases do not check before writing: two simultaneous requests would both find the e-mail address free.

## Changing the schema

Every change is approved and described in [Database](database.md) first. Then:

1. Edit `src/adapters/sqlalchemy/models.py`.
2. Generate the migration on an up-to-date database: `uv run alembic revision --autogenerate -m "add a column"`.
3. Read it again and write by hand what Alembic does not see: the `CHECK` constraints and the changes of data.
4. Format it: `uv run ruff check --fix . && uv run ruff format .`

The integration tests compare the models with the migrations, `CHECK` constraints included, and run the migrations up, down and up again. `uv run alembic upgrade head --sql` shows the SQL without running it.

During a deployment, the previous version keeps running on the new schema for a moment. To remove or rename a column, first release a version that no longer uses it.

## Errors

The domain raises a subclass of `DomainError`. `src/entrypoints/api/errors.py` is the only place that turns it into an HTTP response, so routes never catch business errors.

| Error | Status |
|---|---|
| `InvalidInputError` | 422 |
| `AuthenticationError` | 401 |
| `ForbiddenError` | 403 |
| `NotFoundError` | 404 |
| `ConflictError` | 409 |

A more precise error inherits from one of these and only changes its `code`. Every error, including validation and unexpected ones, has the same body:

```json
{"code": "not_found", "message": "Supplement not found"}
```

Validation messages name the field but never repeat the value, which can be a password. Unexpected errors return a generic message, and the details stay in the logs.

## Editing with `PATCH`

A `PATCH` only changes the fields it contains. In its schema, `MISSING` stands for a field that was not sent, and a field accepts `null` only if it can be cleared:

```python
class UpdateSupplementRequest(RequestBody):
    name: str | MISSING = MISSING
    timing: str | MISSING | None = MISSING
```

`model_dump()` leaves out the missing fields. The use case receives the others as keyword arguments, described by a `TypedDict` of the domain.

## Accounts and permissions

Logging in gives two tokens:

- The **access token** goes with each request and lasts 15 minutes. It is a JWT that only names the user. Each request reads the user again, so removing a role takes effect immediately.
- The **refresh token** is exchanged for two new tokens, once, within 30 days. It is random, and the database only stores its hash.

Logging out ends one session. Changing the password ends them all, and gives new tokens to the device that made the change. The access tokens already issued still work until they expire.

A refresh token that was already used is refused, but the other sessions stay open. Two tabs can send the same token at the same time, and this must not log the user out everywhere. The front end should renew the tokens once and share them between its tabs.

A failed login gives the same answer in the same time, whether the address has an account or not. Registering does say that an address is taken: hiding it would require sending e-mails.

A route says who can call it with the type of its parameters:

```python
async def anyone(services: Services) -> ...: ...
async def logged_in(user: CurrentUser, services: Services) -> ...: ...
async def admins_only(admin: Admin, services: Services) -> ...: ...
```

`CurrentUser` answers 401 without a valid token, and `Admin` 403 without the role. The rules that depend on the data, such as "only the owner can edit it", belong to the use cases.

No route creates an admin: only the command `create-admin` does.

## Profiles

Two schemas describe a user: `PublicProfile` for everyone, and `MyProfile` for its owner only, with the e-mail address, the roles and the preferences. Neither inherits from the other, so a private field added later cannot reach the public one. A test checks the exact content of both.

The user that `CurrentUser` gives to a route was read before the use case started. It only tells who is calling: a use case that changes it reads it again with `lock`.

A list that can grow long is sent in pages: the route takes a `Limit` and an `Offset`, declared in `deps.py`, and answers with `items` and `total`. Sort it by something unique, otherwise two pages could show the same row.

## Supplements

A supplement is read and written together with its doses, from the oldest to the current one. `Supplement.edited` applies a change and decides what becomes of the previous doses, as [Database](database.md#doses) describes. `Supplement.cleaned` checks every rule before saving, so nothing is checked again when reading.

Everyone can read a supplement. `SupplementResponse` holds what they see, and a test checks the exact list of its fields. The restocks, the stock and the reminders never go there.

`Clock.today` gives the date in France, on which a new dose starts. The other dates and times are in UTC.

## Restocks and stock

A user records each purchase as a restock. `estimate_stock` then gives what is left and the run-out date. It is a pure function: it receives the doses, the restocks and today's date, and follows the rule described in [Database](database.md#run-out-date). `RestockService.program` calls it at each read, because nothing of its result is stored.

Only the owner sees any of this: an admin does not. `MySupplement` adds the stock and the run-out date to the public fields, and only `GET /users/me/supplements` returns it.

Recording a purchase locks its supplement, and so does changing the unit. Of two simultaneous requests, the second one therefore sees the first, and no quantity is ever read in another unit than its own.

## Foods

`GET /foods` searches the catalogue and the foods of the caller. Each word typed must be the start of a word of the name, in French or in English, in any order, whatever the case and the accents. A plural also finds its singular. The foods of the caller come first, then the names that start with the first word, then the shortest ones.

`searchable` cleans both what is stored and what is typed. The catalogue was written with it, and a test compares them: changing this function takes a migration that writes `search_text` again.

Nobody edits the catalogue, not even an admin. The food of someone else can appear in a public meal, but no search shows it, and nobody else can use it.

## Meals and diet days

A meal is read together with its foods and supplements, and a day with its meals. Their totals are properties of the domain (`Meal.totals`, `DietDay.totals`), computed at each read as [Database](database.md#nutrition) describes.

Everyone can read them. A meal shows the name, the image, the unit and the nutrition of its supplements, never their doses or their stock. An admin can delete a meal or a day, but not edit it.

A list sent in a `PATCH`, such as `foods`, replaces the whole list. When a list is not sent, it is not checked again: a meal that lost its last food can still be renamed.

What a meal or a day refers to comes in the body of the request, so an unknown food answers 422 and not 404. The answer is the same for the food of someone else, which stays private.

A new day comes last. `PUT /users/me/diet-days/order` receives all the days in their new order, and refuses a list that misses one: it was made before another change. Creating a day locks its owner, so two days created together never get the same position.

## Reminders and notifications

Every day, APScheduler calls `ReminderService.run`, which goes through the supplements of the users who want to be warned. When one runs out in 7 days or less, a single transaction creates the notification and marks the restock entered last. If the server was down on the first of these days, the next run therefore catches up.

A restock is only marked once. Running the job twice, or on two servers at the same time, creates one notification, and a deleted notification does not come back.

Each supplement has its own transaction, so a problem with one does not deprive the others of their reminder.

An admin can start the same job with `POST /admin/jobs/restock-reminders`. The answer only gives the number of notifications created, because an admin does not see those of others.

The text of a notification never changes. Its purchase link and its affiliate code are read from the supplement each time, so they are up to date.

## Images

Users and supplements each have a slot that holds one image (`ImageSlot`). `ImageService.replace` is the only way to fill it:

1. The file is checked and converted by Pillow: JPEG, PNG or WebP according to its content, 5 MB and 25 megapixels at most (14 for WebP). The result is a WebP, turned the right way up, in sRGB, shrunk to the size of the slot and without metadata such as the position of a photo.
2. It is uploaded under a new key, such as `users/{user_id}/avatar/{uuid}.webp`.
3. The use case saves the key in the database, and returns the one it replaces.
4. The old image is deleted. If step 3 fails, the new one is deleted instead.

Deleting a user or a supplement deletes its images just before saving. If the storage does not answer, nothing is deleted and the user can try again.

The database stores the key, and `ImageService.url` builds the address. Images are public, but the bucket cannot be listed. A key never changes content, so browsers keep the images for a year.

A route receives an image as the raw body of the request, with the helper of `src/entrypoints/api/uploads.py`, and answers with its new address. Reading stops at 5 MB, and nothing is written to disk.

The storage adapter only uses standard S3 calls, so changing server only takes other environment variables.

## Tests

- `tests/unit`: domain rules and edge cases, with the in-memory implementations of `tests/fakes`. No network, no database.
- `tests/integration`: each endpoint through the API, on real PostgreSQL and S3 services.

Tests run in random order (`pytest-randomly`), so they cannot depend on each other. To replay an order, reuse the seed printed at the start: `uv run pytest --randomly-seed=<seed>`.

## Container image

The final stage contains the virtual environment, `src`, `migrations` and `alembic.ini`, without development dependencies. It runs as UID 10001 and works with a read-only filesystem. The CI passes the version through the `APP_VERSION` build argument. `docker compose up` runs this same image, with a read-only filesystem too.
