# PropLens: interview guide

## A 30-second introduction

PropLens is a rental discovery app that accepts a natural-language request, converts it into validated filters, applies those filters in PostgreSQL, then ranks eligible homes using pgvector cosine similarity. Results include a reason assembled from retrieved listing facts and a source listing ID. The public site uses fictional sample inventory. Google sign-in, owner submissions, moderation, inquiries and saved searches are implemented; the hosted OAuth app is in Testing mode and has been manually checked with the owner's account. Email alerts are gated until a provider and scheduler are verified.

**Do not describe it as a live property marketplace.** The sample inventory is synthetic. The optional API.SH India rental snapshot links to external 99acres listings but is not imported into search, and it does not support PropLens inquiries.

## Architecture: explain the request path

```text
Browser GET /explore or POST /api/v1/search
  -> FastAPI / Pydantic validation
  -> QueryParser: Gemini structured JSON (optional) or bounded fallback
  -> SearchService: combines parsed filters and explicit overrides
  -> EmbeddingService: MiniLM sentence embedding (384 dimensions)
  -> RetrievalService: PostgreSQL eligibility filters, then pgvector cosine sort
  -> RecommendationService: verifies selected facts, renders a cited reason
  -> HTML or JSON response
```

The same `SearchService` is used by the API and evaluation runner. Public HTML and API responses have separate route handling, but share search behavior. SQLAlchemy binds values to SQL parameters. Filtering happens before vector ranking, so an attractive vector score cannot bypass a hard budget or BHK requirement.

### Why hybrid retrieval?

Vector similarity handles descriptive meaning, while relational predicates enforce hard constraints. A pure vector search might rank a costly three-bedroom home for a budget two-bedroom query. A pure SQL filter cannot rank nuanced matches such as “quiet place near transit.” Exact vector ranking is a reasonable choice for the small current inventory. An approximate index should be evaluated only with a larger dataset and a measured recall/latency trade-off.

### How do you prevent hallucinated recommendations?

The language model may parse filters or select which **existing** listing facts to mention. Application code validates the filter schema, rejects unknown listing IDs, and builds the final explanation from retrieved database values. If the model fails or times out, deterministic parsing/fact selection is used. This controls factual claims, although it cannot prove an owner-submitted listing is true.

### Why Gemini is optional

The local parser makes the application usable without an API key or usage billing. It recognizes a limited vocabulary; it is not a general language model. The Gemini provider is bounded by a timeout and one retry. The Render deployment's Gemini filter parsing was verified through a live request and `query_parse_gemini_success` log; its output still passes local validation. Recommendation fact selection also ran without a provider error after switching the nested response to JSON mode with local validation.

## Marketplace and security design

- Google OpenID Connect identifies a verified email. An allowlist grants moderation rights; otherwise the user is a regular owner/renter.
- Mutating browser forms use a session-bound CSRF token. Owner and inquiry routes check row ownership. Admin routes check the allowlist. Approved listings become searchable; editing an approved home removes it from search until it is reviewed again.
- New and edited listings start as `pending`. The admin accepts or rejects. Inquiries are tied to approved owner listings; only the owner can accept or decline a pending inquiry.
- Listing image URLs must use HTTPS. The app does not host uploads. The locality map and nearby links are OpenStreetMap searches, not verified distances to a property.
- Security headers disable framing and MIME sniffing; HTML is marked `no-store`. These are baseline controls, not a complete abuse-defense system.
- Saved-search email delivery is opt-in, token-protected and capped. It uses Brevo's REST API and a scheduled GitHub Actions call. Only new, approved owner listings qualify. Do not call it a running alert service until sender verification, a real send and the scheduler are checked.

## Data model: be able to draw it

```text
User 1 ─── * ListingSubmission 1 ─── 0..1 Property
  │                       │
  │                       └── * Inquiry * ─── 1 User (sender)
  ├── * SavedSearch 1 ─── * AlertDelivery * ─── 1 Property
  └── * ListingReport ─── 1 Property (listing ID)
```

`Property` is the searchable representation. `ListingSubmission` preserves the owner's workflow and display image URL. Synthetic properties have no owner submission. `AlertDelivery` prevents repeated sends for the same saved search and home. For a larger system, add explicit versioned migrations, outbox-backed notifications, verified geocodes, audit records and rate limiting.

## Questions an interviewer might ask

**Q: What happens when the model is unavailable?** The parser falls back to a deterministic extraction path. Embedding failure returns a 503 because vector retrieval cannot continue. Database failure also returns a 503 without exposing connection details.

**Q: How do manual filters interact with text?** The text is parsed first. Explicit filter fields override only the fields supplied by the user. On the results page, `apply_filters` lets the user clear a previously parsed field intentionally.

**Q: Why store embeddings in Postgres?** It lets the relational filters and vector ordering run in one database query. With a small inventory, it avoids a second search system and consistency problems between indexes.

**Q: How would you scale it?** Separate model inference from the web tier or use a small hosted embedding endpoint; measure p95 latency; add a queue/outbox for notifications; use an indexed vector strategy at higher cardinality; add pagination and caching only where measurements support them. Add connection-pool sizing and migration gates before horizontal scale.

**Q: How are owner edits kept from bypassing review?** The edit route deletes the published `Property` row and sets the submission back to `pending` in one database transaction. An admin approval embeds the edited description and republishes it.

**Q: What have you tested?** Unit and API tests cover parsing, search behavior, error mapping, auth checks, CSRF, marketplace flow, provider separation and evaluation logic. Static checks run with Ruff and mypy. Hosted Google login and the admin dashboard were manually verified with a test account. Public search/detail/compare paths should be checked after each deployment. Claim Brevo delivery and API.SH data access only after separate live checks.

## Reproduce and demonstrate

1. Run `docker compose up --build` and wait for model download and seed. Open `http://localhost:8000`.
2. Search “2 BHK in Gurgaon under 30000 near metro”, then adjust budget and BHK. Share the resulting `/explore?...` URL.
3. Open a result and explain the source ID, score, locality links and fictional inventory label. Compare two homes.
4. Show `POST /api/v1/search` in `/docs`, then trace it through `app/routes/search.py`, `app/services/search_service.py`, `query_parser.py`, `retrieval_service.py` and `recommendation_service.py`.
5. For owner/admin flows, use an authorized test account in the hosted OAuth app or configure your own Google OAuth client locally. Never use a production account for demo data without consent.

## Resume wording you can defend

> Built PropLens, a FastAPI/PostgreSQL rental discovery application combining schema-validated natural-language filters with pgvector ranking and listing-grounded explanations; added owner moderation, inquiry workflows and a responsive comparison UI.

Mention tests or measured evaluation numbers only after you run them and record the output. Do not call synthetic listings real property inventory or describe optional email and property-data integrations as active on the free deployment.
