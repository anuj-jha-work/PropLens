# PropLens

[![CI](https://github.com/anuj-jha-work/PropLens/actions/workflows/ci.yml/badge.svg)](https://github.com/anuj-jha-work/PropLens/actions/workflows/ci.yml)

**A clearer way to discover a rental home.**

PropLens turns a request such as “Find a 2 BHK in Gurgaon under ₹30,000 near a metro station” into structured filters, finds eligible properties in PostgreSQL, and ranks them by semantic similarity. Each recommendation includes an explanation and its source listing ID.

All records in `data/properties.json` are **synthetic**. No real listings are scraped or included. Owner-submitted homes enter search only after admin review.

**Live demo:** [proplens-xo1w.onrender.com](https://proplens-xo1w.onrender.com/) · **Interview walkthrough:** [docs/INTERVIEW_GUIDE.md](docs/INTERVIEW_GUIDE.md). The free deployment is a portfolio demo, not an always-on production service. Render's free web service may sleep and its free PostgreSQL database expires after 30 days.

### Try the product

1. Open the [live search](https://proplens-xo1w.onrender.com/) and use the suggested “2 BHK near metro” request.
2. Change the budget, city, BHK or amenities. Share the resulting `/explore` URL.
3. Open a property and compare two or three results. All seeded homes are marked as fictional samples.

The live demo has Google sign-in configured and its owner/admin flow has been checked end to end with the project owner's account. The Google app is still in Testing mode. It requests only `openid email profile`; [Google's current guidance](https://developers.google.com/identity/protocols/oauth2/production-readiness/overview) says basic identity scopes can be authorized by other Google users without being on the test-user list, but that path has not been independently tested here. Check the deployment notes below for the current status of optional integrations.

## Features

- **Natural-language parsing:** extracts location, rent, bedrooms, area, furnishing, property type, and amenities using schema-validated Gemini output or a deterministic fallback.
- **Structured filtering:** applies parameterized PostgreSQL predicates to enforce the extracted constraints.
- **Semantic search:** ranks eligible properties using Sentence Transformers embeddings and pgvector cosine similarity.
- **Grounded recommendations:** selects supported listing facts and renders cited explanations from database values in application code.
- **Retrieval evaluation:** measures filter accuracy, recall@5, MRR@5, missing relevant listings, and backend latency on labeled queries.
- **Marketplace:** editable filters, comparison, owner submissions, admin review, reports, inquiries, viewing requests and saved searches. Google sign-in is required for account actions.
- **Shareable discovery:** curated sample homes on the landing page, compact search results, owner photo previews, detail and comparison pages, a personalized dashboard and a clear data notice; `GET /explore` keeps search parameters in the URL. Fictional listings are labeled in the UI.
- **India market snapshot:** optional API.SH factual preview of 99acres rental results, linked to their original source and kept separate from PropLens search and inquiries.
- **Honest feature gating:** email-alert controls appear only after delivery, a scheduled worker and an explicit availability flag have been configured.

## Tech stack

- Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, and psycopg 3
- PostgreSQL 16 with the pgvector extension
- Sentence Transformers (`all-MiniLM-L6-v2`) for 384-dimensional embeddings
- Google Gemini through the official `google-genai` SDK (optional)
- Jinja2, pytest, and Docker Compose

## Repository map

| Path | Responsibility |
|---|---|
| `app/routes/` | HTTP pages, API, authentication and marketplace actions |
| `app/services/` | Parsing, embedding, retrieval and grounded recommendations |
| `app/templates/`, `app/static/` | Responsive server-rendered product UI |
| `data/` | Clearly synthetic sample inventory and idempotent seed command |
| `tests/` | Unit, route, permission and validation tests |
| `scripts/smoke.py` | Read-only live deployment checks |
| `.github/workflows/ci.yml` | Tests, static checks and production image build on push |
| `.github/workflows/alert-worker.yml` | Daily alert worker invocation when its repository secret is configured |
| `docs/` | Interview walkthrough and quality review |

See [CONTRIBUTING.md](CONTRIBUTING.md) for the local development workflow and [docs/QUALITY.md](docs/QUALITY.md) for the validation and security checklist.

## Getting started

### Docker Compose

With Docker and Docker Compose installed, run from the repository root:

```bash
docker compose up --build
```

Compose starts PostgreSQL with pgvector, seeds the synthetic inventory, and starts the application at [http://localhost:8000](http://localhost:8000). The first run downloads the embedding model. Compose defaults to the deterministic parser; to use Gemini, set `LLM_PROVIDER=gemini` and `GEMINI_API_KEY` in a `.env` file before starting it.

Stop the stack with `docker compose down`. Database and model-cache volumes are preserved; `docker compose down -v` removes them. The included database credentials are for local development only.

### Local Python with Docker database

Install Python 3.12 and Docker Compose. From the repository root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
docker compose up -d db
python -m data.seed
uvicorn app.main:app --reload
```

For macOS/Linux, activate with `source .venv/bin/activate` and copy the environment template with `cp .env.example .env`.

`python -m data.seed` creates the schema and upserts the synthetic inventory. To apply the checked-in SQL migration explicitly before seeding, start the database and run this from PowerShell:

```powershell
.\migrations\apply.ps1
python -m data.seed
```

On macOS/Linux, apply the migration with `docker compose exec -T db psql -v ON_ERROR_STOP=1 -U proplens -d proplens < migrations/001_initial.sql`.

The first seed downloads the configured sentence-transformer model if it is not cached. The default database URL matches the Compose database. To enable Gemini parsing and grounded fact selection, set `GEMINI_API_KEY` in `.env`. Without a key (or with `LLM_PROVIDER=fallback`) parsing and explanations use deterministic code.

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy PostgreSQL connection URL; Compose sets its internal `db` URL | `postgresql+psycopg://proplens:proplens@localhost:5432/proplens` |
| `GEMINI_API_KEY` | Optional key for Gemini filter parsing and fact selection | unset |
| `LLM_PROVIDER` | `gemini` or `fallback` | `gemini` |
| `GEMINI_MODEL` | Gemini model name | `gemini-3.5-flash-lite` |
| `LLM_TIMEOUT_SECONDS` | Per-request Gemini timeout | `8` |
| `EMBEDDING_MODEL` | Sentence Transformers model | `sentence-transformers/all-MiniLM-L6-v2` |
| `EMBEDDING_DIMENSION` | pgvector dimension; currently fixed at 384 | `384` |
| `LOG_LEVEL` | Application log level | `INFO` |
| `SESSION_SECRET` | Long random secret for signed sessions; required for sign-in | unset |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google OAuth web-client credentials | unset |
| `PUBLIC_BASE_URL` | Public origin, used for OAuth callback and alert links | unset |
| `ADMIN_EMAILS` | Comma-separated, verified Google emails allowed to moderate | unset |
| `APISH_API_KEY` | Optional API.SH key for the India rental snapshot; restrict to `/99acres/v1/search` and cap monthly credits | unset |
| `BREVO_API_KEY`, `ALERT_FROM_EMAIL` | Brevo transactional email API key and verified sender | unset |
| `ALERTS_WORKER_TOKEN` | Secret bearer token for the scheduled alert endpoint | unset |
| `ALERTS_PUBLIC_ENABLED` | Offer email-alert opt-in only after delivery and a scheduler are verified | `false` |

The table shows application defaults. Docker Compose overrides `DATABASE_URL` and defaults `LLM_PROVIDER` to `fallback` when the variables are not set.

### Optional accounts and email alerts

Create a Google OAuth web client and register the exact callback `PUBLIC_BASE_URL/auth/google/callback`. Set the client ID, client secret, `SESSION_SECRET`, public origin, and the administrator's verified Google email in the environment. Without those values sign-in remains disabled and public search continues to work. Set a different random session secret per deployment; changing it signs users out. Owner-submitted listings are pending until an administrator approves them. Editing an approved owner listing hides it until it is approved again. Images are supplied as public HTTPS URLs; this app does not provide image upload storage.

Users can opt in to alerts when saving a search **only after** the delivery path is ready. Configure a Brevo REST API key, a verified sender address, and a long random `ALERTS_WORKER_TOKEN`. Set the same worker token as the GitHub Actions secret `ALERTS_WORKER_TOKEN`; `.github/workflows/alert-worker.yml` calls `POST /internal/alerts/run` daily. The free web service can sleep, so the call may take time to wake it. After verifying a real send and scheduled invocation, set `ALERTS_PUBLIC_ENABLED=true`. Keep credentials out of the repository and logs. The worker matches saved structured filters against newer **approved owner listings** only, caps delivery at 10 per run and 80 per day, and records successful sends. Removing a saved search stops its future alerts. Brevo's free plan limits sends to 300/day; a Gmail sender without a domain may have reduced deliverability or a rewritten From address. Brevo keys also expire after 90 days without use.

The optional `/live-listings` page shows a small India rental snapshot from API.SH's **unofficial** 99acres data API. A server-side key with a monthly credit cap is required. The app requests only page one for a chosen city and caches that result in memory for the UTC day; a restart can cause another upstream request. It displays factual price, BHK, area, locality, furnishing and type with a source link. It does not copy descriptions, images or contacts, and it does not import external listings into PropLens search or accept inquiries for them. The source may be stale or unavailable. OpenStreetMap links elsewhere search the locality and do not imply an exact property location or verified nearby facilities.

## API

The server-rendered search form is at [http://localhost:8000/](http://localhost:8000/), shareable results at `GET /explore?query=...`, interactive API documentation at [http://localhost:8000/docs](http://localhost:8000/docs), and `GET /healthz` checks the database connection.

Send a search request with curl:

```bash
curl -X POST http://localhost:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{"query":"Find a 2 BHK in Gurgaon under 30000 near a metro station with parking","limit":5}'
```

The request body is:

```json
{
  "query": "Find a 2 BHK in Gurgaon under 30000 near a metro station with parking",
  "limit": 5
}
```

`POST /api/v1/search` returns parsed filters, ranked results, an optional no-match message, and measured backend latency. `limit` defaults to 5 and accepts values from 1 to 20. An illustrative response is shown below; scores and latency are calculated at request time:

```json
{
  "query": "Find a 2 BHK in Gurgaon under 30000 near a metro station with parking",
  "filters": {
    "city": "Gurgaon",
    "locality": null,
    "bedrooms": 2,
    "max_rent": 30000,
    "min_area_sqft": null,
    "furnishing": null,
    "amenities": ["parking", "metro"],
    "property_type": "flat"
  },
  "results": [
    {
      "listing_id": "PROP-001",
      "title": "Bright 2 BHK near Sector 56 metro",
      "rent": 28000,
      "city": "Gurgaon",
      "bedrooms": 2,
      "amenities": ["parking", "metro", "lift"],
      "similarity_score": "<computed cosine similarity>",
      "reason": "Matches on 2 bedrooms, in Gurgaon, flat, parking, metro, ₹28,000/month within your ₹30,000 budget. Source: PROP-001.",
      "source": "PROP-001"
    }
  ],
  "message": null,
  "latency_ms": "<measured backend latency in milliseconds>"
}
```

The angle-bracket values above are placeholders, not measured results. If there are no matching rows, `results` is `[]` and `message` is `"No listings match your filters."`.

## Architecture and request flow

```text
Browser form or POST /api/v1/search
                 |
          FastAPI + Pydantic
                 |
           SearchService
                 |
   1. QueryParser -> Gemini JSON or deterministic fallback
                 |
   2. EmbeddingService -> Sentence Transformers
                 |
   3. RetrievalService -> PostgreSQL filters -> pgvector ranking
                 |
   4. RecommendationService -> optional Gemini fact selection
                              -> application-rendered reason
                 |
   SearchResponse: filters, ranked IDs, grounded reasons, latency
```

`SearchService` is the shared application boundary used by the HTTP API and evaluation runner. The route layer validates/serializes requests and maps expected dependency failures to HTTP responses; it does not construct search SQL or recommendation text.

### Query parsing and provider boundary

`QueryParser` uses the configured Gemini provider when an API key is set. The SDK requests `application/json` with a Gemini-compatible subset of the `QueryFilters` schema, and the returned JSON is independently validated against the full Pydantic model. Recommendation fact selection uses JSON mode because Gemini rejected its nested response schema; its output is still validated and checked against retrieved listing IDs and facts. A provider/response failure is retried once; a still-invalid or failed response falls back to bounded deterministic logic. Without a key, the deterministic parser is used directly. Both routes produce the same validated filter type.

`GeminiStructuredClient` isolates the official Google GenAI SDK, timeout, structured-output configuration, and retry. Gemini is optional; the local parser and template-based reasons allow a no-key development path. The deterministic parser supports a finite vocabulary of cities, localities, amenities, and common rent/area phrasing; it is not a general natural-language parser.

### PostgreSQL filtering and vector ranking

`properties` contains `id` (listing ID), `title`, `city`, `locality`, `property_type`, `bedrooms`, `bathrooms`, `rent`, `area_sqft`, `furnishing`, `amenities`, `description`, `embedding`, and `created_at`. Positive numeric fields have database checks. `embedding` is `vector(384)`, matching `sentence-transformers/all-MiniLM-L6-v2`; the dimension is fixed in configuration and `migrations/001_initial.sql`. Changing embedding models requires a deliberate schema migration and re-embedding stored listings.

Case-insensitive B-tree expression indexes cover city and locality; B-tree indexes cover bedrooms, area, furnishing, rent, and property type. A GIN index supports amenity-array containment. `RetrievalService` builds SQLAlchemy predicates for every populated structured filter. Values remain bound SQL parameters; no query text is interpolated into SQL. The database applies these eligibility predicates before sorting by cosine distance (`<=>`), and the service returns cosine similarity scores.

There is no approximate vector index: the current synthetic inventory is small, and exact ranking after relational filtering is easier to reason about. HNSW/IVFFlat should be considered only after measuring filtered query latency and recall at a larger inventory size. `migrations/001_initial.sql` documents the schema; the idempotent seed command creates the same metadata for a new local database and upserts synthetic rows by listing ID.

### Grounded recommendation and no-match behavior

`RecommendationService` receives only retrieved rows. If Gemini is enabled, it receives those rows' structured fields and selects bounded fact keys; Pydantic validates the response, and the service rejects unknown/repeated listing IDs and discards facts that do not correspond to active structured filters. **The application—not the LLM—renders the final reason** from verified database values and the validated filters. With no extracted structured filters, the reason says only that the listing was retrieved by semantic relevance. This deliberately avoids free-form factual generation: listing title, rent, location, amenities, reason, and citation all come from retrieved data. If the model fails or returns unusable selections, deterministic fact selection/rendering is used. Every result includes a matching `source` and `listing_id`. No eligible rows produce an empty result array and an explicit no-match message; the recommendation LLM is not called.

This is a retrieval-grounded recommender with model-assisted fact selection, rather than a free-form generative answer. The trade-off favors verifiable claims over stylistic variation.

### Errors, health, and observability

`GET /healthz` runs `SELECT 1`, so it reports HTTP 503 when PostgreSQL is unreachable rather than claiming the database-backed app is ready. Invalid request bodies receive HTTP 422; database and embedding failures receive HTTP 503 with a concise message. Structured application logs record failure categories without query text or API keys.

`latency_ms` measures the shared backend search pipeline from parsing through embedding, database retrieval, and recommendation/fact rendering. It does not include framework request parsing, response serialization, or network transit. The evaluation runner calls that same `SearchService` path, so it reports measured filter field accuracy, recall@5, MRR@5, and median backend pipeline latency for the labeled dataset; it prints no preset scores.

## Tests and evaluation

```bash
python -m pytest -q
python -m compileall app
ruff check .
mypy app
python -m app.evaluation.run
```

Run read-only smoke checks against a deployed instance:

```bash
python scripts/smoke.py --base-url https://proplens-xo1w.onrender.com
```

GitHub Actions runs tests, Ruff, mypy, a tracked-file credential pattern check, and JavaScript syntax checks on pushes and pull requests. Main-branch pushes also build the Docker image. Run `python scripts/check_secrets.py` before pushing. This check catches recognizable credential formats; it cannot prove that arbitrary secrets are absent. The unit suite uses mocks and SQLite for isolated workflows; it does not substitute for a PostgreSQL integration test or real Google/Brevo/API.SH credentials.

Evaluation uses the five labeled natural-language cases in `app/evaluation/dataset.json` and the seeded PostgreSQL database. It reports measured field-level filter extraction accuracy, recall@5, MRR@5, unretrieved relevant listing IDs by query, and median backend pipeline latency. It does not print preset scores. Configure the same LLM provider/model for comparisons. The first measured request includes embedding-model loading when the model is not already cached; latency also includes configured LLM calls.

## Limitations and trade-offs

- The deterministic parser recognizes a bounded set of city/locality names and common rental wording; it is a fallback, not a general language understanding system. Pydantic validates shape and bounds but cannot prove semantic intent extraction is correct.
- Search/evaluation require a reachable PostgreSQL + pgvector database and downloaded embedding model. Gemini is optional.
- Synthetic inventory is small; exact vector ranking is chosen for clarity and predictable filtered search, not large-scale throughput.
- Recommendation text uses controlled templates after the model selects relevant facts. This prioritizes factual grounding over stylistic variety; the model does not write the final prose.
- The hosted Google OAuth app is in Testing mode and has been tested with the owner's account. Google allows basic identity scopes for other users in this mode, but they may see a testing notice and that path has not been separately verified. The India market preview is an external factual snapshot, not PropLens inventory. Email alerts remain hidden until provider credentials, sender verification and the scheduler are verified.
- The free Render PostgreSQL database expires after 30 days; the web service can sleep after inactivity. For durable deployment, move the database to a persistent PostgreSQL provider and arrange backups. The current startup creates missing tables and seeds synthetic records, but does not provide versioned schema migrations for changing existing tables.
- Further hardening for real users includes shared rate limiting, abuse controls, monitoring, privacy/legal review, verified locations and listing claims, image storage, and tested OAuth/email integrations. See the interview guide for a candid architecture discussion.

## Project structure

```text
app/
  routes/             HTTP search and health endpoints
  services/           Parsing, embeddings, retrieval, and recommendations
  evaluation/         Labeled queries and evaluation runner
  templates/          Server-rendered search page
data/                 Synthetic listings and seed command
migrations/           PostgreSQL schema and migration script
tests/                API, service, retrieval, and evaluation tests
```
