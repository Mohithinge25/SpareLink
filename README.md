# SpareLink

SpareLink is a local-first industrial spare parts discovery and exchange platform for the Vidarbha industrial ecosystem. It includes a FastAPI backend, SQLAlchemy relational data model, JWT authentication, fuzzy search, location-based supplier matching, React dashboard, OpenStreetMap view, and seeded demonstration data.

## Requirements

- Python 3.10 or newer
- Node.js 20 or newer
- PostgreSQL is optional; SQLite is used by default

## Start locally (Windows / VS Code)

Open two terminals at the project root.

### Backend

```powershell
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item ..\.env.example .env
alembic upgrade head
python -m seed.seed
uvicorn app.main:app --reload
```

The API runs at `http://localhost:8000`; interactive API docs are at `http://localhost:8000/docs`.

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Set `VITE_API_URL` if the API is hosted somewhere other than `http://localhost:8000/api`.

## Demo credentials

All seeded users use password `SpareLink123!`.

| Role | Email |
| --- | --- |
| Factory | `factory@sparelink.demo` |
| Supplier | `supplier@sparelink.demo` |
| Admin | `admin@sparelink.demo` |

All seed organizations, requests and inventory are fictional and marked `[SAMPLE]` in organization names. Seed data contains 8 factories, 5 suppliers, 1 admin, 50 listings and 10 requests.

## Database and migrations

Set `DATABASE_URL` in `backend/.env` to a PostgreSQL DSN, for example `postgresql+psycopg://user:password@localhost:5432/sparelink`. Otherwise, SQLite is used. Apply schema migrations with `alembic upgrade head`; create future revisions with `alembic revision --autogenerate -m "describe change"`.

Tables include organizations (accounts and organization profiles), inventory, spare_part_requests, supplier_responses, transactions, notifications, and search_history. Foreign keys and indexes support common lookups. The API also creates missing tables on startup for a frictionless local demo.

## Main API routes

- `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`
- `GET/POST /api/inventory`, `PUT/DELETE /api/inventory/{id}`, `POST /api/inventory/upload-csv` (CSV/XLSX)
- `GET /api/search?q=...&within_km=...`
- `GET/POST /api/requests`, `PATCH /api/requests/{id}/respond`, `PATCH /api/requests/{id}/status`
- `GET /api/transactions`, `GET /api/notifications`, `GET /api/dashboard`
- `POST /api/assistant`, `GET /api/organizations`, `GET /api/admin/organizations`

Every route is described by OpenAPI at `/docs`. Inventory mutations are limited to the owning organization and admins; supplier request actions and factory request creation are role checked. Public account creation cannot grant the admin role.

## Matching and compatibility

Search combines RapidFuzz text similarity, part-number hits, distance, stock, and category filtering. When `GEMINI_API_KEY` is configured, Gemini also extracts searchable part terms from natural language queries; otherwise the fallback matcher works without it. Matching percentage is a recommendation score. It does not certify technical compatibility; users should verify detailed specifications with the supplier. Gemini may also phrase assistant responses from retrieved database listings. The assistant always retrieves current database stock and has a fallback when no API key or Gemini service is available. No API key is sent to the browser.

Leaflet map tiles are served by OpenStreetMap and require internet access. If `GEMINI_API_KEY` is omitted or unavailable, search and assistant retrieval remain functional using the fallback matcher.

## Main workflows

1. Sign in as a factory, search local inventory, and send a request to a supplier.
2. Sign in as the supplier and accept or reject the incoming request.
3. Sign in as the factory and confirm an accepted order.
4. The supplier marks the confirmed order dispatched; the factory confirms delivery.
5. The factory's linked inventory quantity is adjusted on delivery when a specific listing was requested.

## Verification

The project includes a backend health endpoint at `/api/health` and a production frontend build via `npm run build`. Run the backend with `uvicorn app.main:app --reload` and use the OpenAPI docs to inspect and exercise API workflows.

## Current scope notes

- Database-backed sessions use bearer JWT tokens and polling for notifications.
- The dashboard summarizes actual database records. Estimated downtime saved, payment capture, durable cloud image storage, and real-time WebSocket push are not implemented. Part photos use local filesystem storage.
- Gemini query expansion and assistant wording require a configured API key; fallback smart search uses RapidFuzz. Neither feature creates or asserts technical equivalence.
- Registration accepts factories, manufacturers, dealers, suppliers, and repair shops; admin access is reserved for seeded administration accounts.

## Real organization onboarding and trust

New registrations create real organization records with `Unverified` status. Registration supports factories, manufacturers, dealers, suppliers and repair shops, with industry category, official business email, contact person, phone, address, industrial area, city, optional GSTIN and optional business registration details. Public profiles and listings show trust labels while keeping email, phone, address, GSTIN and registration details private. Contact details are released only to the organization itself, an admin, or a counterparty after an accepted request/order relationship.

Organizations can submit themselves for admin review from Profile. Submission changes status to `Pending Verification`; only an admin can change a pending organization to `Verified` or `Rejected`. Rejection requires review notes. Changes to key business details after approval reset verification to `Unverified`. The system does not validate GST/business registrations against external registries; admins review the supplied evidence manually.

Inventory supports manual entry, `.csv` and `.xlsx` import, and JPG/PNG/WebP photos. Upload files are stored under `backend/uploads`. Each listing inherits its organization's real/demo provenance. Real and fictional sample inventory, searches, requests and network views are kept separate and clearly labelled. Admin trust tools list real registrations for review, inventory reports, and allow administrators to add industrial areas.

