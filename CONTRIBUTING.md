# Contributing to PropLens

PropLens is a portfolio project built around synthetic rental data. Please keep demo records fictional and avoid committing API keys, personal data or copied property descriptions/photos.

## Local setup

1. Install Python 3.12 and Docker Compose.
2. Copy `.env.example` to `.env`; keep `.env` outside Git.
3. Run `docker compose up --build` and open `http://localhost:8000`.

For code-only tests, install `requirements-dev.txt` in a virtual environment. The first full app run downloads the configured embedding model.

## Before a pull request

```bash
python -m pytest -q
ruff check .
mypy app
node --check app/static/app.js
```

Add a focused test when changing parsing, authorization, form validation, listing state transitions or result rendering. Keep provider calls mocked in unit tests. Run `python scripts/smoke.py --base-url http://localhost:8000` when the local PostgreSQL stack is available.

Describe what changed, how it was tested, and any integration or deployment settings needed. Treat owner and renter text as untrusted: validate on input, rely on template autoescaping on output, and do not render raw HTML from listings.
