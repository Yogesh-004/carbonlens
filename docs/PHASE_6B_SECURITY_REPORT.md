# Phase 6B — Security Report

Status: **application, configuration and storage authorization reviewed and tested locally; live Supabase RLS deny-all applied in Phase 6C (see `PHASE_6C_SECURITY_BACKUP_READINESS.md`). Dashboard Data API toggle confirmation remains an operator action.**

No real credentials, project refs or confidential documents are included in
this report or the repository.

---

## 1. Secrets and credential boundaries

| Secret | Where it lives | Never appears in |
|---|---|---|
| `DATABASE_URL` (contains DB password) | Render environment / local password manager | Git, frontend, logs, screenshots |
| `SUPABASE_S3_ACCESS_KEY` | Render environment | Git, frontend bundle, Docker build args |
| `SUPABASE_S3_SECRET_KEY` | Render environment | Git, frontend bundle, request URLs, logs |
| `GEMINI_API_KEY` (optional) | Render environment | Git, frontend |
| `CARBONLENS_CLAIM_CODE` (optional) | Render environment | Git, frontend |
| Supabase `service_role` key | **Not created/used** | Anywhere |

Verified:

- `frontend/src` and `frontend/.env.example` contain no
  `SUPABASE_S3_ACCESS_KEY`, `SUPABASE_S3_SECRET_KEY`, `SUPABASE_URL` or
  `service_role` reference.
- The frontend has no Supabase client dependency; it calls FastAPI with
  `credentials: 'include'`.
- The Dockerfile contains no secret build arguments. Runtime secrets arrive as
  environment variables.
- The application never logs credentials. Storage errors report only an HTTP
  status code; the exception log records method and path, not headers or
  bodies.
- A signed URL contains the access-key **ID** in `X-Amz-Credential` (an
  identifier, not the secret) and a signature; the secret key is never placed
  in a URL.
- The public bucket URL pattern (`/object/public/`) is absent from the storage
  code and is not generated anywhere.

**Action:** rotate the S3 key pair immediately if it is ever pasted into chat,
a commit, a screenshot or a ticket. Rotate the database password from
**Settings → Database → Reset database password** if it is exposed.

---

## 2. Bucket privacy and signed downloads

- Bucket name: `documents`.
- Bucket must be **Private**. Do not add public read/download policies.
- The app uses server-side S3 access keys. These keys bypass storage RLS and
  have full S3 access; that is why they must remain backend-only.
- A download is authorised in this order:
  1. Resolve the `Document`.
  2. Assert business/document ownership (uniform 404 on failure).
  3. Only then mint a short-lived presigned GET URL.
- A foreign user receives `404` and does **not** cause a signed URL to be
  minted (verified with a call counter).
- Signed URLs default to 300 seconds; configuration is bounded to
  1–604800 seconds (SigV4 maximum).
- Signed URLs are bearer tokens: anyone who obtains one before expiry can use
  it. Keep the TTL short and avoid logging/forwarding the URL. The app returns
  it as a 302 `Location`, not as a stored/public value.

**Live check:** after project creation, confirm the bucket is private and that
a public `/object/public/...` request fails.

---

## 3. Data API and RLS

This is the most important Supabase-specific control.

The application connects directly to PostgreSQL as the `postgres` role and
uses its own session/ownership model. It does **not** use the Supabase Data API
(PostgREST), `anon` key, `authenticated` role or `service_role` key.

However, Supabase can automatically grant Data API roles access to new tables
in `public`. If those tables are exposed without RLS, anyone with the public
`anon` key (which is public by design) could read or modify application data.
Do one of these:

### A. Disable the Data API (recommended)

**Integrations → Data API → Enable Data API: OFF.**

The FastAPI application is unaffected. There is no REST/GraphQL database
surface to attack.

### B. Keep the Data API but deny access

After the first startup creates the tables, run in the SQL Editor:

```sql
do $$
declare r record;
begin
  for r in select tablename from pg_tables where schemaname = 'public'
  loop
    execute format('alter table public.%I enable row level security', r.tablename);
    execute format('revoke all on table public.%I from anon, authenticated', r.tablename);
  end loop;
end $$;

do $$
declare r record;
begin
  for r in select sequencename from pg_sequences where schemaname = 'public'
  loop
    execute format('revoke all on sequence public.%I from anon, authenticated', r.sequencename);
  end loop;
end $$;

alter default privileges for role postgres in schema public
  revoke all on tables from anon, authenticated;
alter default privileges for role postgres in schema public
  revoke all on sequences from anon, authenticated;
```

Also disable **Automatically expose new tables** in the Data API settings.

RLS with no policies denies every row to `anon`/`authenticated`. It is a
database safety net, **not** a replacement for the application's ownership
checks. The FastAPI checks remain the primary authorization boundary.

Do not connect the application as `anon` or `authenticated`; it would then be
subject to RLS and would not behave as designed. Do not create or store a
`service_role` key; it bypasses RLS.

---

## 4. Application authentication and authorization

| Control | Implementation |
|---|---|
| Password storage | PBKDF2-HMAC-SHA256, 600,000 iterations, per-password salt; no plaintext |
| Session token | Opaque random token; only SHA-256 hash stored in `auth_sessions` |
| Session delivery | HttpOnly cookie `cl_session`; Bearer token supported for API clients |
| Cookie flags | `HttpOnly`, `Secure` in production, `SameSite=lax`, path `/`, 7-day TTL |
| Session expiry | Stored as naive UTC; 7-day TTL is timezone-independent (fixed in Phase 6B) |
| Login rate limit | In-process sliding window (10 attempts / 300 s by default) |
| Ownership failures | Uniform `404` to avoid leaking existence |
| Legacy data | Businesses with `owner_user_id = NULL` are invisible until claimed with an operator-issued `CARBONLENS_CLAIM_CODE` |
| Registration | Rejects duplicate email; no auto-linking of legacy businesses |

