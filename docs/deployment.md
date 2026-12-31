# Deployment

Everything needed to write the Kubernetes manifests of the API.

## Image

`ghcr.io/wdawt/back`, for `linux/amd64` and `linux/arm64`.

| | `dev` | `prod` |
|---|---|---|
| Published by | a merge into `develop` | a merge into `main` |
| Unique tag, to deploy | `dev-20270115143000-a1b2c3d` (UTC date and short SHA of the commit) | `0.1.0` |
| Moving tag, for manual use | `dev` | `latest` |

`GET /health/live` returns the version that is running.

## Container

The API listens on port `8000`. It runs as UID and GID `10001`, writes nothing to its filesystem and needs no Linux capability:

```yaml
ports:
  - containerPort: 8000
securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  runAsGroup: 10001
  readOnlyRootFilesystem: true
  allowPrivilegeEscalation: false
  capabilities:
    drop: [ALL]
  seccompProfile:
    type: RuntimeDefault
resources:
  requests:
    memory: 128Mi
  limits:
    memory: 512Mi
livenessProbe:
  httpGet:
    path: /health/live
    port: 8000
readinessProbe:
  httpGet:
    path: /health/ready
    port: 8000
  timeoutSeconds: 3 # the API waits 2 seconds for the database
```

The API uses about 100 MB of memory. For a moment, it uses up to 360 MB when it converts the largest images it accepts, one at a time, and 64 MB more for each password it checks.

Users send images of up to 5 MB, so the ingress must accept requests of that size. Ingress-nginx stops at 1 MB by default: set `nginx.ingress.kubernetes.io/proxy-body-size: 6m`.

`/health/live` only says that the process answers. `/health/ready` returns 503 while the database does not answer or its schema is older than the code: the pod then receives no traffic, but is not restarted. A newer schema is accepted, so that the old pods keep working during a deployment.

## Environment variables

The API checks them when it starts. If one is missing or invalid, it stops and names it in the logs.

