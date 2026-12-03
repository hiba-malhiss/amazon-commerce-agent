# Azure setup from scratch (portal steps)

Details and the reasons behind each step: [deploy-azure.md](deploy-azure.md).
⚠ marks a portal **default you must change** (several defaults cost money).

0. **Before you start**: you need Owner or Contributor on the subscription. If creating a
   service fails with "not registered": Subscriptions → Resource providers → register
   `Microsoft.App` and `Microsoft.DBforPostgreSQL`.

1. **Create a Resource group** → region North Europe.

2. **Create an Azure Database for PostgreSQL flexible server** in that group
   - Workload type: ⚠ **Development** (the default, Production, picks a paid size)
   - ⚠ *Configure server*: compute tier **Burstable**, size **Standard_B1ms**, storage
     **32 GiB** (the defaults are General Purpose and 128 GiB: paid). Free with these.
   - High availability ⚠ **off**, geo-redundant backup **off**
   - Version **17**, region **North Europe**
   - Authentication: PostgreSQL; set the admin user + password (save the password: Azure
     won't show it again)
   - Networking: public access; ⚠ tick *Allow public access from any Azure service* (off by
     default: the app can't reach the database without it)
   - Server parameters → `azure.extensions` → add **VECTOR**
   - Databases → add `amazon_commerce_agent`

3. **Create a Key Vault** in that group
   - Pricing tier **Standard**
   - Access configuration → ⚠ check it's *Azure role-based access control* (not *Vault
     access policy*)
   - Access control (IAM) → give **yourself** the role **Key Vault Secrets Officer**
   - Secrets → add `openai-api-key`, `searchapi-api-key`, `database-url`,
     `sqlalchemy-database-url`. The two database URLs:
     - `postgresql://<user>:<password>@<server>.postgres.database.azure.com:5432/amazon_commerce_agent?sslmode=require`
     - the same, starting with `postgresql+psycopg://`

4. **Publish the image**: on your computer, from the repo root (no portal option: the image
   is built from your code)
   - `gh auth refresh -s write:packages` (once), then
     `gh auth token | docker login ghcr.io -u <you> --password-stdin`
   - `docker build -t ghcr.io/<you>/amazon-commerce-agent:v1 .` (on an Apple Silicon Mac:
     `docker buildx build --platform linux/amd64 …`)
   - `docker push ghcr.io/<you>/amazon-commerce-agent:v1`
   - GitHub → Packages → ⚠ make it **Public** (new packages are private: Azure can't pull)

5. **Create a Container App** in that group, region **North Europe** (same as the database)
   - Environment → *Create new*: plan ⚠ **Consumption only**; Monitoring → ⚠ **Don't save
     logs** (the default creates a paid Log Analytics workspace); zone redundancy off
   - Container: ⚠ untick *Use quickstart image*; source *Docker Hub or other registries*,
     **Public**, server `ghcr.io`, image `<you>/amazon-commerce-agent:v1`; CPU **0.5**,
     memory **1 Gi**
   - Ingress: ⚠ **enabled**, ⚠ *Accepting traffic from anywhere*, type HTTP (transport Auto
     supports the WebSocket), ⚠ target port **8000** (the default is 80); insecure
     connections off
   - Scale: min **0**, ⚠ max **1** (the default allows 10)
   - Its first start fails (no keys yet): expected, step 6 fixes it

6. **Connect the app to the vault**
   - Container App → Identity → System assigned → **On**
   - Key Vault → Access control (IAM) → give the **app** the role **Key Vault Secrets User**
   - Container App → Secrets → add the 4 as **Key Vault references**
   - Container App → Containers → Edit and deploy → environment variables:
     - `OPENAI_API_KEY`, `SEARCHAPI_API_KEY`, `DATABASE_URL`, `SQLALCHEMY_DATABASE_URL` →
       *Reference a secret*
     - `KNOWLEDGE_BASE_WRITES=false`, `MAX_MESSAGES_PER_THREAD=20`,
       `MAX_MESSAGES_PER_DAY=300`
   - **Create** (a new revision starts with the keys)

7. **Open the app**: Container App → Overview → *Application Url* → `/health` shows `ok`.

**Optional: copy existing data** (old threads): on your computer (no portal option: Azure
can't reach a database on your Mac)
- Database → Networking → *Add current client IP address*
- `pg_dump -Fc` from the local database → `pg_restore --no-owner -d amazon_commerce_agent`
  into Azure (with `sslmode=require`)
- remove your IP after. Without this, the app creates empty tables on its first start.

**Connect to the database from your computer**: the same Networking step, then any client
(host, port 5432, the admin user and password, SSL require). Remove your IP after.

---

## Deploying new changes

1. **Push the code**: `git push origin main`.
   Docs-only changes (README, `docs/`) stop here: they don't change the running app.

2. **Build the image** with a **new tag** each time (`v8`, `v9`…), from the committed code
   only, on your computer (no portal option):
   - `git archive --format=tar HEAD | docker build -t ghcr.io/hiba-malhiss/amazon-commerce-agent:v8 -`

3. **Push the image** (on your computer):
   - `docker push ghcr.io/hiba-malhiss/amazon-commerce-agent:v8`

4. **Point the app at the new image** (portal): Container App → Application → Containers →
   **Edit and deploy** → click the container → change the image tag to `v8` → Save →
   **Create**. Azure starts a new **revision** and moves the traffic to it once it's healthy.

5. **Check it**: Application → **Revisions and replicas** → the new revision is *Running* with
   100% traffic; `<Application Url>/health` shows `ok`. If it doesn't start, click the revision
   to see why.

6. **Deactivate the old revision**: Revisions and replicas → the old one → Deactivate (it stops
   using resources).

Good to know:
- **Database changes** (new Alembic migrations) apply themselves when the container starts.
- **Secrets** are not in the image: they stay as they are, and each new revision reads their
  latest version from Key Vault.
- **Rollback**: Revisions and replicas → activate the previous revision and give it 100%
  traffic (or set the image tag back, e.g. `v7`).
- To skip steps 2–6, a GitHub Actions workflow can do them on every push to `main`
  ([deploy-azure.md](deploy-azure.md) → *Connect to GitHub*).
