# Visibility (`rb-visibility`)

Единая обёртка над базами SEO/PPC-видимости доменов, страниц и конкурентов с **бесплатным дефолтом `bukvarix`** и **каскадным дообогащением через платные провайдеры** (`mutagen`, `keysso`, `arsenkin`).

## Принцип «одна функция — сменные провайдеры»

- **По умолчанию (`bukvarix,mutagen,keysso,arsenkin`)**: доменные операции (`domain-keywords`, `domain-competitors`, `keyword-tails`) сначала идут в локальный/ClickHouse `rb-bukvarix` (0 ₽).
- Если `bukvarix` не поддерживает операцию (URL-уровень `page-keywords`/`page-missing`, динамика `up/down/new/lost`, PPC/объявления, Keyword Difficulty `strong`, регион ≠ 213) или не настроен — каскад автоматически переходит к следующему провайдеру.
- Любого провайдера можно выбрать явно: `--provider mutagen`, `--provider keysso`, `--provider arsenkin`.
- Все домены, URL и фразы нормализуются через `rb-keys` (`norm_domain`, `norm_url`, `norm_query`).
- Секреты читаются через `rb-credentials` (`MUTAGEN_API_KEY`, `KEYSSO_API_KEY`, `ARSENKIN_API_KEY`) или передаются явно через DI (`tokens={...}`).

## CLI

```bash
visibility balance --json
visibility domain-keywords example.ru --json                       # bukvarix -> mutagen -> keysso -> arsenkin
visibility domain-keywords example.ru --mode up --provider mutagen --json
visibility domain-competitors example.ru --json
visibility domain-ads example.ru --provider mutagen --json
visibility page-keywords https://example.ru/catalog --json         # auto-cascade: mutagen -> keysso -> arsenkin
visibility page-missing https://example.ru/catalog --json
visibility keyword-tails "купить диван" --json
visibility keyword-difficulty "ремонт квартир" --json
```

## Python / SaaS API

```python
from rb_visibility import VisibilityClient

client = VisibilityClient(providers=["bukvarix", "mutagen", "keysso", "arsenkin"])
resp = client.page_keywords("https://example.ru/catalog")
resp.provider, resp.tried, resp.items[:5]

balances = client.balances(providers=["bukvarix", "mutagen"])
```

## Development

```bash
uv sync
uv run visibility --help
uv run pytest --snapshot-update  # after changing a command's help; review tests/snapshots/help/
```

`pytest` fails below the coverage floor in `pyproject.toml`; `ruff` includes
the security (`S`) rules; the gate also scans the git history for committed
secrets when `gitleaks` is installed (`brew install gitleaks`) and `uv.lock`
for known vulnerabilities when `osv-scanner` is installed (`brew install
osv-scanner`), and says it skipped a scan otherwise. The gate is local and it
is the only gate: run the `[publish] gate_command` of
`.agents/antagor/antagor.toml` (`gate check`) before every commit.

## Release

The version is the git tag (`vX.Y.Z`) — `pyproject.toml` has no `version =`.
Work and releases go through Antagor.

## Install

**On this machine, from a local checkout:**

```bash
uv tool install .
```

**On any other machine (any OS), once this repo is pushed to GitHub — no
PyPI publish needed:**

```bash
uv tool install "rb-visibility @ git+https://github.com/bolandeu/rb-visibility.git@vX.Y.Z"
```

Replace `vX.Y.Z` with the latest release tag (never install a branch). This is also how an AI agent
bootstraps this CLI on a fresh machine/sandbox where it isn't installed
yet.

**Private repo?** The command above is unchanged — `uv` runs git under the
hood, so it authenticates the same way `git clone` does. On a machine
where the install is refused with an auth error, do one of these once:

```bash
gh auth login          # interactive login also sets up git's credential helper
gh auth setup-git      # only needed if gh was logged in with --with-token / in CI
```

or use the SSH form instead of HTTPS:

```bash
uv tool install "rb-visibility @ git+ssh://git@github.com/bolandeu/rb-visibility.git@vX.Y.Z"
```

**Update** an installed copy to the latest commit:

```bash
uv tool upgrade rb-visibility
```

After install, the command `visibility` is available globally, on
macOS, Linux and Windows alike (no shelling out, no hardcoded POSIX paths).

To pick up later architecture changes from the `cli-generator` template
itself, run `copier update` in this repo (requires this repo and the
template to both be git repos).

## Architecture

This project follows a fixed CLI architecture:

- `src/rb_visibility/commands/` — argument parsing only, no business logic.
- `src/rb_visibility/core/` — the real logic and the errors.
- `src/rb_visibility/output/` — human (`rich`) and `--json` rendering.

Run `visibility doctor` to check what the CLI needs to run, and
`visibility --help` for the full command surface. Every command supports
`--json` for machine/agent consumption; errors are structured (`error.code`,
fixed exit codes, `error.action` telling you what to do next) and go to
stderr in human mode, so stdout is always safe to pipe.