| Variable | Secret | Value |
|---|---|---|
| `APP_ENV` | | `dev` or `prod` |
| `LOG_LEVEL` | | `DEBUG`, `INFO` (default), `WARNING` or `ERROR` |
| `CORS_ORIGINS` | | Origins of the front end, separated by commas: `https://app.example.com` |
| `DATABASE_URL` | yes | `postgresql+asyncpg://user:password@host:5432/database`. Percent-encode the special characters of the password. |
| `JWT_SECRET` | yes | At least 32 characters: `openssl rand -hex 32`. Use a different one for `dev` and `prod`. |
| `API_PUBLIC_URL` | | Address browsers use to reach the API, where it serves the default images: `https://api.example.com`. New in v0.9: set it before deploying, the previous version ignores it. |
| `S3_ENDPOINT_URL` | | Address the API uses to reach the storage |
| `S3_PUBLIC_URL` | | Address browsers use to load the images. The API adds `/<bucket>/<key>`. |
| `S3_REGION` | | `us-east-1` by default |
| `S3_BUCKET` | | Name of the bucket |
| `S3_ACCESS_KEY_ID` | yes | |
| `S3_SECRET_ACCESS_KEY` | yes | |
| `SITE_URL` | | Address of the front end, where the links of the e-mails lead: `https://app.example.com`. `prod` requires `https`. |
| `SMTP_HOST` | | Server that sends the e-mails, see [E-mails](#e-mails) |
| `SMTP_PORT` | | `587` by default |
| `SMTP_SECURITY` | | `starttls` by default, or `tls`, usually with the port 465. `none` is only for a local server: `prod` refuses it. |
| `SMTP_USERNAME` | yes | |
| `SMTP_PASSWORD` | yes | |
| `EMAIL_FROM` | | Sender of the e-mails: `no-reply@mail.example.com` |
| `RESTOCK_REMINDERS_HOUR` | | Hour at which the restock reminders are created and the restock e-mails sent every day, in France: `8` by default |
| `FORWARDED_ALLOW_IPS` | | `*` if the API can only be reached through the ingress. It then trusts the `X-Forwarded-*` headers, which hold the client's address and `https`. |

The image already contains its version: do not set `APP_VERSION`.

## E-mails

The API sends its e-mails through any SMTP server. The one of WDAWT is [Mailjet](https://www.mailjet.com), on its free plan: no card, 200 e-mails a day and 6,000 a month. What exceeds waits, and nothing is ever charged. Each environment stops by itself at 100 e-mails a day, so `dev` and `prod` together stay within the 200.

Do this once, before deploying v0.3:

1. Create an account on Mailjet.
2. In the settings of the senders and domains, add a domain that is only used to send, such as `mail.example.com`.
3. At the registrar, add the three records that Mailjet shows for this domain, with the same type, name and value: one proves that it is yours, one is the signature (DKIM), and one lists the allowed servers (SPF). Many registrars add the main domain to the name by themselves: do not write it twice.
4. Ask Mailjet to check them. It can take up to 48 hours. Without them, most e-mails end up in the spam folder.
5. Set the variables. The previous version ignores them, so they can be there before the deployment. Mailjet shows the secret key only once:

| Variable | Value |
|---|---|
| `SMTP_HOST` | `in-v3.mailjet.com` |
| `SMTP_PORT` | `587` |
| `SMTP_SECURITY` | `starttls` |
| `SMTP_USERNAME` | the API key of the account |
| `SMTP_PASSWORD` | its secret key |
| `EMAIL_FROM` | `no-reply@mail.example.com`, with the domain of step 2 |

The pod must be allowed to open connections to this host and port. If a network policy or a provider blocks 587, Mailjet also answers on 2525 with `starttls`, and on 465 with `tls`.

Then ask for a new password on the site. If nothing arrives within a minute, look for `Could not send` in the logs of the API:

| Reason in the logs | What to check |
|---|---|
| `SMTPAuthenticationError 535` | `SMTP_USERNAME` and `SMTP_PASSWORD` |
| `SMTPSenderRefused`, `SMTPDataError` | `EMAIL_FROM`, and the domain on the side of Mailjet |
| `TimeoutError`, `ConnectionRefusedError`, `gaierror` | `SMTP_HOST`, `SMTP_PORT` and what the pod is allowed to reach |
| `SSLCertVerificationError` | the host name, or a proxy in between |

A line `No e-mail` or `No restock e-mail` is not a failure: the limits did their work. `TooManyLinksError` means that this member already had 3 links in the hour or 5 in the day, and `EmailQuotaReachedError` that the site sent its 100 e-mails of the day, 60 for a confirmation or 40 for a restock e-mail. The latter leaves the next morning, and so does one that failed.

Without any line, the e-mail left, or the address has no account. Mailjet tells what became of it.

### When a member cannot receive the e-mail

This command prints a link that works once, for one hour. Make sure that you are talking to the right person, then give it to them. If their address was mistyped, they should correct it as soon as they are logged in. The link counts among the 3 an hour and 5 a day of this member:

```bash
kubectl exec deploy/wdawt-api -- python -m src.entrypoints.cli create-password-link --username Alice
```

## Calendars

Apple Calendar and Outlook read `/calendars/<secret>.ics` by themselves, on the address of the API. This path is outside `/api`, so the ingress must send it to the API too. Nothing else is needed: no account, no key, no paid service.

- The address must be public and in `https`. Outlook reads it from the servers of Microsoft.
- The path holds a secret. The API hides it in its own logs, but an ingress or a proxy with access logs would write it: leave them off, as Traefik does by default, or leave this path out.

## Bucket

The images live in one bucket, where everyone can read an object and nobody can list them. This command creates the bucket if it is missing and sets its policy. Run it once before the first upload, for example with `kubectl exec` in the pod of the API, which already has the right variables. Running it again is harmless:

```bash
python -m src.entrypoints.cli create-bucket
```

If the credentials of the API are not allowed to do that, create the bucket yourself with this policy, where `wdawt` is the value of `S3_BUCKET`:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": "*",
      "Action": ["s3:GetObject"],
      "Resource": ["arn:aws:s3:::wdawt/*"]
    }
  ]
}
```

The API then needs `s3:PutObject` and `s3:DeleteObject` on `wdawt/*`, and `s3:ListBucket` on `wdawt`.

## Migrations

The API never changes the tables itself. The command, run with the same image and the same variables as the API, is:

```bash
alembic upgrade head
```

New images are deployed automatically, so run it in a job that Argo CD completes before it updates the API. If it fails, the previous version stays in place.

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: wdawt-migrate
  annotations:
    argocd.argoproj.io/hook: Sync
    argocd.argoproj.io/hook-delete-policy: BeforeHookCreation
    argocd.argoproj.io/sync-wave: "-1"
spec:
  backoffLimit: 3
  template:
    spec:
      restartPolicy: Never
      containers:
        - name: migrate
          image: ghcr.io/wdawt/back:0.1.0 # always the tag of the API
          command: [alembic, upgrade, head]
          # Same env and securityContext as the API.
```

Argo CD deploys the waves in order and waits until each one is healthy, so one Application can hold everything:

| Wave | Content |
|---|---|
| `-3` | configuration and Secrets |
| `-2` | PostgreSQL and the storage |
| `-1` | this job |
| `0` | the API |

Put nothing after the API, neither a later wave nor a `PostSync` hook: Argo CD would wait until the API is healthy, and a broken version would block the deployment of its fix.

To go back to an older image after a migration, first run `alembic downgrade <revision>` with the newer image, where `<revision>` is the last one the older image knows. Otherwise its job stops with `Can't locate revision`. Read the migration before: undoing it can delete data.

To go back from v0.9 to v0.8, there are two ways:

- **Keep the default images that were chosen**: deploy the older API without its migration job. It works on the newer schema, which only adds to its own. While it runs, a supplement without a photo has no image. The choices are back with v0.9.
- **Undo the schema**: `alembic downgrade 9c52b7e1f4d6`, with the v0.9 image. This forgets the default images that were chosen. The photos stay.

To go back from v0.8 to v0.7.2, there are two ways:

- **Keep the days, the weights and the health charts**: deploy the older API without its migration job. It works on the newer schema, and only knows how many days a week a supplement is taken. A dose changed while it runs forgets which days: they become the first ones of the week, until its owner chooses them again. The weights and the health charts wait until v0.8 is back.
- **Undo the schema**: `alembic downgrade c4e81b6f03da`, with the v0.8 image. This deletes the health charts, the weights and the health entries that only contain a weight. The doses keep their number of days.

The first way is also what happens for a few seconds each time v0.8 is deployed on a database of v0.7, between the migration and the start of the new version.

To go back to v0.7.0 from a later v0.7, there are two ways too:

- **Keep the pieces and the exercises**: deploy the older API without its migration job. It works on the newer schema. It does not know the pieces: a food whose grams it changes keeps its former number of them. The totals stay right, and saving the meal again with the newer version corrects it. It can also refuse to save a workout that names an exercise which exists twice, once in the list and once deleted.
- **Undo the schema**: `alembic downgrade b3f60d2e8a47`, with the newer image. The meals keep their grams and lose their pieces, the foods lose the weight of a piece, and two exercises with the same name get different ones.

To go back from v0.7 to v0.6.0, there are two ways too:

- **Keep the validated workouts and the charts**: deploy the older API without its migration job. It shows everything on the newer schema, but answers an error to someone who creates a workout or changes its tasks. An exercise renamed since shows its former name. Everything comes back with v0.7.
- **Undo the schema**: `alembic downgrade 4e1a7d93b5c2`, with the v0.7 image. This deletes the validated workouts, the charts and the muscles. The workouts stay, and a range such as 8-12 repetitions becomes 8.

The first way is also what happens for a few seconds each time v0.7 is deployed on a database of v0.6, between the migration and the start of the new version.

To go back from v0.6 to v0.5.0, there are two ways too:

- **Keep the settings and the calendars**: deploy the older API without its migration job. It works on the newer schema, which only adds to its own. While it runs, no restock e-mail leaves and the calendars keep what they last read. Everything resumes once v0.6 is back.
- **Undo the schema**: `alembic downgrade 8c2d9f41a6e0`, with the v0.6 image. This deletes the settings of the restock e-mails and the addresses of the calendars: everyone would have to add theirs again.

To go back from v0.5 to v0.4.0, there are two ways too:

- **Keep the workouts**: deploy the older API without its migration job. It works on the newer schema, which only adds to its own. While it runs, a training day looks like an empty day, and its owner can add meals to it. The days keep their kind and their workout until v0.5 is back.
- **Undo the schema**: `alembic downgrade 5b7e20c4d1f8`, with the v0.5 image. This deletes every workout, and every day only keeps its meals.

To go back from v0.4 to v0.3.0, there are two ways too:

- **Keep the health entries**: deploy the older API without its migration job. It works on the newer schema, which only adds to its own. The entries and their settings wait until v0.4 is back.
- **Undo the schema**: `alembic downgrade 3f0a1c7be942`, with the v0.4 image. This deletes every health entry.

To go back from v0.3 to v0.2.0, there are two ways too:

- **Keep the ideas, the bugs and the votes**: deploy the older API without its migration job. It works on the newer schema, which only adds to its own. While it runs, a deleted account leaves all its posts without a name, instead of only some of them.
- **Undo the schema**: `alembic downgrade 81c1f0a62d3e`, with the v0.3 image. This deletes every post and vote, and forgets which addresses are confirmed.

To go back from v0.2 to v0.1.0, there are two ways too:

- **Keep the meals and the days**: deploy the older API without its migration job. It works on the newer schema, which only adds to its own. While it runs, changing the unit of a supplement does not erase its nutrition: check these values once v0.2 is back.
- **Undo the schema**: `alembic downgrade db99139cc158`, with the v0.2 image. This deletes every food, meal and day.

Save the database first in every case.

## Daily jobs

The API creates the restock reminders and sends the restock e-mails by itself, so there is no `CronJob` to write. Several pods can do it at the same time: nothing is created or sent twice. If no pod is running at that hour, the next day catches up.

## First admin

No route creates an admin. This command does, and asks for the password. Run it once in the pod of the API, where `wdawt-api` stands for the name of the Deployment:

```bash
kubectl exec -it deploy/wdawt-api -- python -m src.entrypoints.cli create-admin --email you@example.com --username You
```

It creates a new account, so the address must not have one yet.

## Argo CD Image Updater

| | Strategy | Tags to follow |
|---|---|---|
| `dev` | `alphabetical` | `^dev-\d{14}-[0-9a-f]{7}$` |
| `prod` | `semver` | `^\d+\.\d+\.\d+$` |

The date comes first in the dev tags, so the last one in alphabetical order is the latest commit. The filters leave out the moving tags.

With Image Updater 1.0 or later, where `wdawt-dev` and `wdawt-prod` stand for the names of the Applications:

```yaml
apiVersion: argocd-image-updater.argoproj.io/v1alpha1
kind: ImageUpdater
metadata:
  name: wdawt-back
  namespace: argocd
spec:
  applicationRefs:
    - namePattern: wdawt-dev
      images:
        - alias: back
          imageName: ghcr.io/wdawt/back
          commonUpdateSettings:
            updateStrategy: alphabetical
            allowTags: 'regexp:^dev-\d{14}-[0-9a-f]{7}$'
    - namePattern: wdawt-prod
      images:
        - alias: back
          imageName: ghcr.io/wdawt/back
          commonUpdateSettings:
            updateStrategy: semver
            allowTags: 'regexp:^\d+\.\d+\.\d+$'
```

With earlier versions, the same settings are annotations of each Application. For `dev`:

```yaml
argocd-image-updater.argoproj.io/image-list: back=ghcr.io/wdawt/back
argocd-image-updater.argoproj.io/back.update-strategy: alphabetical
argocd-image-updater.argoproj.io/back.allow-tags: 'regexp:^dev-\d{14}-[0-9a-f]{7}$'
```

For `prod`:

```yaml
argocd-image-updater.argoproj.io/image-list: back=ghcr.io/wdawt/back
argocd-image-updater.argoproj.io/back.update-strategy: semver
argocd-image-updater.argoproj.io/back.allow-tags: 'regexp:^\d+\.\d+\.\d+$'
```
