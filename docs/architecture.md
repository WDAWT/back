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

The tables and the run-out calculation are described in [Database](database.md).

## Starting up

`src/main.py` loads the settings, builds the container and passes it to `create_app`. The commands of `src/entrypoints/cli` load the same settings. Nothing else reads the environment. Tests call `create_app` with their own container.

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

## Images

Users and supplements each have a slot that holds one image (`ImageSlot`). `ImageService.replace` is the only way to fill it:

1. The file is checked and converted by Pillow: JPEG, PNG or WebP according to its content, 5 MB and 25 megapixels at most (14 for WebP). The result is a WebP, turned the right way up, in sRGB, shrunk to the size of the slot and without metadata such as the position of a photo.
2. It is uploaded under a new key, such as `users/{user_id}/avatar/{uuid}.webp`.
3. The use case saves the key in the database.
4. The old image is deleted. If step 3 fails, the new one is deleted instead.

The database stores the key, and `ImageStorage.public_url` builds the address. Images are public, but the bucket cannot be listed. A key never changes content, so browsers keep the images for a year.

A route receives an image as the raw body of the request, with the helper of `src/entrypoints/api/uploads.py`. Reading stops at 5 MB, and nothing is written to disk.

The storage adapter only uses standard S3 calls, so changing server only takes other environment variables.

## Tests

- `tests/unit`: domain rules and edge cases, with the in-memory implementations of `tests/fakes`. No network, no database.
- `tests/integration`: each endpoint through the API, on real PostgreSQL and S3 services.

Tests run in random order (`pytest-randomly`), so they cannot depend on each other. To replay an order, reuse the seed printed at the start: `uv run pytest --randomly-seed=<seed>`.

## Container image

The final stage contains the virtual environment, `src` and `migrations`, without development dependencies. It runs as UID 10001 and works with a read-only filesystem. The CI passes the version through the `APP_VERSION` build argument. `docker compose up` runs this same image, with a read-only filesystem too.
