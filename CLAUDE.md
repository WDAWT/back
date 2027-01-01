# Working rules

Backend of WDAWT, a site to share and track food supplements, meals, workouts, training progress, days and how members feel. The name is a joke: in the code, the word is always `supplement`, never `drug`.

At the start of a session, read this file, `docs/` and the [WDAWT project board](https://github.com/orgs/WDAWT/projects/1), then resume at the first unfinished lot. Each lot is described in its issues (milestone `v0.9`).

## Who does what

The agent writes the code, tests, CI/CD, images and documentation, and keeps the board up to date. The maintainer:

- approves the database schema before any table is created or changed;
- reviews and merges every pull request, tests it on the dev environment, then gives the go-ahead for the next lot;
- starts the local containers from `docker-compose.yml`;
- manages the cluster, Argo CD, the manifests and the secrets;
- applies the GitHub settings the agent proposes.

**Never without the maintainer's explicit approval:**

- merge a pull request, or push directly to `develop` or `main`;
- create or change a table before the schema is approved;
- change the settings of the repository or the organisation;
- delete an issue, a branch or data the agent did not create.

The repository is public: never commit a real secret. When an access or a tool is missing, give the maintainer the command to run and wait, without working around it.

## Architecture

See `docs/architecture.md`. In short:

- The domain is pure Python. Token, hashing, clock, storage, e-mail and repository code sits behind ports, implemented in `src/adapters`.
- One Unit of Work: one transaction per use case.
- Tables only change through Alembic migrations, run by a separate command, never at startup.
- `dev` and `prod` are both deployed with real PostgreSQL, storage and SMTP server. In-memory fakes are for tests only.
- Configuration is validated at startup. No secret has a default value or appears in the logs.
- One handler translates domain errors into HTTP responses. Routes do not catch them.
- The default images of the supplements are part of the code, and the API serves them. They never go in the storage.
- The database stores image keys, not URLs. An old image is deleted only after the new one is saved.
- Timestamps are in UTC with a time zone. "Today" is the date in `Europe/Paris`. The clock is injected.
- `PATCH` tells a missing field from a cleared one.
- An empty list is a 200 with an empty list, not a 404.
- Use the latest stable versions and declare direct dependencies only. `uv.lock` pins the rest.

## Environments and delivery

| | `dev` | `prod` |
|---|---|---|
| Trigger | pull request merged into `develop` | `develop` merged into `main` |
| Unique tag, followed by Argo CD | `dev-20270115143000-a1b2c3d` (UTC date, short SHA) | `0.1.0` |
| Moving tag, for manual use | `dev` | `latest` |
| Git tag and release with changelog | no | yes, `v0.1.0` |

The image is `ghcr.io/wdawt/back`, for `linux/amd64` and `linux/arm64`. The cluster runs on arm64. Argo CD deploys new tags automatically, so migrations run in a job that must succeed before the API is updated. Locally, `docker compose up` rebuilds the API from the current branch and starts it with its services, in the `dev` context. The defaults come from `.env.example`, and a `.env` file overrides them.

1. Branch from `develop`, for example `feat/5-supplements`.
2. Open a pull request to `develop` and fix it until the CI is green.
3. The maintainer squashes and merges it. The CI publishes the dev image and the cluster deploys it.
4. The maintainer tests it and answers with a go-ahead or a list of fixes.

For a release, open a pull request from `develop` to `main`. The maintainer merges it with a merge commit.

Pull request titles follow Conventional Commits: with the squash, the title becomes the commit message, from which the version and the changelog are computed. `feat` bumps the minor version, everything else the patch version. In 0.x, a breaking change bumps the minor version. To skip numbers, raise `minimum` in `.github/tools/prepare-release.sh`. The CI commits nothing: the Git tag is the only source of truth. To see the next version and its changelog without publishing anything, run the `Release` workflow by hand.

In the workflows, reference every action by its full commit SHA and every tool image by its digest, give each job the minimum permissions, and pass text written by users, such as a title, through environment variables. `docs/deployment.md` and `docs/github-settings.md` hold the rest.

## Way of working

- One feature per pull request, with its code, tests and documentation. Follow CRUD and keep features independent.
- **Unit tests** cover domain rules, edge cases and errors, with in-memory fakes. **Integration tests** cover each endpoint on real services, including refusals (401, 403, 404, 422).
- `docker compose up` is always enough to run the current branch: this is how the maintainer tests a feature. When a lot needs one more step, such as a migration or a bucket, add it as a service. Every new variable gets a working local value in `.env.example`.
- Tests pass in any order. Coverage of `src/domain` stays above 80%, and the CI blocks below.
- The description of a pull request explains what changes, how to test it by hand and what was checked. It contains `Closes #N` for each finished issue. It also lists what to do before merging, such as a new environment variable.
- Code, commits, issues, pull requests and documentation are in English. Answers to the maintainer and notifications sent to users are in French. E-mails are in the language the user reads the site in, French or English.

### Board

- Move an issue to "In progress" when starting it. It stays there while its pull request is open, and the merge moves it to "Done".
- Fill in "Time spent (h)" from the actual start and end times. Never estimate.

### Agents in parallel

Only on lots whose issues say they can run in parallel. One agent per lot, with its own branch, git worktree and pull request.

- Give each agent the scope of its lot, these rules and the files it may change.
- No agent creates a migration: schema changes go through the main agent, after the maintainer's approval.
- Read every diff before opening its pull request. When one is merged, update the others with `develop` and run their tests again.

### A lot is finished when

- its acceptance criteria are checked, with the commands and their output;
- the CI is green, without any test or check disabled to get there;
- the OpenAPI, the README and `docs/` are up to date;
- the pull request is open and linked to its issues, and the board is up to date;
- the maintainer has a short report: link, what was checked, what remains uncertain, what they have to do.

## Decisions

- No request limit and no way to close registration: the site is shared with a handful of people. Only the e-mails are limited, for each account and for the whole site.
- E-mails go through the free plan of Mailjet. The maintainer refuses any service that asks for a card or could send a bill, so the application stops by itself well under the limit.
- An address that is not confirmed blocks nothing: the front end shows a reminder until it is.
- Ideas and bugs take no comments and no replies. An admin only explains why one is declined.
- Once an admin takes up a post, its author can neither edit nor delete it: the trace of what was asked would be lost.
- Dose changes keep their history, so that the run-out date counts each period with its own dose.
- A dose says which days of the week it is taken, not how many. The stock only goes down on these days.
- A supplement in a meal counts in its totals when it has a nutrition, but never changes the stock, which follows the dose.
- A supplement always has an image: the photo of its owner, else the default image they chose, else the one its name finds, else a plain one for its unit. The one that is found is never stored.
- Deleting a food, a supplement or a meal removes it from where it was used. The front end warns first.
- A diet day is a model without a date, not a diary of what was eaten.
- A workout is a program, and it is public, like a meal. Validating it saves what was really lifted, which never changes the program.
- What a member lifted, their exercises and their charts are private: nobody else reads them, not even an admin.
- Each member has their own exercises, found or created from the names they type. There is no catalogue.
- An exercise and its history outlive the workouts. Deleting one that was already done only takes it out of the list.
- An exercise deleted then created again comes back with its history, unless it is given another muscle: it is then a new one, and the former sets keep their muscle.
- A food is weighed or counted. Counting only helps to type: the quantity is always saved in grams or milliliters too. The API never says what a piece must weigh.
- The volume is a number of sets for each muscle and each week, never a sum of kilos. An exercise has one main muscle.
- A weight only compares with the same exercise and the same method: a curve never goes from a top set to a back-off set.
- The records and the numbers of the charts are never stored.
- A drop set whose weight does not go down is accepted. The front end warns, and never blocks.
- A day holds one workout at most. When it is deleted, the day stays, and its owner chooses another one.
- The health entries are shared by default, without a question before the first one. The form says who reads them, with a link to the setting.
- The sharing of the health entries is one setting for the whole history, never a choice for each entry. Only members read them, not visitors.
- An admin has no right on the health entries of the others: they cannot change or delete them, nor read those that are private.
- The health charts are for their owner only, even when the entries are shared.
- The restock e-mails do not replace the reminders: the notification keeps its week, and the e-mail has its own threshold, one for all the supplements of a user, from 8 to 365 days.
- A supplement causes one e-mail when it reaches the threshold, never one each day. A purchase that leaves it below causes no other one: only the calendar moves.
- The calendars only go through a file in the iCalendar format, for Apple Calendar and Outlook. The maintainer refuses any API of a calendar, any connected account and any paid service.
- The event of the calendar never says how much is left: this belongs to the e-mail.
- v0.2.0, v0.3.0, v0.4.0, v0.5.0, v0.6.0, v0.7.0, the corrections that follow it, v0.8.0 and v0.9.0 are each delivered in a single pull request per repository, at the request of the maintainer.
