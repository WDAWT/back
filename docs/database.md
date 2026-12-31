# Database

PostgreSQL 18. Only Alembic migrations change the schema.

```mermaid
erDiagram
    users ||--o{ refresh_tokens : "logs in with"
    users ||--o{ supplements : "takes"
    users ||--o{ notifications : "receives"
    users ||--o| restock_calendars : "reads its restocks in"
    supplements ||--|{ doses : "is taken at"
    supplements ||--o{ restocks : "is bought in"
    supplements |o--o{ notifications : "is the subject of"
    users |o--o{ foods : "adds"
    users ||--o{ meals : "creates"
    users ||--o{ diet_days : "creates"
    meals ||--o{ meal_foods : "contains"
    foods ||--o{ meal_foods : "is eaten in"
    meals ||--o{ meal_supplements : "contains"
    supplements ||--o{ meal_supplements : "is taken in"
    diet_days ||--o{ diet_day_meals : "contains"
    meals ||--o{ diet_day_meals : "is planned in"
    users ||--o{ email_links : "receives"
    users |o--o{ feedback_posts : "writes"
    users ||--o{ feedback_votes : "gives"
    feedback_posts ||--o{ feedback_votes : "gets"
    users ||--o{ health_entries : "fills in"
    users ||--o{ workouts : "creates"
    workouts ||--o{ workout_tasks : "is made of"
    workout_tasks ||--o{ workout_exercises : "contains"
    workout_exercises ||--o{ workout_sets : "is done in"
    workouts |o--o{ diet_days : "is planned in"
    users ||--o{ exercises : "trains with"
    exercises ||--o{ workout_exercises : "is planned in"
    users ||--o{ workout_logs : "validates"
    workouts |o--o{ workout_logs : "is validated in"
    workout_logs ||--o{ workout_log_exercises : "contains"
    exercises ||--o{ workout_log_exercises : "is done in"
    workout_log_exercises ||--o{ workout_log_sets : "is done in"
    users ||--o{ charts : "looks at"
    charts ||--o{ chart_exercises : "shows"
    exercises ||--o{ chart_exercises : "is shown in"
    users ||--o{ health_charts : "looks at"

    users {
        uuid id PK
        varchar email UK
        varchar username UK
        varchar password_hash
        varchar[] roles
        varchar avatar_key "optional"
        varchar background_key "optional"
        boolean restock_reminders_enabled
        varchar health_frequency
        boolean health_shared
        boolean restock_emails_enabled
        smallint restock_email_days
        varchar language
        timestamptz email_verified_at "optional"
        timestamptz created_at
        timestamptz updated_at
    }
    refresh_tokens {
        uuid id PK
        uuid user_id FK
        varchar token_hash UK
        timestamptz expires_at
        timestamptz revoked_at "optional"
        timestamptz created_at
    }
    supplements {
        uuid id PK
        uuid owner_id FK
        varchar name
        varchar description "optional"
        varchar image_key "optional"
        varchar default_image "optional"
        varchar purchase_url "optional"
        varchar affiliate_code "optional"
        varchar strength "optional"
        varchar dose_unit
        varchar timing "optional"
        numeric energy_kcal "optional"
        numeric carbs "optional"
        numeric protein "optional"
        numeric fiber "optional"
        numeric fat "optional"
        timestamptz restock_emailed_at "optional"
        timestamptz created_at
        timestamptz updated_at
    }
    restock_calendars {
        uuid user_id PK, FK
        varchar token UK
        timestamptz read_at "optional"
        date file_date "optional"
        timestamptz created_at
    }
    doses {
        uuid supplement_id PK, FK
        date starts_on PK
        numeric dose_amount
        smallint intakes_per_day
        varchar[] weekdays
        smallint days_per_week
    }
    restocks {
        uuid id PK
        uuid supplement_id FK
        date purchased_on
        numeric quantity
        timestamptz reminded_at "optional"
        timestamptz created_at
    }
    notifications {
        uuid id PK
        uuid user_id FK
        uuid supplement_id FK "optional"
        varchar title
        varchar description
        timestamptz created_at
        timestamptz read_at "optional"
    }
    foods {
        uuid id PK
        uuid owner_id FK "optional"
        varchar ciqual_code UK "optional"
        varchar name
        varchar name_en "optional"
        varchar search_text
        varchar unit
        numeric energy_kcal
        numeric carbs
        numeric protein
        numeric fiber "optional"
        numeric fat
        numeric piece_weight "optional"
        timestamptz created_at
        timestamptz updated_at
    }
    meals {
        uuid id PK
        uuid owner_id FK
        varchar name
        varchar description "optional"
        timestamptz created_at
        timestamptz updated_at
    }
    meal_foods {
        uuid meal_id PK, FK
        uuid food_id PK, FK
        smallint position
        numeric quantity
        numeric pieces "optional"
    }
    meal_supplements {
        uuid meal_id PK, FK
        uuid supplement_id PK, FK
        smallint position
        numeric quantity
    }
    diet_days {
        uuid id PK
        uuid owner_id FK
        varchar name
        varchar description "optional"
        smallint position
        varchar kind
        uuid workout_id FK "optional"
        time workout_time "optional"
        timestamptz created_at
        timestamptz updated_at
    }
    diet_day_meals {
        uuid diet_day_id PK, FK
        time meal_time PK
        uuid meal_id PK, FK
    }
    email_links {
        uuid id PK
        uuid user_id FK
        varchar purpose
        varchar token_hash UK
        timestamptz expires_at
        timestamptz revoked_at "optional"
        timestamptz created_at
    }
    daily_emails {
        date day PK
        smallint sent
    }
    feedback_posts {
        uuid id PK
        uuid author_id FK "optional"
        varchar category
        varchar title
        varchar description
        varchar status
        varchar decline_reason "optional"
        timestamptz created_at
        timestamptz updated_at
    }
    feedback_votes {
        uuid post_id PK, FK
        uuid user_id PK, FK
        timestamptz created_at
    }
    health_entries {
        uuid id PK
        uuid owner_id FK
        varchar period
        date starts_on
        numeric weight_kg "optional"
        smallint sleep_minutes "optional"
        smallint sleep_quality "optional"
        smallint digestion_quality "optional"
        smallint stress_level "optional"
        smallint pain_level "optional"
        smallint fatigue_level "optional"
        boolean has_soreness "optional"
        varchar soreness_areas "optional"
        varchar notes "optional"
        timestamptz created_at
        timestamptz updated_at
    }
    workouts {
        uuid id PK
        uuid owner_id FK
        varchar name
        varchar description "optional"
        timestamptz created_at
        timestamptz updated_at
    }
    workout_tasks {
        uuid id PK
        uuid workout_id FK
        smallint position
        varchar method
        smallint rounds "optional"
        smallint rest_seconds "optional"
    }
    workout_exercises {
        uuid id PK
        uuid task_id FK
        smallint position
        uuid exercise_id FK
        varchar name "until v0.8"
    }
    workout_sets {
        uuid exercise_id PK, FK
        smallint position PK
        numeric weight_kg "optional"
        smallint reps
        smallint reps_max "optional"
        smallint rest_seconds "optional"
    }
    exercises {
        uuid id PK
        uuid owner_id FK
        varchar name UK
        varchar muscle "optional"
        boolean hidden
        timestamptz created_at
        timestamptz updated_at
    }
    workout_logs {
        uuid id PK
        uuid owner_id FK
        uuid workout_id FK "optional"
        varchar workout_name
        date done_on
        timestamptz created_at
        timestamptz updated_at
    }
    workout_log_exercises {
        uuid id PK
        uuid log_id FK
        uuid exercise_id FK
        smallint task_position
        smallint position
        varchar method
    }
    workout_log_sets {
        uuid log_exercise_id PK, FK
        smallint position PK
        numeric weight_kg "optional"
        smallint reps
    }
    charts {
        uuid id PK
        uuid owner_id FK
        smallint position
        varchar name "optional"
        jsonb settings
        timestamptz created_at
        timestamptz updated_at
    }
    chart_exercises {
        uuid chart_id PK, FK
        uuid exercise_id PK, FK
        smallint position
    }
    health_charts {
        uuid id PK
        uuid owner_id FK
        smallint position
        varchar name "optional"
        jsonb settings
        timestamptz created_at
        timestamptz updated_at
    }
```