### Inventory import columns

Use headers `name` (or `part_name`), `category`, `manufacturer` (or `brand`), `part_number`, `description`, `specifications`, `quantity`, `unit`, `condition`, and `price`. Rows without a part name are skipped. The upload limit is 10 MB.

### Trust and administration API

- `GET /api/industrial-areas`, `POST /api/admin/industrial-areas`
- `GET /api/organizations/{id}/public`, `GET /api/organizations/{id}/contact`
- `POST /api/organizations/me/verification`
- `GET /api/admin/organizations?status=Pending%20Verification`
- `PATCH /api/admin/organizations/{id}/verification` with `{"status":"Verified"}` or `{"status":"Rejected","notes":"..."}`
- `GET /api/admin/organizations/{id}/verification-history`
- `POST /api/inventory/{id}/report`, `GET /api/admin/inventory-reports`, `PATCH /api/admin/inventory-reports/{id}`
- `POST /api/inventory/{id}/photo`

Migration `002_organization_trust` adds organization business/verification fields, inventory provenance/report fields, verification history, and the industrial area catalog. It is additive; prior records are retained and existing demonstration inventory is marked as sample data. For an existing database run `alembic upgrade head` before starting the API.

## Current real-world limitations

Verification is an admin workflow and does not query government registries. Photos use local filesystem storage; deployers should configure durable object storage and backups before production use. Sample/demo organizations remain fictional and marked as such. No real companies, GSTINs, registrations or stock records are bundled.

## Public deployment (Vercel + Render + Neon)

Deployment is configured but has not been performed. The Vercel project should use `frontend` as its root directory; `frontend/vercel.json` builds the Vite app and rewrites client-side routes to `index.html`. The Render Blueprint at `render.yaml` uses a free web service, runs Alembic from the startup command before launching FastAPI, and checks `/api/health`. Create a Neon PostgreSQL database separately and provide its connection URL in Render.

### 1. Create Neon PostgreSQL

Create a Neon project and database, then create or use a Neon database role. Neon does not need any SpareLink environment variables: copy the TLS-enabled pooled connection string (recommended for serverless hosting) or direct connection string, and add that value to Render as `DATABASE_URL`. The API accepts Neon `postgresql://` and `postgres://` URLs and selects the installed psycopg v3 driver. Keep the URL private. Do not put database credentials in Git or Vercel settings.

### 2. Deploy the frontend on Vercel

Import the repository into Vercel and set **Root Directory** to `frontend`. Set this Vercel project environment variable for Production (and Preview if desired):

| Variable | Value |
| --- | --- |
| `VITE_API_URL` | `https://sparelink-api.onrender.com/api` (replace with the actual Render service URL if Render assigns a different host) |

Vercel's only required environment variable is `VITE_API_URL`. It is embedded at build time, so redeploy Vercel after changing it. Copy your final Production domain (for example, `https://your-project.vercel.app`) for Render's CORS value below.

### 3. Deploy the API on Render Free

Create a Render Blueprint from this repository and review the `sparelink-api` service in `render.yaml`. It uses Render's free web service. Set the following Render service environment variables:

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Neon TLS-enabled connection string (secret) |
| `SECRET_KEY` | Keep the Render-generated random value from the Blueprint. If setting it manually, use a unique random value of at least 32 characters. |
| `CORS_ORIGINS` | Exact Vercel Production origin, e.g. `https://your-project.vercel.app` (no path; comma-separated for additional allowed origins) |
| `ENVIRONMENT` | `production` (set by Blueprint) |
| `PYTHON_VERSION` | `3.12.8` (set by Blueprint) |
| `GEMINI_API_KEY` | Optional; omit to use fallback search |

The Blueprint installs `backend/requirements.txt`. Render Free does not use the paid pre-deploy hook; the start command is `alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Alembic must finish successfully before FastAPI starts; if a migration fails, Uvicorn will not start. Migrations are applied idempotently on each service start, including wake from free-tier idle. Then check `https://<render-service>.onrender.com/api/health` and `/docs`. Do not put backend secrets in Vercel variables.

### Database migrations and existing local data

The deployed API skips `create_all`; Render's startup command runs committed Alembic revisions before starting the API. Local development retains SQLite startup table creation and its existing database. The current migrations are intended to create the schema on an empty Neon database. Do not run the demo seed script against production: it creates fictional organizations, sample inventory and demo credentials. Deploying does not copy data from your local SQLite file. For each future schema change, add and review a migration, commit it, and Render will apply it on startup before serving API traffic. Test schema changes against a disposable database before production. The free web service runs a single instance; avoid running manual migrations concurrently with a service startup.

### Production notes

- Authentication uses stateless 24-hour JWT bearer tokens. Keep `SECRET_KEY` stable across API restarts and instances or existing tokens will stop validating.
- `frontend/vercel.json` keeps React Router deep links working on Vercel.
- Uploaded inventory photos currently live in `backend/uploads`, which is ephemeral on standard Render instances. Configure persistent object storage before relying on uploads in production; listing records remain in Neon but uploaded files may be lost on restart or redeploy.
- Seeded demo users and sample records should not be treated as production onboarding or credentials.
- Deployment is not run as part of these instructions; create the external services and deploy only when ready.
