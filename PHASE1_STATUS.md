# Phase 1 Verification & Docker Setup Status

Last updated: 2026-12-23

## PART A: Setup
1. **System & Environment Check**: **PASS**
   - OS: Microsoft Windows 11 Home Single Language (Version `10.0.26300`, Build `26300`, 64-bit)
   - CPU / Virtualization: 13th Gen Intel Core i5-13420H; `Hyper-V Requirements: A hypervisor has been detected.`
   - Free Disk Space (`C:`): `150,569,136,128` bytes (~140.2 GiB free)
   - WSL Status: `Default Version: 2`; `docker-desktop` WSL2 distro active
2. **Install WSL & Docker Desktop (Elevated)**: **PASS**
   - `wsl --install --no-distribution` -> exit code `0`
   - `winget install -e --id Docker.DockerDesktop` -> Docker Desktop `4.103.0`, exit code `0`
3. **UAC / Licence / Restart**: **PASS** (UAC approved; no restart required)
4. **Docker Verification**: **PASS**
   - `Docker version 29.10.2, build 57d3ebd`
   - `Docker Compose version v5.8.1`
   - `docker run --rm hello-world` -> `Hello from Docker!`

## PART B: Verification
1. **Clean `docker compose down -v` & `docker compose up --build -d` (`SEED_DEMO=true`)**: **PASS**
   - `tiles-db-1` (healthy), `tiles-backend-1` (Alembic migration `0001_initial_schema` applied + demo seed loaded), `tiles-frontend-1` (built & serving on port 3000)
2. **Full `pytest` against PostgreSQL `tiles_test` (`TEST_DATABASE_URL`)**: **PASS**
   - Dialect: `postgresql psycopg`
   - `16 passed, 3 warnings in 18.96s` (including two-floor pooling check `N=40`, `required=42`, `boxes=21`, `billed=30.2400 m²`, `total=37042.56`)
3. **Two concurrent quotation requests**: **PASS**
   - `QT-2026-0001` & `QT-2026-0002` with distinct 43-char `public_token`s
4. **Persistence across `docker compose down` (no `-v`) & `up -d`**: **PASS**
   - Uploaded PNG (`/uploads/products/3/1fee7f2f411440feb7e414435b552c10.png`, 186 bytes) returned HTTP `200`
   - Quotation `QT-2026-0003` (`37042.56`) returned HTTP `200`
5. **375 px mobile flow + screenshots + PDF**: **PASS**
   - Catalogue -> Product (`SMP-GVT-003`) -> Calculator -> Quotation (`QT-2026-0004`) -> PDF (`45859` bytes, `%PDF-`) -> WhatsApp link (`https://tiles.example.com/quotations/...`)
