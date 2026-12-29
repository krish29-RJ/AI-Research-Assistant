# Render hosted inference API (separate from the local helper)

This service is a small hosted inference gateway for the static `web/` application. It is deliberately separate from `api/server.py`, which remains the local desktop/helper API and retains its local Ollama/SearXNG assumptions.

## Render Blueprint

The repository-root `render.yaml` defines a Free web service with:

- Build: `pip install .`
- Start: `uvicorn api.hosted_server:app --host 0.0.0.0 --port $PORT`
- Health check: `/healthz`
- Automatic deploys: disabled

After creating the service from the `web-version` branch, set these environment variables in Render:

- `CLOUDFLARE_API_TOKEN`: the secret Workers AI token; never put it in Git or frontend variables.
- `CLOUDFLARE_ACCOUNT_ID`: the Cloudflare account ID.
- `CLOUDFLARE_MODEL`: defaults to `@cf/ibm-granite/granite-4.0-h-micro`.
- `CORS_ALLOW_ORIGINS`: comma-separated exact origins allowed to call the browser API, including the final Vercel production origin and any approved preview origin.

Do not set `CLOUDFLARE_API_TOKEN` in Vercel. The browser must never receive it.

## Endpoints

- `GET /healthz`: Render liveness check; does not verify Cloudflare credentials or inference.
- `GET /api/ai/status`: provider/model configuration status; never returns the token.
- `POST /api/ai/generate`: accepts `{ "messages": [{"role":"user","content":"..."}], "max_tokens": 384, "temperature": 0.2 }` and returns `{ "response": "...", "model": "...", "provider": "cloudflare-workers-ai" }`.

The endpoint limits message count, input characters and output tokens. It also applies an in-memory service-wide limit of 20 inference requests per minute per running process. This is a demo safeguard, not durable abuse prevention: the counter resets on restart and is not shared across multiple instances. Do not treat this as production-grade authentication or rate limiting.

## Important integration and privacy boundaries

- This gateway does not replace or modify the local helper in `api/server.py`.
- The current static frontend does not call this gateway yet. Frontend integration remains a separate task for the frontend developer.
- PDF parsing and evidence validation remain in the browser. Only message content explicitly submitted to `/api/ai/generate` is sent through Render to Cloudflare. Do not send whole PDFs or extracted document text without an explicit product/privacy decision.
- The endpoint is publicly reachable after deployment. CORS restricts browser origins but is not authentication; non-browser clients can call it. The in-memory request limit is not a complete abuse control. Keep the Cloudflare account on its Free plan and monitor its daily Workers AI allocation.
- Render Free filesystems are ephemeral. This service intentionally does not store uploaded PDFs, reports, or user data.

## Current verification

The local focused tests for this service cover health, secret non-disclosure, request forwarding, origin rejection, input validation and missing credentials. They mock the Cloudflare HTTP request; they do not prove that the Cloudflare token or model has completed a live inference request.
