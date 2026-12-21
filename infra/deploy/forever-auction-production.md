# Forever auction worker on WowArcana

The web release uses the private DNS name `forever-auction:8192` on the production Compose network. A configured `FOREVER_AUCTION_URL` takes precedence. An explicit empty value disables the picker. Dev and staging require an explicit endpoint.

The worker runs as a separate Compose project without a published port. The production root is `/opt/gildra/forever-auction`. Use a root-owned release directory under `releases/<worker commit>`, the pinned catalog at `db.json`, and a dedicated `state/` owned by UID and GID 65534 with mode 0700. Never mount dev state or copy its queue. The worker commit can differ from the web commit. Check that the two revisions have identical trees under `scripts/forever-auction`.

Use the verified worker bundle from the corresponding dev release, including its REVISION and reference-engine. Verify its source files against the Git archive, the reference engine against the checked build and the catalog against CATALOG_SHA256 in variants.py. Pin FOREVER_PYTHON_IMAGE to the tested digest. Use the production Battle.net credentials through the host env file. The Compose file only passes the two required credential fields to the worker.

With production ownership and the deployment lock, start the worker before publishing the web app. From the release checkout, as root with the two variables exported, run

```sh
docker compose --env-file /opt/gildra/.env -f infra/deploy/compose.forever-auction-prod.yml up -d --wait --wait-timeout 90
docker exec gildra-web-1 node -e 'fetch("http://forever-auction:8192/health").then(r=>r.json()).then(console.log)'
```

Check the expected revision and readiness. After the web release, test both languages and a new private auction job, then replay the recommendations against its pinned prices. For a subsequent worker replacement, drain the old revision using the same queue protocol as activate-forever-market-dev.sh before switching. Keep the previous immutable release and image. To roll back, restore the previous web image and manifest using the host release procedure, then restore the prior worker release or stop the worker on a first deployment. Retain the production state directory.
