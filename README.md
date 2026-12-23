# Tile Showroom & Quotation App (Phase 1)

Mobile-first tile showroom catalogue, straight-lay calculator, itemized provisional quotation builder with PDF export, WhatsApp click-to-chat sharing, and authenticated admin management.

## Tech Stack
- **Frontend**: Next.js 15, React 19, TypeScript, Tailwind CSS (mobile-first)
- **Backend**: Python FastAPI, SQLAlchemy 2, Alembic, ReportLab (embedded Unicode TTF font `DejaVuSans` for `₹`)
- **Database**: PostgreSQL 16
- **Local Orchestration**: Docker Compose

## Quick Start (Docker Compose)

1. Copy the example environment file and set strong secrets (`POSTGRES_PASSWORD`, `JWT_SECRET`, `ADMIN_PASSWORD`):
   ```bash
   cp .env.example .env
   ```
   - `SEED_DEMO` defaults to `false` (empty catalogue until configured by Admin). Set `SEED_DEMO=true` only when you want clearly labelled sample products (all 13 tile types) and sample default showroom rates seeded on first startup.
   - Set `WHATSAPP_BUSINESS_NUMBER` (country code + digits, no `+`) and `PUBLIC_APP_URL`.
   - PostgreSQL binds only to `127.0.0.1:5432` for local access/testing.
   - When `APP_ENV=production`, the backend refuses to start with default or weak database, JWT, or admin passwords.

2. Start all services:
   ```bash
   docker compose up --build
   ```

3. Open in your browser (or phone on the same network):
   - **Catalogue**: `http://localhost:3000`
   - **Calculator**: `http://localhost:3000/calculator`
   - **Admin**: `http://localhost:3000/admin`
   - **API Docs**: `http://localhost:8000/docs`

## Local Development Without Docker

### Backend
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

## Running Tests

### Backend (`pytest`)
```bash
cd backend
pytest -v
```

### Frontend typecheck & production build
```bash
cd frontend
npm run typecheck
npm run build
```

## CSV Bulk Import Format
Admin supports bulk product upsert by `code` via `POST /api/admin/products/import-csv` or the **Admin > Products** UI. Required columns:
```
code,name,brand,tile_type,length_mm,width_mm,thickness_mm,finish,tiles_per_box,price_per_m2,stock_boxes,description,is_active
```
Accepted `tile_type` values:
`vitrified`, `double charge`, `GVT/PGVT`, `full body`, `ceramic`, `porcelain`, `wooden finish`, `parking`, `elevation`, `digital wall`, `designer/3D`, `marble-look`, `large-format`.

## Key Phase 1 Guarantees
- **Server-side pricing**: All prices, wastage %, tax %, discounts, and accessory rates are read from PostgreSQL; public calculator/quotation endpoints reject client-supplied pricing or rate overrides.
- **Public quotation privacy**: Public URLs and PDF downloads use a random `public_token` (`/quotations/<token>`), never the sequential quote number. Only authenticated admins can list or look up quotations by `quote_number`.
- **Deactivation**: Deleting a product in Admin marks `is_active=false` rather than hard-deleting, preserving historical quotation references.
- **Image uploads**: Restricted to JPEG, PNG, and WebP (validated via Pillow) up to `MAX_UPLOAD_BYTES` (default 5 MB).
- **Provisional PDF**: Every quotation and PDF embeds a Unicode TTF font (`DejaVuSans`) supporting `₹` and states: *"Provisional, subject to site measurement and stock confirmation"*.
