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

The Railway project `resident-console`, the service `console` and the public domain
`console-production-7553d36f.up.railway.app` already exist (created through Railway's
GraphQL API with a workspace token). The domain answers 404 until the first deploy.

What is still needed: Railway's GitHub app must be installed and granted access to
`tejas0111/resident`. Until it is, Railway refuses to create the deployment trigger
("no one in the project has access to it").

Once the repo is authorized:

- every push to `main` builds and deploys the service automatically;
- or deploy from a logged-in CLI with `railway up`;
- then check `GET https://console-production-7553d36f.up.railway.app/healthz`.

The repository is one Railway service: `Procfile` starts the server with the `PORT`
Railway provides, and `railway.json` sets the Nixpacks builder, the `/healthz` health
check and restart-on-failure. No credentials are committed to the repo.
