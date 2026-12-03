# Deploying to Azure

How the app is deployed: one Docker image (the built frontend served by the FastAPI backend) on
**Azure Container Apps**, data in **Azure Database for PostgreSQL**, and every secret in **Azure
Key Vault**, read by the app with its own managed identity. No secret is in the image, the repo,
the Container App's configuration or any command's output.

Live at: https://amazon-commerce-agent.kindwave-5b361be8.northeurope.azurecontainerapps.io

```
Browser ──► Container App  amazon-commerce-agent          (group: amazon-commerce-agent)
              ├─ frontend (built React files)
              └─ FastAPI: /threads, /ws/chat, /knowledge-bases, /health
                   │  secrets: Key Vault references, read with the app's managed identity
                   ├──► Key Vault  aca-kv-hiba                (group: amazon-commerce-agent)
                   └──► PostgreSQL amazon-commerce-agent-db-* (group: amazon-commerce-agent-rg)
                          threads, checkpoints, traces, knowledge base (pgvector)
```

## Resources

| Resource | Name | Group | Notes |
|---|---|---|---|
| PostgreSQL Flexible Server | `amazon-commerce-agent-db-29bf15` | `amazon-commerce-agent-rg` | Burstable B1ms, 32 GB, PostgreSQL 17, `vector` extension, TLS required |
| Key Vault | `aca-kv-hiba` | `amazon-commerce-agent` | Standard, Azure RBAC permission model |
| Container Apps environment | `amazon-commerce-agent-env` | `amazon-commerce-agent` | Consumption, logs off |
| Container App | `amazon-commerce-agent` | `amazon-commerce-agent` | 0.5 vCPU / 1 GiB, 0–1 replicas, system-assigned identity |
| Image | `ghcr.io/hiba-malhiss/amazon-commerce-agent:v1` | GitHub Container Registry | public package (no secrets in it) |

Region: **North Europe** (West Europe and Germany West Central don't allow PostgreSQL on a
Free Trial subscription).

Cost: about $0 on a Free Trial: B1ms + 32 GB is in the 12-month free services, Container Apps
stays within its monthly free grant with 0 replicas when idle, Key Vault charges per operation
(cents), GHCR is free, and there is no Log Analytics workspace. OpenAI and SearchAPI.io are
billed by them, as they are locally.

## Settings

| Variable | Kind | Value |
|---|---|---|
| `OPENAI_API_KEY` | secret | Key Vault `openai-api-key` |
| `SEARCHAPI_API_KEY` | secret | Key Vault `searchapi-api-key` |
| `DATABASE_URL` | secret | Key Vault `database-url`: `postgresql://<admin>:<password>@<server>.postgres.database.azure.com:5432/amazon_commerce_agent?sslmode=require` |
| `SQLALCHEMY_DATABASE_URL` | secret | Key Vault `sqlalchemy-database-url`: the same with `postgresql+psycopg://` |
| `KNOWLEDGE_BASE_WRITES` | plain | `false`: no uploads or deletions, so no Redis or Celery worker |
| `MAX_MESSAGES_PER_THREAD` | plain | `20` |
| `MAX_MESSAGES_PER_DAY` | plain | `300` |
| `MAX_RESPONSE_INPUT_TOKENS` | plain | `18000` |

`FRONTEND_DIST` is set by the Dockerfile. The database admin password exists only inside the two
Key Vault URLs and in `~/.amazon-commerce-agent-azure.env` on the deploying machine (mode 600,
outside the repo).

## Steps

### 1. The image
```bash
docker build -t amazon-commerce-agent:local .          # from the repo root (see Dockerfile)
docker tag amazon-commerce-agent:local ghcr.io/hiba-malhiss/amazon-commerce-agent:v1
gh auth token | docker login ghcr.io -u hiba-malhiss --password-stdin   # needs write:packages
docker push ghcr.io/hiba-malhiss/amazon-commerce-agent:v1
```
Then the package was made public (GitHub → Packages → amazon-commerce-agent → Package settings
→ Change visibility), so Azure pulls it without a stored GitHub token. Before publishing, the
image was checked for secrets: `.dockerignore` keeps `.env` files out, and it contains only
`.env.example`.

The build machine is x86_64, the platform Container Apps runs. On an Apple Silicon Mac, build
with `docker buildx build --platform linux/amd64`.

### 2. PostgreSQL
```bash
az postgres flexible-server create -g amazon-commerce-agent-rg -n amazon-commerce-agent-db-<suffix> \
  -l northeurope --tier Burstable --sku-name Standard_B1ms --storage-size 32 --version 17 \
  --admin-user <admin> --admin-password <generated> --public-access <your IP> --yes
az postgres flexible-server parameter set -g amazon-commerce-agent-rg -s <server> \
  --name azure.extensions --value VECTOR
az postgres flexible-server firewall-rule create -g amazon-commerce-agent-rg --server-name <server> \
  --name allow-azure-services --start-ip-address 0.0.0.0 --end-ip-address 0.0.0.0
az postgres flexible-server db create -g amazon-commerce-agent-rg --server-name <server> \
  --name amazon_commerce_agent
```
The admin password was generated (`openssl rand`) and saved to
`~/.amazon-commerce-agent-azure.env` (mode 600), never typed or printed.

