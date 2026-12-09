# Gitea Agent Rules — kimi-code-gray-pc

This document defines how the Kimi Code agent `kimi-code-gray-pc` creates, connects and
synchronizes repositories on the local Gitea server. It intentionally contains no passwords,
access tokens or private-key contents. Credentials remain in the user's separate local secret
store, outside this repository.

Server/API repository creation and a `main` push were verified on 2026-12-08. The GCM/OAuth
behavior below comes from the user-supplied rules and was not independently re-verified by
this agent.

## 1. Scope and identity

- Use the local Gitea only; other Git hosts are outside this document.
- Gitea username: `kimi-code-gray-pc`.
- Commit email: `kimi-code-gray-pc@gitea.local`.
- Always configure this repository-local identity before committing so history identifies the
  agent and computer.
- Keep working projects in the `caradat` organization. Use `kimi-code-gray-pc/...` only for
  temporary experiments and checks.

## 2. Server endpoints

- Web / HTTP Git: `http://192.168.1.130:3000`
- SSH Git: `ssh://git@192.168.1.130:2222`
- API: `http://192.168.1.130:3000/api/v1`
- Swagger: `http://192.168.1.130:3000/api/swagger`

The server is local-network-only. Do not publish repositories, tokens, passwords or keys to
external services.

HTTP does not encrypt this traffic. Use it only on the trusted local network. Use SSH when
transport encryption is required.

## 3. Credentials and authorization

### 3.1 Secret storage and environment use

The user's separate credential file contains the web password, access token and SSH-key path.
That file must never be committed, copied into a repository or printed.

For API scripts in Git Bash, provide the token only for the current session/command:

```bash
export GITEA_TOKEN=<value from the local credential store>
```

Do not leave it in shell history, project files, Git remotes, logs or commit messages. Read the
credential from the local secret store at the time of use instead of persisting it in the
repository.

### 3.2 Personal access token

The existing PAT supports API and HTTP Git authorization:

- API header: `Authorization: token ${GITEA_TOKEN}`;
- HTTP Git password together with login `kimi-code-gray-pc`.

Its scopes are `write:repository`, `write:user` and `write:organization`. Creating a personal
repository requires `write:user`; creating an organization repository requires
`write:organization`. A scope-related 403 is an authorization boundary, not a transient error.

### 3.3 OAuth through Git Credential Manager

Git Credential Manager (GCM) can open the Gitea authorization page and obtain a separate OAuth
token. That token is not an SSH key and is not necessarily the PAT above.

After successful authorization GCM normally stores the credentials in Windows Credential
Manager so later fetch/push operations on the same Gitea and account do not require another
interactive login. Do not create another token if the existing mechanism already works.
Re-authorization may be needed after revocation, expiration, account change or insufficient
permissions. Organization/repository permissions still apply.

Before approving a GCM window, verify:

- it appeared after the expected Git operation;
- it belongs to Git Credential Manager and the expected local Gitea at `192.168.1.130:3000`;
- the requested permissions match the task.

A redirect to `http://127.0.0.1:<port>/` is the local GCM OAuth callback, not an external
server. Cancelling a window cancels only that authorization flow; it does not undo an already
completed commit or push. A repeated/stale window can be closed without changing history.

## 4. HTTP repository connection

Do not put login or token into the URL. GCM or the configured credential helper supplies them:

```bash
git clone http://192.168.1.130:3000/caradat/<project>.git
cd <project>
git config user.name "kimi-code-gray-pc"
git config user.email "kimi-code-gray-pc@gitea.local"
```

If Gitea is the only host, name the remote `origin`. If several hosts are used, name it
`gitea` and never overwrite existing remotes silently.

Before adding or changing a remote:

```bash
git remote -v
```

For a project without an existing `origin`:

```bash
git remote add origin http://192.168.1.130:3000/caradat/<project>.git
```

If the remote already exists, inspect it first and change its URL only for a deliberate host
change. For this multi-host repository, the existing `github.com` and `gitverse.ru` remotes are
left unchanged and `gitea` is used for Gitea.

## 5. Optional SSH

The agent's private key already has a known path; do not search the filesystem for it or other
private keys:

```text
C:\Users\Gray\Documents\kimi\tasks\2026-12-05\11-31-33-e9357597\gitea\ssh-keys\kimi-code-gray-pc_ed25519
```

Remote form:

```text
ssh://git@192.168.1.130:2222/caradat/<project>.git
```

Example with the explicitly configured key:

```bash
GIT_SSH_COMMAND="ssh -i C:/Users/Gray/Documents/kimi/tasks/2026-12-05/11-31-33-e9357597/gitea/ssh-keys/kimi-code-gray-pc_ed25519 -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new" git ls-remote origin
```

