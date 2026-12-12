# Phase 5H — Docker Hub Publish Plan

Status: **prepared, not published.** No `docker push` was run, no tag was
pushed, no registry credentials were requested, read or printed.

## 1. Current state

| Item | Value |
|---|---|
| Local image | `carbonlens-msme:phase-5h` |
| Image ID | `790c9fbd897c` |
| Size | 944 MB layer usage; 220,491,253 bytes compressed accounting |
| Platform | `linux/amd64` |
| Local verification | PASS (41 API checks, real-browser check, restart, graceful stop) |
| `docker login` state | **Not authenticated** |
| Registry namespaces configured in repo | **None found** |

Authentication evidence: `%USERPROFILE%\.docker\config.json` contains no
registry entries under `auths` (credential helper `credsStore: desktop` only).
`docker push` would therefore prompt for credentials / fail. The repository's
Git remote is `https://github.com/Yogesh-004/carbonlens.git` — a GitHub
account, **not** evidence of a Docker Hub namespace. Per the phase rules, no
namespace or repository name is invented here.

## 2. Decisions required from you before any push

1. **Docker Hub namespace** (user or organization) and **repository name**.
   Proposed default, pending your confirmation:
   `<your-namespace>/carbonlens-msme`.
2. **Visibility**: public or private repository. A private repo requires
   registry credentials wherever the image is pulled (and counts against the
   free private-repo quota — verify current limits).
3. **Tag strategy**. Proposed:
   - `phase-5h` — human-readable milestone tag (already local).
   - `5h-20261212` — immutable date tag.
   - `latest` — only if you explicitly want a moving pointer.
4. **Platform**: amd64-only (current build) or multi-arch
   (`linux/amd64,linux/arm64`) via `docker buildx`.
5. **Purpose**: image registry backup/transfer only, or the deployment source
   for Render. (Phase 5G's prepared path builds from the repository; using
   Docker Hub instead is a separate decision.)

## 3. Pre-publish gate (all currently satisfied except namespace/login)

- [x] Image builds from the project Dockerfile.
- [x] Container starts, health check passes, graceful shutdown works.
- [x] Registration/login/business/carbon/recommendation/upload/extract/download
      verified with production auth.
- [x] Cross-tenant access denied (404) for businesses, documents, downloads and
      activities.
- [x] Restart persistence verified.
- [x] Image audit: non-root, no `.env`, no database, no private uploads, no
      tests/docs/venv, no dev packages.
- [x] Backend suite 115 passed; workflow suite 136 PASS / 0 FAIL.
- [ ] **Namespace/repository confirmed by you.**
- [ ] **Docker Hub authentication performed by you** (interactive; never paste
      a password or access token into chat).

## 4. Exact commands for after approval

```powershell
# 1. Authenticate (interactive prompt; do not put credentials in scripts)
docker login

# 2. Tag the verified local image
docker tag carbonlens-msme:phase-5h <namespace>/carbonlens-msme:phase-5h
docker tag carbonlens-msme:phase-5h <namespace>/carbonlens-msme:5h-20261212

# 3. Push
docker push <namespace>/carbonlens-msme:phase-5h
docker push <namespace>/carbonlens-msme:5h-20261212

# 4. Record the immutable digest for deployment pinning
docker image inspect <namespace>/carbonlens-msme:phase-5h `
  --format '{{index .RepoDigests 0}}'
```

If a multi-arch image is required (not built in this phase):

```powershell
docker buildx build --platform linux/amd64,linux/arm64 `
  -t <namespace>/carbonlens-msme:phase-5h --push .
```

## 5. Post-publish checks

- Pull the image on a clean machine/context and re-run
  `docker run ... /api/health` plus one authenticated flow.
- Confirm the digest in Docker Hub matches the recorded `RepoDigests` value.
- If Render pulls from Docker Hub, pin by digest (or immutable tag) rather than
  `latest`, and configure `DATABASE_URL`, `STORAGE_BACKEND=supabase` and the
  Supabase credentials as Render environment variables — never in the image.
- Keep the local `carbonlens-msme:phase-5h` image until the registry copy is
  verified.

## 6. Rollback / cleanup

- Remove a bad tag: Docker Hub UI or
  `docker rmi <namespace>/carbonlens-msme:<tag>` locally; delete the remote tag
  in the repository settings.
- Roll back deployments to the previously recorded digest.
- No image layer contains credentials or user data, so a removed tag does not
  require secret rotation.

## 7. What remains blocked

Publishing is blocked only on your explicit confirmation of the namespace,
repository, visibility and tag, plus your interactive `docker login`. Nothing
else is pending on the technical side for the amd64 image.
