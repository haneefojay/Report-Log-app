# Contributing to Report Log

Thanks for your interest in improving Report Log. Issues and pull requests are welcome.

## Before you start

- Report Log deliberately stays focused on **Collect → Organise → Track → Resolve**. Please open an issue to discuss larger features before writing code.
- For security issues, follow [SECURITY.md](SECURITY.md) instead of opening an issue.

## Development setup

You need Python 3.12 and [uv](https://docs.astral.sh/uv/). Node.js is only needed if you change styles.

```bash
cp .env.example .env
uv sync
uv run fastapi dev
```

Without Supabase credentials the app runs with an in-memory store, so you can work on the public flow without any external services.

## Making changes

- **Templates and styles:** Tailwind classes are compiled into the committed `app/static/app.css`. After changing classes, run `npm install` once, then `npm run build:css`, and commit the rebuilt file.
- **Database:** never edit an existing migration. Add a new timestamped file to `supabase/migrations/` and keep every function granted only to `service_role`.
- **Tests:** add or update tests in `tests/` for behaviour changes.

## Checks

These run in CI on every pull request:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

## Pull requests

Keep pull requests focused on one change, describe what changed and why, and note how you tested it.
