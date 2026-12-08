---
apply: always
mode: all
---

# Git and Gitea Usage Rules

## Commit preparation and identity

- The user request "Готовимся к коммиту" ("Preparing to commit") means checking current
  changes and writing the commit subject and description in English.
- If another language for the commit subject and description is not explicitly specified,
  they must be in English.
- Before any explicitly authorized commit, configure the repository-local identity:

  ```bash
  git config user.name "kimi-code-gray-pc"
  git config user.email "kimi-code-gray-pc@gitea.local"
  ```

- After a work stage is complete, you may stage the relevant files, create a commit and push
  `main` to `gitea` without asking for repeated approval, provided that:
  - the diff has been reviewed and contains only intended changes and no secrets;
  - relevant checks pass and no known stage-blocking findings remain;
  - the commit represents one logical change and uses a meaningful message;
  - repository-local identity, branch and remote URL have been verified.
- Do not commit or push a partial stage while its implementation or required verification is
  incomplete. Do not rewrite history or force-push without a separate explicit instruction.
- You may use `git status`, `git diff`, and `git log` to analyze changes.
- Based on the analysis, suggest commit message text or use the message already reviewed with
  the user. Keep one logical change per commit.

## Gitea server

- Web / HTTP Git: `http://192.168.1.130:3000`
- SSH Git: `ssh://git@192.168.1.130:2222`
- API: `http://192.168.1.130:3000/api/v1`
- Swagger: `http://192.168.1.130:3000/api/swagger`
- Gitea identity: `kimi-code-gray-pc`
- Project organization: `caradat`
- The server and credentials are local-network only. Do not publish them or use them on
  external services.
- Do not perform admin actions, create users, bypass 403 responses or modify repositories
  outside `caradat` unless the user explicitly authorizes a different target.

## Repository creation

Create repositories only after a direct user instruction. Use the project name in kebab-case,
one repository per project. The `comfyui-lmstudio-bridge` repository is private with `main`
as its default branch.

Sanitized API pattern (replace `<project>` and set `GITEA_TOKEN` locally without writing it
into this document, Git configuration, shell history or logs):

```bash
curl -X POST http://192.168.1.130:3000/api/v1/orgs/caradat/repos \
  -H "Authorization: token ${GITEA_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"name":"<project>","private":true,"default_branch":"main"}'
```

Before creating, check whether the repository already exists. Do not overwrite existing
repositories or repeatedly retry API calls. Read the API `message` field on errors.

## Connecting a local repository

The current repository uses distinct remote names for different hosts. Check them before
adding or changing any remote:

```bash
git remote -v
```

Connect Gitea without embedding credentials in `.git/config`:

```bash
git remote add gitea http://192.168.1.130:3000/caradat/comfyui-lmstudio-bridge.git
```

If `gitea` already exists, inspect its URL instead of blindly replacing it. Existing
`github.com` and `gitverse.ru` remotes must not be overwritten silently.

HTTP pushes use login `kimi-code-gray-pc` and the access token as the password through the
user's credential mechanism. Do not put the token into the remote URL. SSH can be used with
`ssh://git@192.168.1.130:2222/caradat/<project>.git` and the user's configured key via
`GIT_SSH_COMMAND` or their SSH configuration; do not copy private keys into the repository.

## Secrets and safe history

- Never write access tokens, passwords, private keys or real bearer credentials into this
  document, source files, workflow files, commit messages, remote URLs or logs.
- Do not print credentials during API/Git commands or share them outside the local network.
- Prefer environment-provided credentials or the user's credential helper/SSH configuration.
- Inspect `git status` and diffs for accidental secrets before every authorized commit.
- Do not force-push `main` without an explicit owner instruction.
- Push only completed, reviewed and verified stages; confirm `main`, the `gitea` remote and
  staged content before publishing. Use `git push -u gitea main` for the initial publication.
