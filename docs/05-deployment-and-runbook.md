# Deployment Guide & Operational Runbook — Solia

**Target Stack:** Render (Docker FastAPI API) + Vercel (Mobile-First React PWA) + Supabase (PostgreSQL + Private Storage + Auth) + Direct SUNAT `SEE del Contribuyente`  
**Related Docs:** [Architecture](03-architecture.md), [Data Model](04-data-model.md), [ADR-0004](adr/0004-sunat-xmldsig-sha256-and-local-wsdl.md), [ADR-0005](adr/0005-supabase-persistence-and-secret-encryption.md), [ADR-0006](adr/0006-fastapi-supabase-jwt-rls-and-fpdf2.md)

---

## 1. Deploying `solia-api` on Render

Solia ships a root [Dockerfile](../Dockerfile) and [render.yaml](../render.yaml) Blueprint. On container boot, [scripts/start_prod.sh](../scripts/start_prod.sh) automatically runs `alembic upgrade head` (including the Supabase RLS lockdown migration `0002_enable_rls_lockdown`) and starts `uvicorn` with `--proxy-headers` enabled.

### Required Environment Variables in Render

| Variable | Example / Value | Notes |
| :--- | :--- | :--- |
| `APP_ENV` | `production` | Activates fail-fast startup validation (`validate_production_settings`) |
| `DATABASE_URL` | `postgresql+psycopg://postgres.<ref>:<pwd>@...pooler.supabase.com:5432/postgres` | Supabase Session Pooler URI (IPv4 compatible) |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` | Used for JWKS JWT verification and Storage REST |
| `SUPABASE_SERVICE_ROLE_KEY` | `sb_secret_...` | Secret server-side key for private `sunat-artifacts` uploads |
| `SUPABASE_STORAGE_BUCKET` | `sunat-artifacts` | Private bucket (never public) |
| `SOLIA_MASTER_KEY` | `<32-byte Fernet key>` | Encrypts `.pfx`, `pfx_password`, `sol_password`, and HMAC share links |
| `LLM_PROVIDER` | `gemini` | Primary AI drafting provider (`gemini` or `groq`) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Configurable without code changes |
| `GEMINI_API_KEY` | `<Google AI Studio key>` | Paid/zero-training tier recommended under Peru Law No. 29733 |
| `IDENTITY_API_TOKEN` | `<Decolecta Bearer token>` | Optional; falls back cleanly to local cache + manual entry if omitted |
| `CORS_ORIGINS` | `https://solia.vercel.app` | Exact comma-separated HTTPS origin(s); wildcard `*` is rejected in prod |
| `PUBLIC_BASE_URL` | `https://solia-api.onrender.com` | Public HTTPS URL embedded in signed WhatsApp PDF share links |

### Fail-Fast Production Startup Guard
When `APP_ENV=production`, `validate_production_settings()` aborts startup immediately if:
- Any of `DATABASE_URL`, `SOLIA_MASTER_KEY`, `SUPABASE_URL`, `PUBLIC_BASE_URL`, or `CORS_ORIGINS` is missing.
- `CORS_ORIGINS` contains `*`.
- `PUBLIC_BASE_URL` points to `localhost`, `127.0.0.1`, `0.0.0.0`, or `::1`.

### Render Plan Note: Free vs. Starter Cold Starts
- **Free plan:** Spins down after 15 minutes of inactivity; the next request experiences a **30–50 second cold start** (plus `alembic upgrade head`). Acceptable only for initial staging or portfolio demos.
- **Starter plan (\$7/month):** Always-on instance with zero cold starts—strongly recommended once real MYPE sellers issue Boletas/Facturas at point of sale so customers are never kept waiting at the counter.

---

## 2. Deploying `frontend/` (PWA) on Vercel

1. Import the GitHub repository in Vercel and set **Root Directory** to `frontend`.
2. Vercel auto-detects Vite (`npm run build`, output directory `dist`) and applies [frontend/vercel.json](../frontend/vercel.json) (SPA fallback rewrites + `Cache-Control: no-cache, no-store, must-revalidate` on `/sw.js` and `/manifest.webmanifest`).
3. Configure the exact frontend environment variables in Vercel Project Settings:

