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
Copy-Item .env.example .env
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