Verified: production cookies are `HttpOnly`, `Secure` and `SameSite=lax`;
foreign business/document/activity requests return `404`; session tokens are
hashed; duplicate token hashes are rejected by a unique constraint.

**Demo limitations (documented, not hidden):**

- No email verification, password reset, MFA or account lockout beyond the
  in-process rate limit.
- The rate limiter is per-process; a multi-instance deployment would need a
  shared limiter.
- No CSRF token. The session cookie is `SameSite=lax`, and state-changing API
  calls are JSON/form requests; this is acceptable for the demo but should be
  revisited before handling sensitive production accounts.
- No malware/antivirus scanning of uploaded PDFs.

---

## 5. Transport, CORS and headers

| Control | Status |
|---|---|
| PostgreSQL TLS | `sslmode=require` injected for remote hosts; live Supabase handshake pending |
| Certificate verification | Not enabled by default (`require` encrypts but does not verify). Optional `verify-full` needs the Supabase root certificate in the image. |
| HTTPS/HSTS | Production adds `Strict-Transport-Security: max-age=31536000; includeSubDomains` |
| CORS | Restrictive list; production validation rejects `*` |
| Same-origin frontend | `CARBONLENS_SERVE_FRONTEND=true`; session cookie is first-party |
| CSP | Production CSP restricts scripts/styles/connections to self; `frame-ancestors 'self'` |
| Other headers | `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Permissions-Policy`, `X-Frame-Options: SAMEORIGIN` |
| Document iframe exemption | `/api/documents/*/original` is exempt from `X-Frame-Options` because the app frames its own owner-checked preview; ownership is enforced in the handler |

For Render, set `CORS_ORIGINS=https://<service>.onrender.com` (or leave the
same-origin default). Never use `*` in production.

---

## 6. Upload safety

- Allowed extensions: `.pdf`, `.jpg`, `.jpeg`, `.png`.
- Content signatures are checked (`%PDF-`, PNG/JPEG magic bytes), not just the
  extension or declared MIME.
- Size is capped by `MAX_UPLOAD_BYTES` (10 MB default; Supabase Free allows
  50 MB per file).
- Filenames are reduced to a safe basename and sanitized to
  `[A-Za-z0-9._-]`, max 120 characters.
- Object keys are `<business_id>/<uuid>_<safe_name>`; no user-controlled path
  traversal.
- Duplicate content for the same business is rejected by SHA-256 before a
  remote write and by a database unique constraint.
- If metadata commit fails after a write, the just-written object/file is
  removed to avoid a new orphan.

Residual risk: PDFs may contain active content and are served inline for the
app's preview. The browser's PDF sandbox is the mitigation; there is no
server-side PDF sanitizer. Do not upload untrusted documents in a high-risk
deployment without adding one.

---

## 7. Logging and error behavior

- No credential values are logged.
- `Unhandled error on <method> <path>` logs the route, not the body, headers or
  query string.
- Storage failures return generic 503/500 messages; detailed HTTP status codes
  are not exposed to the client beyond the generic message.
- The signed URL includes the access-key ID and signature, but not the secret.
  Do not log the full `Location` header in production.

---

## 8. Free-tier security caveats

| Caveat | Impact | Mitigation |
|---|---|---|
| No automatic backups on Free | Data loss risk | Manual `pg_dump`/Supabase CLI exports; storage object copy |
| 1-day log retention | Limited incident investigation | Export logs if needed; do not rely on long retention |
| Project pauses after 1 week inactivity | Demo unavailable until restored | Accept for demo or schedule activity/unpause |
| Shared compute | Noisy-neighbour/latency variability | Demo only; monitor |
| 500 MB DB / 1 GB storage / 5 GB egress | Capacity/egress exhaustion | Use synthetic data; short signed-URL TTL; monitor usage |
| No PITR | Coarse recovery | Manual exports |

No paid upgrade is required or performed in Phase 6B.

---

## 9. Verification checklist

- [x] No frontend Supabase credentials or client.
- [x] No service-role key used.
- [x] S3 secret never in URLs or logs.
- [x] Bucket private by design; no public URL code.
- [x] Owner check before signed URL.
- [x] Foreign access returns 404 and mints no URL.
- [x] Signed URL TTL bounded and short.
- [x] Production cookies Secure + HttpOnly.
- [x] Restrictive CORS; `*` rejected.
- [x] Production CSP/HSTS.
- [x] Session tokens hashed; passwords PBKDF2.
- [x] Upload type/size/signature/safe-name validation.
- [x] Orphan cleanup on metadata failure.
- [x] Data API/RLS guidance documented.
- [x] Live Supabase bucket privacy and S3 keys verified (operator).
- [x] Live Data API deny-all applied via SQL (RLS 17/17, anon/authenticated grants revoked; dashboard master-toggle readout still BLOCKED without CLI).
- [x] Live signed-URL expiry verified (operator).
- [x] Live TLS handshake verified (client `ssl_in_use=true`; migration precheck `pg_stat_ssl` TLSv1.3/256-bit).