| Variable | Value |
| :--- | :--- |
| `VITE_API_BASE_URL` | `https://solia-api.onrender.com` (Render HTTPS URL, no trailing slash) |
| `VITE_SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `VITE_SUPABASE_PUBLISHABLE_KEY` | `sb_publishable_...` (public client key only; never the secret key) |

4. **Cross-Origin & Auth Wiring:**
   - Add the final Vercel HTTPS URL (e.g., `https://solia-app.vercel.app`) to Render's `CORS_ORIGINS` environment variable and redeploy Render.
   - In **Supabase Dashboard → Authentication → URL Configuration**, set **Site URL** to your Vercel HTTPS URL and add it to **Redirect URLs**.
   - Verify `GET https://<render-url>/health` returns `{"status":"ok","service":"solia"}`, log in on the PWA, and verify the browser installs the PWA cleanly on mobile ("Add to Home Screen").

---

## 3. Pre-Production Secret Rotation Checklist

Before onboarding any real taxpayer RUC (`sunat_env=prod`), complete every item below:

- [ ] **Rotate Supabase PostgreSQL password** (Database Settings → Reset Database Password) and update `DATABASE_URL` in Render and your local admin `.env`.
- [ ] **Rotate Supabase `service_role` / `sb_secret_...` key** if it was ever shared or used in local notebooks, and update `SUPABASE_SERVICE_ROLE_KEY` in Render.
- [ ] **Generate a brand-new production `SOLIA_MASTER_KEY`**:
  ```bash
  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
  ```
  Store one encrypted offline backup (e.g., Bitwarden/1Password). **Never lose this key**: encrypted `.pfx` certificates and SOL passwords in `companies` cannot be decrypted without it.
- [ ] **Verify Supabase RLS lockdown** is active (`alembic current` shows `0002_enable_rls_lockdown (head)`) so the public PostgREST API exposes zero tables.
- [ ] **Deactivate Beta RUC `20000000001`** in production PostgreSQL so sellers never emit against Beta by mistake:
  ```sql
  UPDATE companies SET is_active = FALSE WHERE ruc = '20000000001';
  ```
- [ ] **Verify SUNAT Prod RSA-SHA256 acceptance** (per [ADR-0004](adr/0004-sunat-xmldsig-sha256-and-local-wsdl.md)): emit one small test Boleta (`S/ 1.00`) in Production, confirm CDR `ResponseCode: 0`, and immediately void it via Credit Note (`07`, reason `01`).

---

## 4. Onboarding Real RUC 20 Companies & Canonical Catalogs

### Step 4.1 — Create a Dedicated Secondary SOL User (SUNAT Clave SOL)
Never use the primary `ADMIN` SOL user. Inside SUNAT Operaciones en Línea (*Administración de Usuarios Secundarios*), create a dedicated secondary user (e.g., `SOLIAAPI`) with permissions strictly scoped to **SEE del Contribuyente** electronic invoicing.

### Step 4.2 — Onboard the Company with `scripts/onboard_company.py`
Run the idempotent onboarding script from an administrator workstation pointing to the production `DATABASE_URL` and `SOLIA_MASTER_KEY` (omit password flags to enter them safely via hidden prompt, keeping secrets out of shell history):

```bash
python scripts/onboard_company.py \
  --ruc 20123456789 \
  --legal-name "MI EMPRESA S.A.C." \
  --trade-name "MUEBLERÍA MI EMPRESA" \
  --address "AV. EL SOL 1450" \
  --ubigeo 150142 \
  --department LIMA \
  --province LIMA \
  --district "VILLA EL SALVADOR" \
  --sunat-env prod \
  --sol-user SOLIAAPI \
  --pfx-path certs/20123456789.pfx
```

The script automatically:
1. Validates the `.pfx`/`.p12` password and private key **before** writing to PostgreSQL.
2. Prints the certificate's **Subject CN** and **expiration date** (warning if expired or expiring within 30 days).
3. Encrypts `.pfx`, `pfx_password`, and `sol_password` with `FernetSecretCipher` and initializes series `F001`, `B001`, `FC01`, `BC01`.
4. Exits cleanly without overwriting if the RUC already exists (pass `--rotate-credentials` only when intentionally rotating a certificate or SOL user).

