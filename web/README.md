# Resident Console

The web console for Resident: a server-rendered, zero-dependency app over the
repository's own records -- benchmark runs, sealed-key receipts, claims and the
bundled demo repos. Every number drills down to the recorded run, session and
sealed key that produced it.

It is **read-only**: no auth, no database, no writes, no shell and no outbound
network from the server. **No credentials are stored in this repository.**

## Run locally

From the repository root:

```bash
python3 web/server.py --port 8080
```

Then open <http://localhost:8080>. `GET /healthz` returns `{"ok": true}`.

## Tests

```bash
python3 web/test_server.py
```

The tests cover the JSON API and the path guard (the demo-repo allowlist).

## Deploy to Railway

The repository is one Railway service: `Procfile` starts the server with the
`PORT` Railway provides, and `railway.json` sets the Nixpacks builder, the
`/healthz` health check and restart-on-failure.

```bash
railway login        # or export RAILWAY_TOKEN=... for a non-interactive session
railway init         # create the project/service for this repo
railway up           # build and deploy from the repo root
railway domain       # give the service a public URL
```

Railway credentials come from your environment or the login above; none are
committed to the repo.