## Conventions

- **Required by default.** A column accepts `NULL` only when it is marked optional.
- **Identifiers** are random UUIDs (version 4), generated by the application. They appear in public URLs, so they reveal neither the number of accounts nor their creation date.
- **Moments** are `timestamptz`, in UTC. **Days** (`purchased_on`, `starts_on`, `day`, `file_date`, `done_on`) are `date`, in `Europe/Paris`. **Times of the day** (`meal_time`, `workout_time`) are `time`: 08:00 is 08:00 wherever the user lives.
- **The application writes every value**, default values and dates included, so tables have no `DEFAULT`. The rules stay in the domain, and tests control the clock. The only exceptions are the settings added to `users` after its creation (`health_frequency`, `health_shared`, `restock_emails_enabled`, `restock_email_days` and `language`), `kind` in `diet_days` and `weekdays` in `doses`: during the deployment that adds them, the previous version still creates accounts, days and doses without knowing them.
- **Constraints** repeat the rules that protect the data, in case a bug lets a wrong value through. The API checks them first, to answer with a clear error, except uniqueness: only the database can guarantee it.
- **Deleting** a row deletes every row that depends on it (`ON DELETE CASCADE`): a deleted food leaves the meals, and a deleted meal leaves the days. Three exceptions (`ON DELETE SET NULL`): the posts of a deleted account lose their author, see [`feedback_posts`](#feedback_posts), and the days and the logs of a deleted workout lose it, see [`diet_days`](#diet_days) and [`workout_logs`](#workout_logs). An exercise that a workout or a log contains cannot be deleted, see [`exercises`](#exercises). The application deletes the images from the storage.
- **Foreign keys** all have an index: PostgreSQL does not create one, and a cascade would read the whole table. A unique constraint that starts with the key provides it. At this size, nothing else needs one.
- **Names** of constraints and indexes follow one pattern: `pk_users`, `uq_users_email`, `fk_supplements_owner_id_users`, `ck_restocks_quantity_positive`, `ix_restocks_supplement_id`. Migrations can then refer to them, and the API knows which rule was broken.

## Tables

### `users`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier, used in URLs and image keys |
| `email` | `varchar(254)` | unique, lowercase | Login. Never public. 254 is the longest valid address. |
| `username` | `varchar(30)` | at least 3 characters, unique ignoring case | Public name |
| `password_hash` | `varchar(255)` | | Argon2 hash, which contains its own salt and settings |
| `roles` | `varchar(20)[]` | at least one, only `user` and `admin` | Permissions, `{user}` for a new account |
| `avatar_key` | `varchar(255)` | optional | Key of the profile picture in the storage |
| `background_key` | `varchar(255)` | optional | Key of the background picture |
| `restock_reminders_enabled` | `boolean` | | Whether the user wants reminders, `false` for a new account |
| `health_frequency` | `varchar(20)` | `daily` or `weekly`, `daily` by default | How often the user fills in a health entry |
| `health_shared` | `boolean` | `true` by default | Whether the other members can read the health entries, all of them, past and future |
| `restock_emails_enabled` | `boolean` | `false` by default, `true` only with a confirmed address | Whether the user wants an e-mail when it is time to buy more, see [Restock e-mails](#restock-e-mails) |
| `restock_email_days` | `smallint` | from 8 to 365, `30` by default | A supplement is to buy again when it runs out in this many days, or fewer. One threshold for all of them |
| `language` | `varchar(2)` | `fr` or `en`, `fr` by default | Language of these e-mails and of the calendar: no request says it when they leave |
| `email_verified_at` | `timestamptz` | optional | When the owner first used a link received at `email`. Empty until then, and for the accounts created before v0.3. |
| `created_at`, `updated_at` | `timestamptz` | | Creation and last change |

`Alice` and `alice` are the same username, but the site shows it as it was typed: the unique index is on `lower(username)`.

### `refresh_tokens`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier |
| `user_id` | `uuid` | references `users`, index | Who is logged in |
| `token_hash` | `varchar(64)` | unique | SHA-256 of the token. The token itself is never stored. |
| `expires_at` | `timestamptz` | | 30 days after `created_at`. Each use gives a new token, so a user who comes back within 30 days stays logged in. |
| `revoked_at` | `timestamptz` | optional | Set when the token is used, on logout and on password change |
| `created_at` | `timestamptz` | | Creation |

SHA-256 is enough here, unlike for a password: the token is long and random, so it cannot be guessed.

A revoked token is refused, and its row stays until it expires. Expired rows are deleted when their user logs in or gets a new token.

### `supplements`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier, used in URLs and image keys |
| `owner_id` | `uuid` | references `users`, index | Who takes it, and who can change it |
| `name` | `varchar(100)` | not empty | Name of the product |
| `description` | `varchar(2000)` | optional | Free text about the product |
| `image_key` | `varchar(255)` | optional | Key of the photo of its owner in the storage |
| `default_image` | `varchar(50)` | optional | `id` of the image its owner chose among [those of the site](architecture.md#default-images). `image_key` wins over it. When both are empty, the name finds an image, which is not stored. No constraint on its value: the catalogue is in the code, and an unknown one counts as empty. |
| `purchase_url` | `varchar(2048)` | optional, starts with `http://` or `https://` | Where to buy it. Shown to everyone, so a `javascript:` link would be a security flaw. |
| `affiliate_code` | `varchar(100)` | optional | Code to give when buying it |
| `strength` | `varchar(100)` | optional | Description such as "400 mg per capsule", used in no calculation |
| `dose_unit` | `varchar(20)` | `capsule`, `tablet`, `gram`, `milliliter`, `scoop`, `drop` or `sachet` | Unit of both the doses and the restocks |
| `timing` | `varchar(200)` | optional | Free text such as "au réveil et au coucher" |
| `energy_kcal`, `carbs`, `protein`, `fat` | `numeric(10,3)` | optional, at least 0, all four or none | What it brings, see [Nutrition](#nutrition) |
| `fiber` | `numeric(10,3)` | optional, at least 0, only with the four others | The same. Labels do not always give it. |
| `restock_emailed_at` | `timestamptz` | optional | When an e-mail said to buy it again. Emptied above the threshold, so that each time it reaches the threshold causes one e-mail only. Never shown. |
| `created_at`, `updated_at` | `timestamptz` | | Creation and last change |

### `doses`

The history of the doses of a supplement. Changing the dose adds a row, so that the days already past keep the dose they were taken with.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `supplement_id` | `uuid` | primary key with `starts_on`, references `supplements` | What is taken |
| `starts_on` | `date` | primary key with `supplement_id` | First day of this dose |
| `dose_amount` | `numeric(10,3)` | greater than 0 | Quantity per intake, in `dose_unit` |
| `intakes_per_day` | `smallint` | at least 1 | Number of intakes on a day it is taken. The API refuses more than 100. |
| `weekdays` | `varchar(10)[]` | from 1 to 7 of `monday` … `sunday` | The days it is taken, in the order of the week. Every day if the user does not say |
| `days_per_week` | `smallint` | from 1 to 7 | How many they are. v0.7 still reads and writes it while v0.8 is being deployed, so a later version can remove it. |

- The current dose is the latest one. It is the only one the API shows.
- A supplement always has at least one dose, created with it. The first one also applies to the days before it, for a purchase made earlier.
- A new dose always starts today. Changing it again on the same day replaces it, so there is one dose per day at most. A mistake corrected on a later day still counts for the days in between.
- Until v0.8, a dose only said how many days it was taken. The migration chose the first ones from Monday, those that the site already drew: 3 days became Monday, Tuesday and Wednesday.
- When `days_per_week` is not the number of `weekdays`, v0.7 wrote the dose. Its days are then the first ones too, until the next change writes both.
- The unit cannot change once a restock exists or a meal uses the supplement. Before that, changing it erases the previous doses and the nutrition, which were counted in the old unit.

### `restocks`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier, used to delete a wrong entry |
| `supplement_id` | `uuid` | references `supplements`, index | What was bought |
| `purchased_on` | `date` | never in the future, checked by the application because "today" changes | Day of the purchase |
| `quantity` | `numeric(10,3)` | greater than 0 | Quantity bought, in `dose_unit` |
| `reminded_at` | `timestamptz` | optional | When the reminder was created. Empty until then, so that each restock gets one reminder only. |
| `created_at` | `timestamptz` | | Tells which restock was entered last |

### `restock_calendars`

The address where the calendar of a user reads what to buy again. A user has one at most, created when they turn on the restock e-mails for the first time.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `user_id` | `uuid` | primary key, references `users` | Whose restocks it shows |
| `token` | `varchar(64)` | unique, at least 32 characters | The secret part of the address. Changing it stops the former address. |
| `read_at` | `timestamptz` | optional | When a calendar last read the address, to the nearest hour. Emptied with a new `token` |
| `file_date` | `date` | optional | Day of the event in the last file downloaded, to know when it is not right any more |
| `created_at` | `timestamptz` | | Creation |

- The token is readable, unlike those of the other tables: every e-mail and the settings contain the address again. Whoever reads it only finds the list of what to buy, so it opens nothing else.
- The event itself is never stored: it is computed when a calendar reads it.
- The row stays when the e-mails are turned off. The calendar is then empty, and it fills in again if they come back.

### `notifications`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier |
| `user_id` | `uuid` | references `users`, index with `created_at` | Who receives it |
| `supplement_id` | `uuid` | optional, references `supplements`, index | Gives access to the purchase link and the affiliate code |
| `title` | `varchar(200)` | not empty | Text of the notification, in French |
| `description` | `varchar(1000)` | not empty | Details, in French |
| `created_at` | `timestamptz` | | Creation, used to sort the list |
| `read_at` | `timestamptz` | optional | Empty while the notification is unread |

The index on `user_id` and `created_at` serves the list of a user, from newest to oldest.

### `foods`

A food without an owner comes from the catalogue, and everyone finds it. A food with an owner was added by this user, and only their search finds it.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier |
| `owner_id` | `uuid` | optional, references `users`, index | Who added it. Empty for the catalogue |
| `ciqual_code` | `varchar(10)` | optional, unique | Official code, to update the catalogue without a duplicate |
| `name` | `varchar(200)` | not empty | Name in French, or as its owner typed it. The API accepts 100 characters; the longest name of the catalogue has 191. |
| `name_en` | `varchar(200)` | optional | English name, for the catalogue only |
| `search_text` | `varchar(500)` | | Both names in lowercase, without accents or punctuation |
| `unit` | `varchar(20)` | `gram` or `milliliter` | The values are for 100 g or 100 ml |
| `energy_kcal` | `numeric(10,3)` | from 0 to 900 | Calories. Pure fat has 900: more is often a value in kJ. |
| `carbs`, `protein`, `fat` | `numeric(10,3)` | from 0 to 100 | In grams |
| `fiber` | `numeric(10,3)` | optional, from 0 to 100 | In grams. Empty when it is unknown |
| `piece_weight` | `numeric(10,3)` | optional, greater than 0 | What one piece usually weighs, such as an egg, in the `unit`. Only a suggestion: changing it changes no meal |
| `created_at`, `updated_at` | `timestamptz` | | Creation and last change |

- A `CHECK` requires either `owner_id` or `ciqual_code`, never both.
- The unit cannot change once a meal uses the food.
- The catalogue is the Ciqual table 2025 of Anses. A migration fills it from [`migrations/data`](../migrations/data/README.md), and the API never changes it.
- The weight of a piece is known for 118 foods of the catalogue, from the tables of the USDA. Users can give it to their own foods.

### `meals`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier, used in URLs |
| `owner_id` | `uuid` | references `users`, index | Who can change it |
| `name` | `varchar(100)` | not empty | Name of the meal |
| `description` | `varchar(2000)` | optional | Free text such as the recipe |
| `created_at`, `updated_at` | `timestamptz` | | Creation and last change |

### `meal_foods` and `meal_supplements`

What a meal is made of. Both tables have the same shape, except for the pieces.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `meal_id` | `uuid` | primary key with the next one, references `meals` | The meal |
| `food_id` or `supplement_id` | `uuid` | primary key with the previous one, references `foods` or `supplements`, index | What it contains |
| `position` | `smallint` | at least 1 | Keeps the order the user chose |
| `quantity` | `numeric(10,3)` | greater than 0 | In the `unit` of the food, even when it was counted, or the `dose_unit` of the supplement |
| `pieces` | `numeric(10,3)` | optional, greater than 0, only in `meal_foods` | How many pieces make this quantity. Empty when it was weighed |

- Three eggs of 50 g are a `quantity` of 150 and 3 `pieces`. What one of them weighs in this meal is the quantity divided by the pieces.
- The same food or supplement appears once in a meal: its quantity changes instead.
- The application only lets a user put in a meal the catalogue, their own foods and their own supplements. It also requires at least one of them. A meal can still become empty, when everything it contained is deleted.
- A supplement in a meal does not change its stock, which still follows the dose.

### `diet_days`

A day of meals, of training, or of both.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier, used in URLs |
| `owner_id` | `uuid` | references `users`, index | Who can change it |
| `name` | `varchar(100)` | not empty | Name of the day, such as "Journée ON" |
| `description` | `varchar(2000)` | optional | Free text such as when to follow it |
| `position` | `smallint` | at least 1 | The order the user chose |
| `kind` | `varchar(20)` | `diet`, `diet_and_training` or `training`, `diet` by default | What the day is made of |
| `workout_id` | `uuid` | optional, references `workouts`, index | The workout of the day. Empties when the workout is deleted. |
| `workout_time` | `time` | with `diet_and_training` and `training` only, where it is required | When it is done |
| `created_at`, `updated_at` | `timestamptz` | | Creation and last change |

- A day has no date: it is a model that the user follows again, not a diary.
- A `CHECK` refuses a workout or its time in a `diet` day, and a day of another kind without a time. An empty `workout_id` with a time therefore means that the workout was deleted.
- The application only accepts the workouts of the owner of the day. It requires a workout when the kind is chosen, and refuses the meals of a `training` day.

### `diet_day_meals`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `diet_day_id` | `uuid` | primary key with the two others, references `diet_days` | The day |
| `meal_time` | `time` | primary key with the two others | When it is eaten. The meals are shown in this order. |
| `meal_id` | `uuid` | primary key with the two others, references `meals`, index | What is eaten |

The same meal can come back at another time, and two meals can have the same time. The application only accepts the meals of the owner of the day, and at least one unless the day is for training only.

### `workouts`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier, used in URLs |
| `owner_id` | `uuid` | references `users`, index | Who can change it |
| `name` | `varchar(100)` | not empty | Name of the workout, such as "Push" |
| `description` | `varchar(2000)` | optional | Free text |
| `created_at`, `updated_at` | `timestamptz` | | Creation and last change |

A workout is a program to follow again. What was really lifted is in [`workout_logs`](#workout_logs), and never changes it. The same one can be in several days.

### `workout_tasks`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier |
| `workout_id` | `uuid` | references `workouts`, unique with `position` | The workout |
| `position` | `smallint` | at least 1 | The order of the tasks |
| `method` | `varchar(20)` | `classic`, `top_set`, `drop_set`, `bi_set`, `superset` or `circuit` | The training method |
| `rounds` | `smallint` | from 1 to 50, required for a group and forbidden otherwise | How many times the exercises follow each other |
| `rest_seconds` | `smallint` | from 0 to 3600, required for a group and forbidden otherwise | Rest at the end of each round |

A **group** is a `bi_set`, a `superset` or a `circuit`: several exercises follow each other without rest.

### `workout_exercises`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier |
| `task_id` | `uuid` | references `workout_tasks`, unique with `position` | The task |
| `position` | `smallint` | at least 1 | The order in a group |
| `exercise_id` | `uuid` | references `exercises`, index | What to do |
| `name` | `varchar(100)` | not empty | A copy of the name of the exercise, that nothing reads any more. v0.6 still reads it while v0.7 is being deployed, so a later version can remove it. |

### `workout_sets`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `exercise_id` | `uuid` | primary key with `position`, references `workout_exercises` | The exercise |
| `position` | `smallint` | primary key with `exercise_id`, at least 1 | The order of the sets |
| `weight_kg` | `numeric(10,3)` | optional, greater than 0 | Empty at bodyweight |
| `reps` | `smallint` | from 1 to 1000 | Repetitions, or the start of a range such as 8-12 |
| `reps_max` | `smallint` | optional, greater than `reps`, at most 1000 | The end of the range |
| `rest_seconds` | `smallint` | optional, from 0 to 3600 | Rest after this set. Empty in a group |

The same tables hold every method. The application checks what each one is made of, because a `CHECK` cannot count the rows of another table:

| `method` | Exercises | Sets of each exercise | Rest |
|---|---|---|---|
| `classic` | 1 | 1 to 50 | after each set |
| `top_set` | 1 | 2 to 50: the first one is the top set, the others are the back-off sets | after each set |
| `drop_set` | 1 | 2 to 50 | after each set |
| `bi_set`, `superset` | 2 | 1, done again at each round | after both exercises |
| `circuit` | 2 to 20 | 1, done again at each round | at the end of a round |

- A workout has 1 to 50 tasks.
- The top set is always the first one, so there cannot be two of them.
- A drop set whose weight does not go down is accepted: only the front end warns.

### `exercises`

What each member trains with. An exercise belongs to them, and not to a workout: it outlives the workouts, and everything they lifted with it stays together.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier |
| `owner_id` | `uuid` | references `users`, index | Whose it is |
| `name` | `varchar(100)` | not empty, unique in the list of its owner ignoring case | What they call it, such as "Développé couché" |
| `muscle` | `varchar(20)` | optional, `chest`, `back`, `shoulders`, `traps`, `biceps`, `triceps`, `forearms`, `abs`, `quads`, `hamstrings`, `glutes`, `calves` or `other` | The main one, which every set counts for. Empty until the owner says it |
| `hidden` | `boolean` | | Whether the owner removed it from their list. Its history stays, and its name is free again |
| `created_at`, `updated_at` | `timestamptz` | | Creation and last change |

- The migration that creates the table makes one exercise of each name that a member had typed in their workouts, whatever its case.
- An exercise that a workout or a log contains cannot be deleted (`NO ACTION`): the application hides it when it was already done, and refuses when a workout still contains it. The constraint is `DEFERRABLE INITIALLY DEFERRED`: it is checked at the end of the transaction, because deleting an account deletes the exercises and what contains them, in any order.
- The unique index only covers the exercises of the list (`WHERE NOT hidden`). Someone who deletes "Pull-up" for the back, then creates "Pull-up" for the biceps, has two exercises: what was already lifted stays with the back.
- Merging two exercises moves the workouts, the logs and the charts of one to the other, then deletes it.

### `workout_logs`

A validated workout: what a member really did on a day.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier |
| `owner_id` | `uuid` | references `users`, index with `done_on` | Who did it, and the only one who can read it |
| `workout_id` | `uuid` | optional, references `workouts`, index | The workout they followed. Empties when it is deleted. |
| `workout_name` | `varchar(100)` | not empty | Its name on that day. A workout renamed or deleted later does not change what was done. |
| `done_on` | `date` | from 2000 to today, checked by the application because "today" changes | The day. There can be several logs on the same one. |
| `created_at`, `updated_at` | `timestamptz` | | Creation and last change. Of two logs of the same day, the one saved last comes last |

The index on `owner_id` and `done_on` serves the history, from the newest to the oldest, and the period of the charts.

### `workout_log_exercises`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier |
| `log_id` | `uuid` | references `workout_logs`, unique with `task_position` and `position` | The log |
| `exercise_id` | `uuid` | references `exercises`, index | What was done |
| `task_position` | `smallint` | at least 1 | The task. The exercises of a group share it |
| `position` | `smallint` | at least 1 | The order in the task |
| `method` | `varchar(20)` | the same values as in `workout_tasks` | The training method on that day. The workout can change its own later |

### `workout_log_sets`

One row for each set that was done. In a group, one for each round.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `log_exercise_id` | `uuid` | primary key with `position`, references `workout_log_exercises` | The exercise |
| `position` | `smallint` | primary key with `log_exercise_id`, at least 1 | The order of the sets. With `top_set`, the first one is the top set and the others are the back-off sets |
| `weight_kg` | `numeric(10,3)` | optional, greater than 0 | Empty at bodyweight |
| `reps` | `smallint` | from 1 to 1000 | What was really done, never a range |

- What was skipped has no row. A log therefore has fewer sets than the workout when a set was missed, and more when one was added.
- The records, the last performance and the numbers of the charts are computed at each read, never stored: correcting or deleting a log corrects them all. See [Training](#training).
- Five years with five workouts a week make about 1,300 logs, 8,000 exercises and 30,000 sets for one member, a few megabytes.

### `charts`

What a member wants to see of their training. The numbers are never stored.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier |
| `owner_id` | `uuid` | references `users`, index | Whose it is, and the only one who can read it |
| `position` | `smallint` | at least 1 | The order the owner chose |
| `name` | `varchar(100)` | optional, not empty | Empty when the front end writes one from the settings |
| `settings` | `jsonb` | | The muscles, the methods, the indicators, the period, the colors and so on |
| `created_at`, `updated_at` | `timestamptz` | | Creation and last change |

- The database never searches in `settings`: it is always read and written whole, and only the application knows what it contains. A setting that is missing has its default value, so adding one takes no migration.
- The workouts chosen for a chart are in `settings` by their name, like in `workout_logs`: they can be deleted.

### `chart_exercises`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `chart_id` | `uuid` | primary key with `exercise_id`, references `charts` | The chart |
| `exercise_id` | `uuid` | primary key with `chart_id`, references `exercises`, index | An exercise it shows |
| `position` | `smallint` | at least 1 | The order the owner chose |

The exercises have a table of their own, and not a place in `settings`: a chart cannot refer to one that does not exist, and an exercise that is deleted leaves it (`ON DELETE CASCADE`).

### `email_links`

The links sent by e-mail, to choose a new password or to confirm the address.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier |
| `user_id` | `uuid` | references `users`, index | Who receives it |
| `purpose` | `varchar(20)` | `password_reset` or `email_verification` | What it allows, and nothing else |
| `token_hash` | `varchar(64)` | unique | SHA-256 of the token. The token itself is never stored. |
| `expires_at` | `timestamptz` | | One hour after `created_at` for a password, 24 hours for an address |
| `revoked_at` | `timestamptz` | optional | Set when the link is used or canceled |
| `created_at` | `timestamptz` | | Creation, used to limit the number of links |

- An account receives at most 3 links in one hour and 5 in 24 hours, both purposes together. A new link does not cancel the previous ones: e-mails can arrive late, and in another order.
- Using a link to choose a password cancels every other link of the account. So does correcting the address. Changing the password from the settings cancels the links that would change it again.
- Rows older than 24 hours are deleted when the account gets a new link.

### `daily_emails`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `day` | `date` | primary key | Day in France |
| `sent` | `smallint` | at least 1 | Number of e-mails sent that day, all accounts together |

It refers to no account on purpose: deleting accounts must not give e-mails back. There is one row a day, and none is deleted.

### `feedback_posts`

The ideas and the bugs that members send.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier |
| `author_id` | `uuid` | optional, references `users`, index | Who wrote it. Empties when the account is deleted. |
| `category` | `varchar(20)` | `idea` or `bug` | What it is |
| `title` | `varchar(100)` | not empty | Its title |
| `description` | `varchar(2000)` | not empty | The details |
| `status` | `varchar(20)` | `pending`, `in_progress`, `done` or `declined` | What becomes of it |
| `decline_reason` | `varchar(500)` | optional, only with `declined` | Why an admin declined it |
| `created_at`, `updated_at` | `timestamptz` | | Creation and last change |

When an account is deleted, the application first deletes its `pending` and `declined` posts. The others are the trace of a work that is under way or done, so they stay, without an author.

### `feedback_votes`

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `post_id` | `uuid` | primary key with `user_id`, references `feedback_posts` | What the vote is for |
| `user_id` | `uuid` | primary key with `post_id`, references `users`, index | Who votes. The primary key allows one vote for each. |
| `created_at` | `timestamptz` | | When |

The number of votes is counted when it is read, never stored. The application refuses a vote for one's own post.

### `health_entries`

How a member felt, on a day or during a week.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier, used in URLs |
| `owner_id` | `uuid` | references `users`, unique with `starts_on` and `period` | Who it is about, and the only one who can change it |
| `period` | `varchar(20)` | `day` or `week` | What it covers. It stays the same when the frequency changes. |
| `starts_on` | `date` | a Monday for a week | The day, or the first day of the week |
| `weight_kg` | `numeric(10,3)` | optional, greater than 0, at most 500 | For a week, its average |
| `sleep_minutes` | `smallint` | optional, from 0 to 1440 | Time slept. For a week, the average of a night |
| `sleep_quality`, `digestion_quality` | `smallint` | optional, from 0 to 10 | 10 is the best |
| `stress_level`, `pain_level`, `fatigue_level` | `smallint` | optional, from 0 to 10 | 0 is none |
| `has_soreness` | `boolean` | optional | Whether some muscles are sore |
| `soreness_areas` | `varchar(500)` | optional, not empty, only when `has_soreness` is true | Free text such as "Jambes, bas du dos" |
| `notes` | `varchar(2000)` | optional, not empty | Free text |
| `created_at`, `updated_at` | `timestamptz` | | Creation and last change |

- An entry has at least one answer. An empty column means that the member did not answer, which is not the same as 0.
- The unique constraint allows one entry for each day and each week. Its index also serves the foreign key and the list, from the newest to the oldest.
- The application only accepts a new entry for today and the 6 days before, or for this week and the previous one, depending on `health_frequency`. It checks them because "today" changes.
- Nothing here says who can read an entry: `health_shared` decides for all of them, so none can have a visibility of its own.

### `health_charts`

What a member wants to see of their health entries. The numbers are never stored.

| Column | Type | Constraints | Purpose |
|---|---|---|---|
| `id` | `uuid` | primary key | Identifier |
| `owner_id` | `uuid` | references `users`, index | Whose it is, and the only one who can read it, whatever `health_shared` says |
| `position` | `smallint` | at least 1 | The order the owner chose |
| `name` | `varchar(100)` | optional, not empty | Empty when the front end writes one from the settings |
| `settings` | `jsonb` | | The indicators, the form, the period, the goal, the colors and so on, like in [`charts`](#charts) |
| `created_at`, `updated_at` | `timestamptz` | | Creation and last change |

## Run-out date

The run-out date and the stock left are computed when they are read, never stored: they stay right when a dose or a restock changes.

1. Take the restocks in the order of their purchase dates.
2. Between two purchases, subtract what was taken each day. The stock never goes below 0.
3. At each purchase, add the quantity bought to the stock left.
4. After the last purchase, go on until a day when the supplement is taken and not enough is left. This day is the run-out date.

The stock left today follows the same steps and stops at the end of yesterday. It is exact: nothing is divided.

Each day uses the dose of that day. It takes `dose_amount × intakes_per_day` when it is one of its `weekdays`, and nothing otherwise. The run-out date is therefore always a day when the supplement is taken, never a day off.

| Example | Run-out date |
|---|---|
| 4 capsules a day, 120 bought on January 1 | January 31 |
| The same, then 120 more on January 24, when 28 are left | March 2 |
| 20 g a day from January 1 and 5 g a day from January 8, 500 g bought on January 1 | March 21 |
| 1 capsule on Mondays, Wednesdays and Fridays, 12 bought on Friday, January 1, 2027 | January 29 |

The reminder starts one week before the run-out date. It concerns the restock entered last. Entering a forgotten purchase moves the run-out date, so it allows a new reminder.

## Restock e-mails

They are separate from the reminder above, which keeps its week. The user chooses a threshold in days, and three rules follow:

1. **The list.** A supplement is to buy again when it runs out in `restock_email_days` days, or fewer. It leaves the list once it has been out of stock for more than 30 days: its owner has stopped taking it. Without any purchase, it has no run-out date and is never in the list.
2. **The e-mail.** Every morning, if one of the list has an empty `restock_emailed_at`, an e-mail gives the whole list and fills in the column. A purchase or a smaller dose that brings the supplement above the threshold empties it at once, and a lower threshold the next morning: the next passage then causes another e-mail. Turning the e-mails on again empties it for all of them, so that a single e-mail says everything.
3. **The event.** The calendar shows one event, with what is in the list and was already said by an e-mail. It is 7 days before the first run-out date, and the day after the last e-mail at the earliest: an event in the past would warn nobody.

With a threshold of 30 days, turned on in the evening of December 23:

| Day | What happens | Event |
|---|---|---|
| December 24 | E-mail: omega-3 (out since December 21), vitamin D3 (5 days left), magnesium (25 days left, until January 18) | December 25 |
| December 26 | Omega-3 and vitamin D3 are bought | January 11 |
| December 29 | E-mail: magnesium, and whey, which has just reached 30 days | January 11 |
| January 10 | Magnesium is bought. Whey is left, until January 28 | January 21 |
| January 20 | Whey is bought | none |
| January 24 | E-mail: creatine, until February 23 | February 16 |

A purchase that leaves the supplement in the list causes no new e-mail: only the event moves. Someone who buys 30 days of a product on the day it runs out, with a threshold of 30 days, therefore never leaves the list, and only the calendar warns them. A lower threshold solves it.

## Nutrition

Only the values of the foods and the supplements are stored. The totals of a meal and a day are computed when they are read: correcting a food corrects every meal that uses it.

| Item | What it brings |
|---|---|
| Food | `value × quantity / 100`, whether it was weighed or counted |
| Supplement in `gram` or `milliliter` | `value × quantity / 100` |
| Supplement in any other unit, such as `scoop` | `value × quantity`: its values are those of one unit |
| Supplement without values | nothing |
| Meal | the sum of its foods and supplements |
| Day | the sum of its meals |

Nothing is rounded on the way: the front end rounds once, to show the result. An unknown fibre counts for 0, and `has_unknown_fiber` tells that the total is a minimum.

| Example | Calories | Carbs | Protein | Fibre | Fat |
|---|---|---|---|---|---|
| Rice, 200 g | 310 | 66.4 | 6.62 | 2.8 | 1.4 |
| Chicken, 150 g | 216 | 0 | 46.65 | 0 | 2.7 |
| Green beans, 350 g | 102.9 | 10.5 | 7 | 14 | 0.595 |
| The meal | 628.9 | 76.9 | 60.27 | 16.8 | 4.695 |

## Training

Everything is computed from the logs when it is read. A **method** is here one of `workout_log_exercises`, except that a top set and its back-off sets count as two: 100 kg then 80 kg on the same curve would look like a loss of strength.

| Number | Rule |
|---|---|
| Record | A set heavier than every earlier one of the same exercise with the same method. At bodyweight, with more repetitions. The first time is not a record |
| Last time | The last log, up to a day, that contains the exercise with the same method. To fill in a form, with another method if there is none. What got better only compares with the same method |
| Volume | A number of sets. Each one counts as one for the main muscle of its exercise, whatever its weight, the steps of a drop set included |
| Estimated strength | What could be lifted once, by the formula of Epley: `weight × (1 + reps / 30)`, or the weight itself for one repetition |
| Intensity | The average weight of the sets, in % of the best estimated strength of the exercise up to that day. The sets at bodyweight do not count |

| Example | Estimated strength | Intensity, if it is the best so far |
|---|---|---|
| 60 kg, 5 times | 70 kg | 86% |
| 50 kg, 12 times | 70 kg | 71% |
| 100 kg, once | 100 kg | 100% |

A weight or a number of repetitions only compares with the same exercise and the same method. The curve of a whole exercise therefore follows its heaviest method and leaves the others out. The volume, the intensity and the number of workouts add up over several exercises and methods.

## Health charts

Everything is computed from the health entries when it is read.

- **No answer is never a 0.** It makes no point.
- **A week answers for its seven days**, up to today, except for the days that have an entry of their own with an answer. This only happens around a change of frequency.
- **A point is an entry, a week or a month.** An entry of a week has one point, on its Monday. A week and a month are the average of their days with an answer. The current ones are shown too: an average does not fall because it is not over, unlike a sum.
- **The average, the lowest and the highest** are those of the days of the period with an answer. They are the same whatever a point stands for.
- **The change** is in % since the first point that is not 0.

| Example | By entry | By week | By month |
|---|---|---|---|
| Sleep of the week of December 28: 420 min. Of the week of January 4: 480 min | 420, 480 | 420, 480 | December: 420. January, with 3 days of the first week: 462 |
| Weight of the week of January 4: 80 kg. Of Monday 4: 79 kg. Of Wednesday 6: 78 kg | 79, 78 | 79.571 | 79.571 |

## Why it is built this way

- **`varchar` with a `CHECK` instead of an `ENUM` type** for units and roles: adding or removing a value is a simple change of constraint.
- **`numeric` instead of a floating-point number** for quantities: 0.1 + 0.2 is exactly 0.3, so the run-out date is never off by one day.
- **A separate table for doses** instead of three columns in `supplements`: applying the current dose to the whole stock would announce April 11 instead of March 21 in the last example, and the reminder would come two weeks after the end.
- **The stock left is added to each purchase** instead of counting only the last one: whoever buys at the reminder still has a week of stock. Forgetting it each time would add up, and at the sixth reminder 42 days would really be left instead of 7.
- **A column for each nutrient** instead of a table of nutrients: there are five of them, always read together, and each has its own limits.
- **One table for the catalogue and the foods of the users**: a meal refers to both in the same way.
- **`quantity` stays in grams for a food that is counted**, next to `pieces`, instead of a unit for each row: every total is computed as before, an older version still reads these meals, and correcting the usual weight of an egg does not change what was eaten.
- **`search_text` is written by the application** instead of the `unaccent` extension: nothing to install, and "œuf" does not find "bœuf". The search reads the whole table in a few milliseconds.
- **`supplement_id` is optional in `notifications`**, so that later versions can send other kinds of notifications.
- **One table for both kinds of links**: they have the same life, and their limits count them together.
- **`daily_emails` instead of counting the rows of `email_links`**: these disappear with their account, and not every e-mail contains a link.
- **A table for the calendar instead of columns in `users`**: a calendar reads it with the token alone, writes in it every hour, and never waits for a change of the account.
- **`restock_emailed_at` belongs to the supplement**, and not to a restock like `reminded_at`: a small purchase that leaves it below the threshold must not cause a new e-mail.
- **One table for the days and the weeks**: both ask the same questions, and a member can go from one to the other.
- **A column for each health question** instead of a table of questions: there are nine of them, always read together, and each has its own limits.
- **The same tables for the six training methods** instead of a table for each: only the number of rows and the place of the rest change. A new method is a new value of `method`.
- **One row for an exercise of a group**, repeated `rounds` times, instead of a row for each round: every round is the same.
- **`kind` is stored** instead of guessed from what the day contains: a day can lose all its meals or its workout, and it stays what its owner chose.
- **`diet_days` keeps its name**, even for a day without a meal: renaming it would break the previous version during a deployment.
- **An exercise is a row of its own** instead of a name in each workout: the history of "Développé couché" is the same in every workout, and it survives all of them.
- **A deleted exercise keeps its name and its muscle** instead of giving its history to the next one with this name: the sets already done would count for another muscle, months later.
- **What was done is not linked to a set of the workout**, but to the exercise: the sets of a workout are replaced each time it is edited, and what was lifted must not change with them.
- **`workout_name` and `method` are copied in the logs**: a log says what happened on that day. The name of the exercise is not copied: renaming it corrects it everywhere.
- **One main muscle for each exercise** instead of several with shares: the volume of a muscle stays a number of sets that anyone can count again.
- **`jsonb` for the settings of a chart** instead of a column for each: there are fourteen of them, they only make sense together, and nothing searches in them.
- **The days of a dose are an array** instead of a table: they are always read and written together, seven at most, and nothing refers to one of them.
- **A table for the health charts** instead of a kind of `charts`: they share neither their indicators nor their exercises, and v0.7 keeps reading `charts` without meeting settings it does not know.
- **`status` is a column, without a history**: only the current status is shown. A table of changes can come later without touching this one.