### 3. The data (all local threads)
The local database (threads, messages, interactions, traces, LangGraph checkpoints, knowledge
base chunks with their embeddings) was copied with the PostgreSQL 17 tools inside the local
`amazon-commerce-postgres` container, the password passed in `PGPASSWORD`:
```bash
docker exec amazon-commerce-postgres pg_dump -U agent -d amazon_commerce_agent \
  -Fc --no-owner --no-privileges -f /tmp/app.dump
docker exec -e PGPASSWORD="$PG_PASSWORD" -e PGSSLMODE=require amazon-commerce-postgres \
  pg_restore -h <server>.postgres.database.azure.com -U <admin> -d amazon_commerce_agent \
  --no-owner --no-privileges /tmp/app.dump
```
Every table's row count matched afterwards (84 threads, 914 messages, 4,803 checkpoints,
28 knowledge chunks). The migration is part of the dump, so the container's
`alembic upgrade head` finds the database up to date.

### 4. Key Vault
- Created `aca-kv-hiba` (North Europe, Standard, permission model: Azure RBAC).
- Gave the deploying user **Key Vault Secrets Officer** on this vault only.
- Stored the 4 secrets with `az keyvault secret set --file <file> --encoding utf-8 -o none`. Each
  value was written to a temporary file in a `umask 077` folder that was deleted right after, so
  no value appeared in a command line, the process list, the shell history or the output. Each
  stored value was then checked against its source by SHA-256 hash, without printing it.

### 5. Container App
```bash
az containerapp env create -n amazon-commerce-agent-env -g amazon-commerce-agent \
  -l northeurope --logs-destination none
az containerapp create -n amazon-commerce-agent -g amazon-commerce-agent \
  --environment amazon-commerce-agent-env --image ghcr.io/hiba-malhiss/amazon-commerce-agent:v1 \
  --target-port 8000 --ingress external --min-replicas 0 --max-replicas 1 \
  --cpu 0.5 --memory 1.0Gi --system-assigned \
  --env-vars KNOWLEDGE_BASE_WRITES=false MAX_MESSAGES_PER_THREAD=20 MAX_MESSAGES_PER_DAY=300 \
             MAX_RESPONSE_INPUT_TOKENS=18000
# The app's identity may read secrets, in this vault only
az role assignment create --role "Key Vault Secrets User" \
  --assignee-object-id <app principalId> --assignee-principal-type ServicePrincipal \
  --scope <vault id>
# Secrets as Key Vault references: the app stores only the vault URL
V=https://aca-kv-hiba.vault.azure.net/secrets
az containerapp secret set -n amazon-commerce-agent -g amazon-commerce-agent --secrets \
  openai-api-key=keyvaultref:$V/openai-api-key,identityref:system \
  searchapi-api-key=keyvaultref:$V/searchapi-api-key,identityref:system \
  database-url=keyvaultref:$V/database-url,identityref:system \
  sqlalchemy-database-url=keyvaultref:$V/sqlalchemy-database-url,identityref:system
az containerapp update -n amazon-commerce-agent -g amazon-commerce-agent --set-env-vars \
  OPENAI_API_KEY=secretref:openai-api-key SEARCHAPI_API_KEY=secretref:searchapi-api-key \
  DATABASE_URL=secretref:database-url SQLALCHEMY_DATABASE_URL=secretref:sqlalchemy-database-url
```
The first revision fails to start (no keys yet); the update creates one that has them.

### 6. Lock-down
- Removed the database firewall rule for the deploying machine's IP (only needed for the data
  copy). The only rule left is `allow-azure-services`.
- `require_secure_transport` is on: connections to the database must use TLS.
- Checked that no secret value is in the repo, its git history or the image.

## Verification (done after deploying)
- `GET /health` → `{"status":"ok","indexing_worker":"off"}`
- The page and `/chat/<id>` load; `GET /threads` returns all 84 migrated threads.
- Uploading a document → 403 (writes are off).
- A policy question in a new thread is answered from the knowledge base.
- "tell me more about the second one" in a migrated thread fetches the right card's details,
  so the checkpoints moved too.
- `az containerapp secret list` shows only Key Vault URLs, no values.

## Day-to-day

**Deploy new code**
```bash
docker build -t ghcr.io/hiba-malhiss/amazon-commerce-agent:v2 .
docker push ghcr.io/hiba-malhiss/amazon-commerce-agent:v2
az containerapp update -n amazon-commerce-agent -g amazon-commerce-agent \
  --image ghcr.io/hiba-malhiss/amazon-commerce-agent:v2
```
A new Alembic migration runs on its own when the container starts.

**Change a key**: store a new version in Key Vault (portal: Key Vault → Secrets → the secret →
New version), then start a **new revision**, which reads the vault again:
`az containerapp update -n amazon-commerce-agent -g amazon-commerce-agent --revision-suffix <new-name>`
(portal: Container App → Containers → Edit and deploy → Create). A **restart is not enough**: the
running revision keeps its cached copy of the secret. Then deactivate the old revision (Revisions
and replicas), so it stops using resources. Nothing is rebuilt.

**Change a limit**: Container App → Containers → Edit and deploy → Environment variables.

**First visit after idle** takes about 20–40 s: with 0 minimum replicas the app sleeps when
unused (that's what keeps it free).

**Troubleshooting**: Container App → Revisions and replicas → the latest revision shows why it
didn't start (e.g. a vault it can't read: check the app's **Key Vault Secrets User** role).

**Delete everything**: delete the resource groups `amazon-commerce-agent` and
`amazon-commerce-agent-rg`, and the GHCR package.