Never copy a private key into a repository or print its contents. On
`Permission denied (publickey)`, check the key path and port `2222` first; do not respond with
admin actions.

## 6. Creating a repository

Create repositories only when the user requests them.

- Repository name = project name in kebab-case, without spaces.
- One project = one repository.
- Organization: `caradat`.
- Visibility: `private=true`.
- Default branch: `main`.

Check before creating (404 means creation is allowed; 200 means it already exists):

```bash
curl -s -o /dev/null -w "%{http_code}\n" \
  -H "Authorization: token ${GITEA_TOKEN}" \
  "http://192.168.1.130:3000/api/v1/repos/caradat/<project>"
```

Create through the API:

```bash
curl -X POST "http://192.168.1.130:3000/api/v1/orgs/caradat/repos" \
  -H "Authorization: token ${GITEA_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"name":"<project>","private":true,"default_branch":"main"}'
```

A repeated POST for an existing name normally returns 409. Do not recreate or automatically
retry. Read the API `message` on errors and report missing scopes, conflicts or transport
causes to the owner.

## 7. Commits and pushes after a completed stage

After a coherent work stage is complete and its relevant checks pass, stage, commit and push
may proceed without another approval question, subject to all conditions below.

Before committing:

1. Configure repository-local identity:

   ```bash
   git config user.name "kimi-code-gray-pc"
   git config user.email "kimi-code-gray-pc@gitea.local"
   ```

2. Inspect `git status`, `git diff` and the current branch.
3. Stage only files belonging to the stage (`git add <stage-files>`). Do not use `git add .`
   indiscriminately and never include unrelated user changes or untracked artifacts blindly.
4. Check for tokens, passwords, private keys, credential-bearing URLs and secret credential
   files. `gitea-agent-credentials-*.md` must never be committed.
5. Do not commit incomplete work or work whose relevant checks fail.
6. Use one logical change per commit with a meaningful English subject and description unless
   the user explicitly requests another language.
7. Review `git diff --cached` and `git diff --cached --check` before committing.

Before pushing:

1. Verify the current branch, target remote and content of the latest commit.
2. Push `main` through the configured remote:

   ```bash
   git push <remote> main
   ```

   For initial publication, `git push -u <remote> main` also records upstream tracking.
3. Verify that the remote branch points to the local commit:

   ```bash
   git rev-parse main
   git ls-remote <remote> refs/heads/main
   ```

Report authentication or transport errors instead of retrying indefinitely.

Forbidden without a separate direct owner instruction:

- force-push to `main`;
- amend or rewrite history;
- admin actions or creating other users;
- modifying repositories outside `caradat`.

`GET /api/v1/admin/*` returning 403 is the expected permissions boundary, not something to
bypass.

## 8. Common errors

| Symptom | Meaning | Action |
|---|---|---|
| `token does not have at least one of required scope(s)` | Token lacks required scope | Identify the required scope and report it to the owner |
| `409 Conflict` during creation | Repository name already exists | Inspect the existing repository; do not recreate it |
| `Permission denied (publickey)` | Wrong SSH key or port | Check `-i <key>` and port `2222` |
| `403` on `/api/v1/admin/*` | No admin permission | Stay within the granted permissions |
| `Authentication failed` over HTTP | Missing or wrong credentials | Use GCM or PAT as password through the credential mechanism |

## 9. Quick start for an existing project

```bash
git clone http://192.168.1.130:3000/caradat/<project>.git
cd <project>
git config user.name "kimi-code-gray-pc"
git config user.email "kimi-code-gray-pc@gitea.local"
# Complete a coherent stage and its relevant checks
git add <only-stage-files>
git diff --cached --check
git commit -m "Describe the completed stage"
git push <remote> main
```

For a new project, first create the private repository through the API in section 6, then add
the remote without credentials in its URL.

## 10. Maintaining agent rule documents

When the owner asks for Git/server documentation:

1. Name the public rules file `gitea-agent-rules-<agent>-<pc>.md` (for this agent,
   `gitea-agent-rules-kimi-code-gray-pc.md`).
2. Keep credentials only in the separate secret file
   `gitea-agent-credentials-<agent>-<pc>.md`. Never commit that file. The public rules file
   must contain no token, password or private-key contents.
3. Preserve this structure: identity, server, authorization, HTTP/SSH connection, repository
   creation, commits/push, common errors and quick start.
4. Use explicit absolute paths for known key files; do not make the agent search for them.
5. Verify new commands on the server before documenting them, or mark them as not verified.
6. Show documentation changes to the owner and do not modify other owners' rule documents
   without being asked.
