# Gasto AI — Restaurant Personal Dining & Operations

A full-stack starter project:

- Frontend: Next.js App Router, TypeScript, and plain CSS
- Backend: FastAPI and SQLAlchemy
- Database: PostgreSQL
- Local Compose stack, with optional Ollama and Sentence Transformers support

The demo includes guest preferences, an allergy-aware menu matcher, menu chat, order recording, daily reporting, and customer/operations views.

> **Safety:** This demo is not a medical or food-safety guarantee. The ingredient matcher cannot verify supplier labels or cross-contact. Guests must confirm allergy details with restaurant staff.

Existing databases receive additive schema updates at startup. Existing menu rows keep incomplete allergen metadata until staff audit them; legacy data is never marked safe automatically. After an authorized review, staff can mark only reviewed rows complete:

```sql
UPDATE menu_items SET allergen_info_complete = TRUE WHERE id = 12;
```

Do not mark rows complete without checking the ingredient and allergen records.

## Requirements

Recommended: Docker Desktop with Compose.

For local development: Node.js 20+, Python 3.11+, and PostgreSQL 15+.

## Start with Docker

1. Copy `.env.example` to `.env`.
2. Set `POSTGRES_PASSWORD` to a private local value. Set `DATABASE_URL_DOCKER` to a PostgreSQL connection URL that uses the same credentials and the Compose hostname `db`, for example `postgresql+psycopg://gasto:<URL-encoded-password>@db:5432/gasto_ai`.
3. Generate a private session-signing key of at least 32 characters and set `AUTH_SECRET_KEY`. In PowerShell:

```powershell
$bytes = New-Object byte[] 48
[Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
[Convert]::ToBase64String($bytes)
```

Set `APP_ENV=production` only when the frontend is served over HTTPS; this enables secure session cookies.
4. Run:

```bash
docker compose up --build
```

4. Open:
   - Frontend: http://localhost:3000
   - API docs: http://localhost:8000/docs
   - Database-aware health check: http://localhost:8000/health

The supplied `.env.example` explicitly enables demo customers, menu items, and historical demo orders for local development. Compose itself defaults `SEED_DEMO_DATA` to `false`; set it to `false` in the project `.env` when using your own data. Startup creates/migrates tables but does not delete existing rows.

Stop with `Ctrl+C`, then run `docker compose down`. This preserves the database volume. `docker compose down -v` deletes the local database volume and its data.

### Optional local AI

The default Compose stack does not start Ollama or download a model. Chat uses the local rule-based menu matcher when Ollama is unavailable; the UI identifies the selected mode and does not fabricate a provider response.

To start Ollama:

```bash
docker compose --profile ai up --build
docker compose exec ollama ollama pull llama3.2:3b
```

The pull downloads a model and is optional. Configure `OLLAMA_MODEL` to use another locally available model.

For a backend started on the host, run Ollama separately and set `OLLAMA_URL=http://localhost:11434` and `OLLAMA_MODEL=llama3.2:3b` in `backend/.env`. No hosted AI key is required. Optional Sentence Transformers support downloads no model automatically; set `INSTALL_LOCAL_SEMANTICS=1`, `LOCAL_MODEL_DIRECTORY`, and `SENTENCE_TRANSFORMER_MODEL` only when you already have a local model directory.

## Run without Docker

### 1. PostgreSQL and backend environment

Create a database named `gasto_ai`. Add these values to `backend/.env` without replacing any existing settings:

```env
DATABASE_URL=postgresql+psycopg://<user>:<URL-encoded-password>@localhost:5432/gasto_ai
AUTH_SECRET_KEY=<private random key of at least 32 characters>
APP_ENV=development
SEED_DEMO_DATA=true
```

Set `SEED_DEMO_DATA=false` when running against real data. `DATABASE_URL` is required; the backend reports a clear configuration error if it is missing. Keep environment files private and do not commit credential values.

### 2. Backend

From the repository root:

```powershell
Set-Location backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

The backend creates the schema at startup. Demo rows are added only when `SEED_DEMO_DATA=true`.

Guests can create accounts in the app. Existing demo or legacy customer profiles are not automatically claimable by email. Create staff logins from `backend/` with a hidden password prompt:

```powershell
python -m app.create_staff --email staff@example.com
```

Staff accounts can view the customer directory, guest profiles, all orders, and reports. Guest accounts can only view and update their own profile and see their own order history. Password reset and email verification are not implemented; use this starter only in an environment where those limitations are acceptable.

Run backend tests from `backend/`:

```powershell
python -m unittest discover -s tests -v
```

### 3. Frontend

In another terminal:

```powershell
Set-Location frontend
npm install
npm run dev
```

The development frontend uses `http://localhost:8000` by default. To change it, create `frontend/.env.local`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
```

The shared API client applies request timeouts and reports connection, timeout, and server errors. `NEXT_PUBLIC_API_URL` must be reachable from the user's browser.

Frontend checks:

```powershell
npm run lint
npx tsc --noEmit
npm run build
```

## Configuration variables

- `DATABASE_URL` — required by a backend started directly on the host.
- `DATABASE_URL_DOCKER` — required Compose connection URL, using hostname `db`.
- `AUTH_SECRET_KEY` — required secret used to sign 12-hour HTTP-only sessions; keep it private and use a unique value per environment.
- `APP_ENV` — set to `production` behind HTTPS to enable secure session cookies; defaults to `development` for local Compose.
- `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` — Compose PostgreSQL credentials/database.
- `CORS_ORIGINS` — comma-separated browser origins; defaults to localhost ports 3000.
- `SEED_DEMO_DATA` — set `true` only for the explicitly seeded demo dataset.
- `NEXT_PUBLIC_API_URL` — browser-reachable backend URL; defaults to localhost in development.
- `OLLAMA_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT_SECONDS` — optional local AI configuration; no API key.
- `SENTENCE_TRANSFORMER_MODEL`, `INSTALL_LOCAL_SEMANTICS`, `LOCAL_MODEL_DIRECTORY` — optional local semantic-ranking configuration.

`NEXT_PUBLIC_API_URL` is passed as a Docker build argument because Next.js embeds public variables in the browser bundle at build time. Never put provider credentials in frontend variables or source code. This project does not send chat content to a hosted AI provider.

## Main API endpoints

- `GET /health`
- `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`
- `GET /menu`
- `GET /menu/recommendations?allergens=peanuts,milk&diet=vegetarian`
- `POST /chat`
- `GET /customers`
- `GET /customers/{customer_id}`
- `PUT /customers/{customer_id}/preferences`
- `GET /orders`
- `POST /orders`
- `PUT /orders/{order_id}/rating`
- `GET /reports/daily?date=2026-10-14`

## Demo and production limitations

New order records are `Placed`, not completed transactions; daily revenue and items sold include only records with status `Completed`. Seeded sample rows are demo data and should not be represented as real restaurant activity. Account registration does not verify email addresses, and password recovery is not available in this starter.

Sessions use signed HTTP-only cookies, Argon2 password hashes, guest-owned profile/order access, and staff-only operational endpoints. Before production use with real customer data, add email verification and recovery, rate limiting, audit logging, deployment-specific secret management, and managed database migrations. Do not treat allergy matching as a food-safety guarantee.
