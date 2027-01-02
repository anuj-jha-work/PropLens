# Quality and security checks

## Automated checks

| Check | What it verifies | Where |
|---|---|---|
| `pytest -q` | Parsing, retrieval behavior, API errors, CSRF and role checks, owner workflows, escaping and invalid input | `tests/` |
| `ruff check .` | Python lint and imports | Local and CI |
| `mypy app` | Application type checks | Local and CI |
| `node --check app/static/app.js` | Browser script parses | Local and CI |
| `pip check` | Installed Python dependencies are consistent | Local and CI |
| `docker build` | Container image still builds | CI on main pushes |
| `scripts/smoke.py` | Health, public search, details, comparison, API grounding and invalid input on a running instance | Manual after deployment |

## Input and output safeguards

- Pydantic and FastAPI bound search and listing fields. Listing forms explicitly select permitted fields, so an overposted `status` cannot approve a home. Listing text and search filters reject control bytes that PostgreSQL cannot store safely.
- Inquiry and report content is trimmed and checked again after trimming; whitespace-only submissions fail. Viewing requests require an explicit future, timezone-aware instant.
- Jinja templates autoescape untrusted titles, descriptions and messages. A test submits a script-looking title and verifies it appears as text, not markup. External image URLs require HTTPS and use a no-referrer policy.
- Browser mutations use session CSRF tokens. Routes enforce user ownership and admin role checks. Google sign-in requires a verified email and an admin allowlist. Secrets are read from environment variables and `.env` is ignored by Git.
- HTTP responses include no-sniff, frame-deny and referrer-policy headers. HTML is no-store. Database and embedding errors return safe 503 responses.

## What the checks do not prove

Automated tests do not exercise the hosted Google OAuth callback, Brevo delivery or the optional API.SH endpoint. Google sign-in and admin access were manually verified on the hosted demo after credentials were configured. Sender verification, a real alert send and a scheduled worker run require separate checks before alerts are enabled. The isolated test suite also does not replace a PostgreSQL integration suite. The demo has no shared rate limiter, full audit trail, versioned migration system or production monitoring. The free Render database expires, and the free web instance can sleep. These limits must be resolved before storing real customer data or promising production availability.
