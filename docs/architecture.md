# Architecture

The backend follows a hexagonal architecture: business rules know nothing about the web, the database or the storage.

```text
        entrypoints                domain                 adapters
   (what triggers the app)     (business rules)     (technical details)

   api, scheduler, cli  ──▶  services ──▶ ports  ◀──  sqlalchemy, s3, smtp, pillow, security
                                  │
                                  ▼
                                model
```

| Folder | Content | May import |
|---|---|---|
| `src/domain` | entities, use cases, ports (interfaces), business errors | the standard library only |
| `src/adapters` | implementations of the ports | the domain, technical libraries |
| `src/entrypoints` | API, daily jobs, command line | the domain, the container |
| `src/container.py` | the only place where dependencies are assembled | everything above except the entrypoints |
| `src/config.py` | environment variables, validated once at startup | Pydantic |

`lint-imports` checks that the domain imports no other layer and no framework, and that adapters do not import entrypoints. The contracts are in `pyproject.toml`; add any new framework to the forbidden list.

The tables and the calculations, run-out date and nutrition, are described in [Database](database.md).

## Starting up

`src/main.py` loads the settings, builds the container and passes it to `create_app`. Building the container opens no connection. Apart from `src/main.py`, only the migrations and the commands of `src/entrypoints/cli` read the environment. Tests call `create_app` with their own container.

The API also starts the daily jobs of `src/entrypoints/scheduler`, and stops them when it stops itself.

## Transactions

A use case opens one unit of work, and everything it writes is saved together:

```python
async with self._unit_of_work() as work:
    ...
    await work.commit()
```

Leaving the block without `commit`, because of an error or an oversight, saves nothing.

To change something, a use case first reads it with `lock`. A simultaneous change waits for the end of this transaction, then starts from its result, so neither overwrites the other. `lock` raises `NotFoundError` if the row does not exist, or not any more.

A use case starts with `snapshot` when what it reads takes several queries that must agree, such as something and the right to read it, or a workout and its tasks: everything it reads is then as it was at one same moment.

To lock several rows, start with the user, then their calendar, the supplement, the restock, the food, the meal, the workout, the diet day, the feedback post and its votes, the health entry, and sort those of the same table by identifier. In another order, two transactions could wait for each other, and one of them would fail.

Changing or deleting something that a meal or a day contains starts with the lock of its owner. Deleting a food also deletes its rows in the meals: without this lock, a meal saved at the same time could write them again. The same goes for everything that a member trains with: saving a workout, a validated workout or a chart, and renaming, merging or deleting an exercise all lock the owner first. They then take the rest in any order, since no other of them can run for the same member.

A use case that relies on a row without changing it calls `hold` instead: the row can neither change nor disappear before the end of the transaction, but several transactions can hold it together. A meal holds its foods and supplements this way, so that no unit changes at the same time, a day holds its meals and its workout, and a validated workout holds its exercises. `hold` leaves out the rows that do not exist: the use case decides what it means. `hold_own` also leaves out the exercises of someone else, without ever locking them.

`lock` does not refresh a row that the same unit of work already read. Read it with `lock` first, or in another unit of work.

The repositories are attributes of the unit of work and share its transaction. They inherit from `SqlAlchemyRepository`, which provides `get`, `lock`, `add`, `update` and `delete`, and only describe how an entity becomes a row and back. `conflicts` gives the business error to raise when a unique constraint is broken. Use cases do not check before writing: two simultaneous requests would both find the e-mail address free.

## Changing the schema

Every change is approved and described in [Database](database.md) first. Then:

1. Edit `src/adapters/sqlalchemy/models.py`.
2. Generate the migration on an up-to-date database: `uv run alembic revision --autogenerate -m "add a column"`.
3. Read it again and write by hand what Alembic does not see: the `CHECK` constraints and the changes of data.
4. Format it: `uv run ruff check --fix . && uv run ruff format .`

The integration tests compare the models with the migrations, `CHECK` constraints included, and run the migrations up, down and up again. `uv run alembic upgrade head --sql` shows the SQL without running it.

During a deployment, the previous version keeps running on the new schema for a moment. To remove or rename a column, first release a version that no longer uses it. A new column that must have a value breaks what the previous version writes in this table until it is replaced: [Deployment](deployment.md) says when that happens.