> **Multi-RUC Isolation Guarantee:** `ZeepSunatGateway` routes strictly using each company row's `sunat_env` (`prod` → `https://e-factura.sunat.gob.pe/ol-ti-itcpfegem/billService` and `billConsultService`; `beta` → `e-beta.sunat.gob.pe`) using bundled local WSDLs—a global Beta default never leaks into a Production company.

### Step 4.3 — Import Cleaned Canonical Catalog with `scripts/import_catalog.py`
Prepare a JSON file following [scripts/catalog_template.example.json](../scripts/catalog_template.example.json) (all prices quoted as decimal strings—floats are rejected). Always preview with `--dry-run` first:

```bash
python scripts/import_catalog.py --ruc 20123456789 --file catalog_20123456789.json --dry-run
python scripts/import_catalog.py --ruc 20123456789 --file catalog_20123456789.json
```

Pass `--update-existing` when intentionally refreshing `suggested_price`, `min_price`, or `category` for existing canonical names.

---

## 5. Operational Incident Playbook

### Incident A — Receipt Stuck in `PENDING_VERIFICATION` (SUNAT Timeout / `0100–1999`)
**Cause:** SUNAT SOAP endpoint timed out, dropped the connection, or returned a temporary system exception (`0100–1999`). The correlative is already assigned and PDF release remains blocked by the **No-CDR, No-PDF** gate.  
**Resolution:**
1. Open the receipt in the PWA **Historial** tab (marked with the amber `Pendiente` badge) and click **Verificar en SUNAT**, or call:
   ```bash
   POST /api/v1/receipts/{receipt_id}/reconcile
   ```
2. Solia queries SUNAT `billConsultService` (`getStatusCdr`) using the company's `sunat_env`:
   - If SUNAT returns CDR `0` or `4000–4999` (accepted with observations), Solia stores the recovered CDR XML in `sunat-artifacts`, transitions the receipt to `ACCEPTED`, and unlocks the PDF.
   - If SUNAT returns `2000–3999` or "document does not exist", the receipt transitions to `REJECTED` and the seller can re-issue cleanly on the next correlative.
   - If SUNAT is still unreachable, the receipt stays in `PENDING_VERIFICATION`—retry again after 2–5 minutes.

### Incident B — Digital Certificate (`.pfx`) Expiring Soon or Expired
**Detection:** Monitor expiration dates printed by `onboard_company.py` and keep a calendar reminder 30 days prior to `not_valid_after_utc`.  
**Resolution:**
1. Obtain the renewed `.pfx`/`.p12` from SUNAT CD-T (Certificado Digital Tributario) or accredited CA.
2. Rotate immediately with zero downtime:
   ```bash
   python scripts/onboard_company.py \
     --ruc 20123456789 \
     --legal-name "MI EMPRESA S.A.C." \
     --trade-name "MUEBLERÍA MI EMPRESA" \
     --address "AV. EL SOL 1450" \
     --ubigeo 150142 \
     --department LIMA \
     --province LIMA \
     --district "VILLA EL SALVADOR" \
     --sunat-env prod \
     --sol-user SOLIAAPI \
     --pfx-path certs/20123456789_renewed.pfx \
     --rotate-credentials
   ```
3. Shred/delete the local `.pfx` copy from any temporary workstation folder once verified.

### Incident C — Suspected Compromise of a Secondary SOL User
**Resolution:**
1. Log into SUNAT Operaciones en Línea immediately and **disable or change the password** of the affected secondary SOL user (or create a new secondary user such as `SOLIAAPI2`).
2. Run `scripts/onboard_company.py ... --sol-user SOLIAAPI2 --rotate-credentials` to replace the encrypted SOL credentials in PostgreSQL.
3. Inspect structured Render logs (`solia.sunat` and `solia.http` JSON entries—correlated by `request_id` and `ruc`) and SUNAT's *Consulta de Comprobantes Emitidos* to verify no unauthorized receipts were submitted.
4. If any unauthorized Supabase Auth user session is suspected, revoke sessions in **Supabase Dashboard → Authentication → Users**.
