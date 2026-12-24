# GitHub settings

The settings the delivery relies on. The maintainer applies them, from the root of the repository, once the workflows are on `develop`.

## Branches

| | `develop` | `main` |
|---|---|---|
| Changes | pull requests only | pull requests only |
| Merge method | squash | merge commit |
| Required checks | all the jobs of the pull request | the same |
| Up to date before merging | yes | no: `main` holds merge commits that `develop` never gets |
| Force push and deletion | refused | refused |

No approval is required, because GitHub does not let the author of a pull request approve it.

```bash
gh api --method POST repos/WDAWT/back/rulesets --input .github/rulesets/develop.json
gh api --method POST repos/WDAWT/back/rulesets --input .github/rulesets/main.json
```

The rules apply to everyone, administrators included. To get out of a dead end, disable the ruleset for a moment in Settings → Rules → Rulesets.

## Squash message

The version and the changelog are computed from the commits of `develop`. By default, GitHub names a squash after its commit when the pull request has only one: always use the checked title instead.

```bash
gh api --method PATCH repos/WDAWT/back \
  -f squash_merge_commit_title=PR_TITLE \
  -f squash_merge_commit_message=BLANK \
  -F allow_rebase_merge=false
```

## Image visibility

GitHub creates the image as private on its first publication, and only the website can change it: [package settings](https://github.com/orgs/WDAWT/packages/container/back/settings) → Danger Zone → Change visibility → Public. If Public is greyed out, allow it first in the [settings of the organisation](https://github.com/organizations/WDAWT/settings/packages).

To check it from a computer that is not logged in to `ghcr.io`:

```bash
docker pull ghcr.io/wdawt/back:dev
```