## Errors

The domain raises a subclass of `DomainError`. `src/entrypoints/api/errors.py` is the only place that turns it into an HTTP response, so routes never catch business errors.

| Error | Status |
|---|---|
| `InvalidInputError` | 422 |
| `AuthenticationError` | 401 |
| `ForbiddenError` | 403 |
| `NotFoundError` | 404 |
| `ConflictError` | 409 |
| `TooManyRequestsError` | 429 |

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

Opening or renewing a session locks the user, like changing the password. Someone who tries the old password or a stolen token at that very moment therefore gets no session that survives the change.

A refresh token that was already used is refused, but the other sessions stay open. Two tabs can send the same token at the same time, and this must not log the user out everywhere. The front end should renew the tokens once and share them between its tabs.

A failed login gives the same answer in the same time, whether the address has an account or not. Registering does say that an address is taken: hiding it would make everyone wait for an e-mail before their account works.

A route says who can call it with the type of its parameters:

```python
async def anyone(services: Services) -> ...: ...
async def logged_in(user: CurrentUser, services: Services) -> ...: ...
async def admins_only(admin: Admin, services: Services) -> ...: ...
```

`CurrentUser` answers 401 without a valid token, and `Admin` 403 without the role. The rules that depend on the data, such as "only the owner can edit it", belong to the use cases.

No route creates an admin: only the command `create-admin` does.

## E-mails

`Mailer` is the port, and `SmtpMailer` its only implementation, with the standard library. It works with any provider, so changing it only changes the variables described in [Deployment](deployment.md#e-mails). In `src/adapters/smtp`, `messages.py` holds the texts of the links, `restock_message.py` those of the restock e-mails, both in French and in English, and `layout.py` the look they share.

For a link, the request says in which `language` to write, because the front end knows it. A restock e-mail leaves without any request: it follows `users.language`, which the front end keeps up to date.

Sending can take several seconds, or fail. A route therefore gives the message to `BackgroundTasks`, which runs once the user has their answer. A failure only leaves a line in the logs: nothing is sent again, and the user asks for another link. Neither this line nor the `repr` of an e-mail contains an address or a token.

`SmtpMailer` has its own threads. A mail server that does not answer keeps them busy, but not those that check the passwords.

Anyone can register the address of someone else. The username therefore only appears in the e-mails to a confirmed address: otherwise, a link chosen as a username would reach strangers in a genuine e-mail of the site.

The site sends 100 e-mails a day at most, whatever happens: the free plan of the provider stops at 200. The links to confirm an address stop at 60, because anyone can cause them by creating accounts, so 40 always remain for the passwords. The restock e-mails stop at 40, and those that are left wait for the next morning. `DailyEmailRepository.add_one` checks and counts in a single statement, just before the commit: simultaneous requests cannot exceed the limit, and an e-mail is counted even if it then fails to leave.

Locally and in the tests, Mailpit receives everything. Each test sends from an address of its own, which finds its messages.

## Links received by e-mail

`EmailLinkService` creates and uses the links to choose a new password and to confirm an address. Both kinds follow the same rules, described in [Database](database.md#email_links): they work once, for a short time, and an account receives a limited number of them.

- **The token is in the fragment**, after `#`. Browsers do not send it to a server, so it appears in no log. The page reads it and sends it in the body of a request.
- **Opening a link changes nothing.** The page asks for a click, because some antivirus programs open the links of the e-mails they check.
- **Asking for a new password never says who has an account.** The answer leaves before the account is looked for, so its delay says nothing either. When the account has reached its limit, nothing happens and nothing says so.
- **A wrong link always gives the same error**, `invalid_link`, whether it was used, canceled, too old or forged.

Choosing a new password cancels the other links, logs out every device and sends a warning to the owner. Like the link, this warning tells how to take the account back, so it only goes to a confirmed address. Using the link also confirms the address, since the link was received there. The front end then asks to log in.

An address that nobody confirmed can be corrected, with the password. This cancels the links already sent to the previous one, which a stranger may have received. Once confirmed, it cannot change any more. Nothing else depends on it: the front end only shows a reminder.

The command `create-password-link` prints a link for a user who cannot receive the e-mail. Its token starts with `manual.`, which is part of what is hashed, and using it does not confirm the address: nobody proved it was right.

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

A food can be counted instead of weighed. `piece_weight` is what the front end suggests for one piece, and the meal receives both the total `quantity` and the number of `pieces`. The API does not compare them with `piece_weight`: an egg can be bigger than usual.

Nobody edits the catalogue, not even an admin. The food of someone else can appear in a public meal, but no search shows it, and nobody else can use it.

## Meals

A meal is read together with its foods and supplements, and a day with its meals and its workout. Their totals are properties of the domain (`Meal.totals`, `DietDay.totals`), computed at each read as [Database](database.md#nutrition) describes.

Everyone can read them. A meal shows the name, the image, the unit and the nutrition of its supplements, never their doses or their stock. An admin can delete a meal or a day, but not edit it.

A list sent in a `PATCH`, such as `foods`, replaces the whole list. When a list is not sent, it is not checked again: a meal that lost its last food can still be renamed.

What a meal or a day refers to comes in the body of the request, so an unknown food answers 422 and not 404. The answer is the same for the food of someone else, which stays private.

## Workouts

A workout is made of tasks, and each task has a `TrainingMethod`. `WorkoutTask.cleaned` checks what this method allows: how many exercises, how many sets, and where the rest is, as [Database](database.md#workout_sets) describes. The six methods share one shape in the API and in the tables, so a new method takes no new table: only a new value in `TrainingMethod`, in `LiftMethod`, in `MADE_OF` and in the two `CHECK` on the methods. One that groups exercises also goes in `is_group` and in the `CHECK` on the rounds.

Everyone can read a workout. Only its owner edits it, and an admin can delete it.

A workout is saved whole, so an error names the task that caused it: `Task 2. The number of exercises must be 2.` The front end checks the same rules first, so its users rarely see it.

New tasks replace the former ones, which are deleted first. A list that changes nothing writes nothing. The tasks have identifiers in the database, but the API does not give them: they do not survive a change. The `exercise_id` it gives is that of the exercise of the owner, which does.

`reps` alone is a number to reach. With `reps_max`, it is the start of a range such as 8-12.

A workout takes four queries to read, and all its tasks can be replaced between two of them. This is why it is read in a `snapshot`, like the days.

## Exercises

The exercises of a member are created by themselves: a workout is sent with their names, and `with_own_exercises` finds each one in the list of its owner, whatever its case, or adds it. A request can give the `muscle` of a new one, but it never changes the one that the owner already chose.

- The list is private. The others only see the names and the muscles, in the public workouts.
- A new name shows everywhere, in the validated workouts too. The name of another exercise is refused with `exercise_exists`: the front end then offers `POST /exercises/{id}/merge`.
- Merging gives the workouts, the history and the charts of one to the other, which keeps its name and its muscle. Nothing can undo it.
- An exercise that a workout still contains cannot be deleted (`exercise_in_use`). One that was already done leaves the list, with its history on the charts, and can come back with it.
- `same_exercise` says which one a name means: the one in the list, or else one that left it. With the same muscle, or if the request gives none, it comes back with its history. With another muscle it is another exercise, which starts from nothing, and what was done stays with the former one. Adding, renaming, merging and saving a workout all follow this rule, and a unique index only refuses the same name twice in the list.
- Changing the `muscle` of an exercise is a correction: it applies to everything already done. It never joins two histories by itself, because it could not be undone. When it gives an exercise the name and the muscle of one that left the list, merging the first into its own name joins them.

## Validated workouts

A `WorkoutLog` is what a member really did, on a day of their choice up to today. It never changes the workout, and the workout never changes it: the name of the workout and the methods are copied. Only its owner sees it. For anyone else, admins included, it answers 404 like one that does not exist.

`GET /workouts/{id}/last-performances` gives what to start from: for each exercise of the workout, the last time with the same method, in any workout, or with another method if there is none. The front end fills its form with it. What was skipped is not sent, so a log can hold less than the workout. `GET /workout-logs/{id}/last-performances` gives the same when correcting a log, even if the workout is gone: what came before it, or before another day with `until`.

Every answer is reviewed: the records, what got better and the last time are computed from everything that came before, as [Database](database.md#training) describes. `WorkoutLogRepository.before` does it for a whole page in the same number of queries as for one log.

- Two logs of the same day are in the order in which they were saved.
- Correcting an old log changes the records of those that follow, since none is stored.
- The rules of `ReviewedLog` are pure functions. An integration test compares the queries with the in-memory repository, on random workouts.

## Charts

`GET /users/me/charts` gives every chart with its numbers, so the progress page takes one request, and always the same number of queries: the charts, their exercises, the list of exercises, the `Trace` of everything ever done, and the lifts of the longest period.

- `ChartSettings` is what the owner chose. What they left open is decided by `settled`, from the rest: the sets of a muscle are shown as bars by week, a weight as a curve with a point for each day. A choice that does not fit any more, such as the week of the muscles once an exercise is picked, is ignored and not refused: it comes back when it fits again.
- `Drawing` turns the lifts into curves, points or a week. It is pure Python: the database adds up the sets of each exercise, method and log, and compares them with the strength of that day. One `Lift` is one row.
- `POST /users/me/charts/preview` draws settings that are not saved, while the owner sets a chart up. It also shows an earlier week, with `week`.
- The answer never contains a text or a color: the front end writes the names, in the language of the reader. `colors` keeps the color of a curve by its `key`, which never changes, so that hiding a curve does not repaint the others.
- A weight or a number of repetitions needs an exercise or a muscle (`nothing_to_draw`). It is only checked when one of them changes: a chart that lost its last exercise can still be renamed and moved.
- What is added up over a week or a month, the volume and the number of workouts, shows 0 for a week off, and leaves out the one that has just started: a curve would otherwise hide a loss or invent one. The bars show it, since they can grow. The intensity also waits for the end of the week, but has no point for a week off. The weights and the repetitions show what was done, whenever it was.
- `exercises_without_muscle` can contain an exercise that left the list: the front end still has its identifier, to choose its muscle.

A new chart comes last. `PUT /users/me/charts/order` works like the order of the days.

### Health charts

`/health-charts` and `/users/me/health-charts` work like the routes above, on the health entries. They share the periods, the units and the change in %, and have their own settings, table and service. A page takes two queries whatever the number of charts: the charts, and every entry of their owner.

- A chart shows one to six indicators, one curve for each. The answer has the real values, their change in %, and the average, the lowest and the highest of each curve: the front end needs nothing else to make kilograms, minutes and scores out of 10 readable together.
- `entry_period` says whether a point comes from the entry of a day or of a week, which the front end does not name the same way.
- The indicators are always in the order of `HealthIndicator`, whatever the request says, and `goal` is for the first one.
- `HealthHistory` reads the entries once for all the charts. [Database](database.md#health-charts) gives its rules, and why a week counts for seven days.
- Only their owner reads them, even when the entries are shared: the charts are a tool, and the entries are what the setting is about. Anyone else, an admin included, gets the same 404 as for a chart that does not exist.
- `repr` gives neither the settings nor the numbers, like that of `HealthEntry`.

## Days

The `kind` of a day decides what it contains:

| `kind` | Meals | Workout |
|---|---|---|
| `diet` (OFF) | at least one | none |
| `diet_and_training` (ON) | at least one | one |
| `training` | none | one |

- The kind is `diet` when a request to create a day does not send it, like the front ends older than v0.5.
- Changing the kind drops nothing silently. The request empties what the new kind cannot have, with `"meals": []` or `"workout": null`. Otherwise, it is refused.
- The meals and the workout are only checked when they are sent, or when the kind changes. A day that lost its last meal or its workout can still be renamed and moved.
- When a workout is deleted, its days keep their kind and their time. The answer is then `"workout": {"time": "18:30", "workout": null}`, which is not the `"workout": null` of a `diet` day.
- The days that hold a workout are not locked when it changes: they read it as it is.

A new day comes last. `PUT /users/me/diet-days/order` receives all the days in their new order, and refuses a list that misses one: it was made before another change. Creating a day locks its owner, so two days created together never get the same position.

## Ideas and bugs

Only members read and write them. What each one can do depends on the status:

| | `pending` | `in_progress` | `done` | `declined` |
|---|---|---|---|---|
| Its author | edits, deletes | | | deletes |
| Another member | votes | votes | | |
| An admin | votes, changes the status, deletes | votes, changes the status, deletes | changes the status, deletes | changes the status, deletes |

Once someone works on a post, its text is the only trace of what was asked, so its author cannot change it any more. Nobody rewrites the text of someone else, not even an admin. An admin can only add the reason why a post is declined, which disappears when the status changes.

`FeedbackPost` holds these rules, and `FeedbackService` applies them once the post is locked. An admin who starts on it at the same moment therefore either finds it with its last change, or keeps it as it was: the change is refused with `feedback_locked`.

Nobody votes for their own post. The votes are counted at each read. They stay when a post is done or declined, and nobody can add or take back one any more. Those of a deleted account still go. A vote holds the post, so it cannot arrive after it was closed.

Deleting an account deletes its `pending` and `declined` posts. The others stay without a name. `delete_all` locks everything that is about to go in the same order: two members who voted for each other can leave at the same time.

## Health entries

A member fills in an entry for each day or for each week, depending on their `health_frequency`. `open_periods` gives what can still be filled in: today and the 6 days before, or this week and the previous one. `GET /users/me/health-periods` lists them with their entries, so the front end neither computes dates nor guesses what is missing.

A new frequency applies right away, and the former entries stay as they are. Creating an entry locks its owner, so the frequency that counts is the one that is saved. Of two entries for the same period, the database refuses the second one, with `health_entry_exists`.

Only the owner writes an entry, corrects it or deletes it, whatever its age. An admin has no right of their own here: they read the shared entries, like any member.

`health_shared` decides who reads:

| | Shared | Private |
|---|---|---|
| Its owner | everything | everything |
| Another member, or an admin | everything | nothing: 403 `health_private` for the list, 404 for an entry |
| A visitor | nothing: 401 | nothing: 401 |

- No entry has a visibility of its own, so changing the setting hides or shows the whole history at once.
- The setting is read at each request, in the same `snapshot` as the entries. Otherwise, a request could join the sharing of one moment with the entries of another, and let out what their owner writes just after they stop sharing.
- The list is refused before any entry is read. Otherwise, the time of the answer would tell how many there are.
- A private entry gives the same answer as one that does not exist, after the same number of queries.
- The public profile gives neither the setting nor the number of entries. Only the list does, to those who can read it.
- `repr(HealthEntry)` contains no answer, because it can end up in the logs. The errors of the API name the field, never its value.

This feature is called `health_entries` everywhere. `health` alone is the state of the API, for the probes.

## Reminders and notifications

Every day, APScheduler calls `ReminderService.run`, which goes through the supplements of the users who want to be warned. When one runs out in 7 days or less, a single transaction creates the notification and marks the restock entered last. If the server was down on the first of these days, the next run therefore catches up.

A restock is only marked once. Running the job twice, or on two servers at the same time, creates one notification, and a deleted notification does not come back.

Each supplement has its own transaction, so a problem with one does not deprive the others of their reminder.

An admin can start the same job with `POST /admin/jobs/restock-reminders`. The answer only gives the number of notifications created, because an admin does not see those of others.

The text of a notification never changes. Its purchase link and its affiliate code are read from the supplement each time, so they are up to date.

## Restock e-mails

A second daily job, `RestockEmailService.run`, sends one e-mail to each user whose supplements have reached their threshold. The rules are pure functions, in `restock_list.py`, and [Database](database.md#restock-e-mails) describes them with an example.

- Each user has their own transaction, which locks them, notes what the e-mail says and counts it. Two servers that run the job together therefore send one e-mail.
- The e-mail leaves after the commit. If the server refuses it, a second transaction forgets what was noted, and everything starts again the next morning. If the API stops exactly in between, this e-mail is lost, which is better than sent twice. The calendar still shows the event.
- When the limit of the day is reached, nothing is noted either.
- The e-mails take a confirmed address: a mistyped one belongs to a stranger. The database checks it too.

An admin can start the same job with `POST /admin/jobs/restock-emails`.

## Calendar

A calendar such as Apple Calendar or Outlook reads an address by itself, again and again. No account is connected and no API of a calendar is called: the site only publishes a file in the iCalendar format, written by `icalendar.py`.

| Route | For |
|---|---|
| `GET /calendars/{token}.ics` | subscribing: the event follows the purchases, and disappears when there is nothing to buy |
| `GET /calendars/{token}/event.ics` | adding the event once, for those who do not want to subscribe |
| `GET /api/v1/calendars/{token}` | the page of the site that offers both |

- **The token is the only key.** These routes ask for no login, because a calendar cannot log in. They only tell what to buy, never the name or the address of its owner. `POST /users/me/restock-emails/calendar-token` gives a new address and stops the former one.
- **The token is in the path**, because calendars drop what follows `#`. `HideCalendarTokens` takes it out of the access logs of uvicorn. In the e-mails, the link leads to the site and keeps the token after `#`.
- **The first two routes are out of `/api/v1`**: a calendar keeps its address for years, so it must survive the next version of the API.
- **The calendar decides when it comes back.** The file asks for every hour. Outlook usually takes a few hours, sometimes more than a day, and Apple follows the settings of the device. This is why the e-mail is what warns, and the calendar only a reminder.
- **`UID` never changes and `SEQUENCE` grows.** The calendar then moves the event it has, instead of adding another. This also works for someone who downloads the file again, even with a new address. `UID` comes from the user and the creation of their calendar, through a hash: nobody finds the account with it.
- **Reading is what tells that a calendar is connected.** `read_at` is written once an hour at most, and it says `connected` for 14 days. A browser sends the header `Sec-Fetch-Mode`: looking at the address does not count.
- **The event says neither when it runs out nor what is left**: a calendar can be hours late.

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

### Default images

A supplement always has an image. `ImageService.url_for` gives its address, and every answer that shows a supplement goes through it, meals and days included:

1. the photo of its owner (`image_key`), in the storage;
2. else the default image they chose (`default_image`);
3. else the automatic one, found from the name, or from the unit when no name matches.

`image_source` says which one it is. A photo and a choice take the place of each other, and removing either goes back to the automatic image.

**They are part of the code, not of the storage.** The catalogue is `src/domain/model/default_image.py`, and the WebP files are in `src/adapters/default_images/files`. They travel in the image of the API, which serves them at `GET /api/v1/default-images/<id>-<hash>.webp`. There is nothing to import after a deployment, nothing to find twice, and an older version comes back with its own images. The hash comes from the content, so browsers keep an image for a year and still see a corrected one at once. `image_key` never holds one of them: replacing a photo deletes the former key, which would delete it for everyone.

**The automatic image is never stored.** `automatic_image` computes it at each read, so it follows the name, and a new image in the catalogue also reaches the supplements that exist. The rules:

- Accents, capitals, punctuation and plurals do not matter, nor do spaces between letters and digits: `Oméga3` is `omega` then `3`.
- The most precise text wins: `Super Whey Masse` finds "whey" and "whey masse", so the second one. Between two that have nothing in common, the first one named wins: `Magnésium + B6` gets magnesium.
- One typing mistake is forgiven from 5 letters on, and two from 10 on, unless the catalogue knows the word as it is typed: "caféine" and "caséine" differ by one letter. The first letter must be right.
- A letter or a number only counts right after the word before it, so `B1` never finds `B12`.

To add an image, follow [`tools/default-images/README.md`](../tools/default-images/README.md). The `id` of an image is saved with the supplements whose owner chose it: never change it. If one is removed, these supplements go back to the automatic image.

## Tests

- `tests/unit`: domain rules and edge cases, with the in-memory implementations of `tests/fakes`. No network, no database.
- `tests/integration`: each endpoint through the API, on real PostgreSQL, S3 and SMTP services.

Tests run in random order (`pytest-randomly`), so they cannot depend on each other. To replay an order, reuse the seed printed at the start: `uv run pytest --randomly-seed=<seed>`.

## Container image

The final stage contains the virtual environment, `src`, `migrations` and `alembic.ini`, without development dependencies. It runs as UID 10001 and works with a read-only filesystem. The CI passes the version through the `APP_VERSION` build argument. `docker compose up` runs this same image, with a read-only filesystem too.
