<!-- TODO: Rajouter l'histoire du .env pour templatiser les déploiements  -->
<!-- TODO: Rajouter Kube dashboard dans le kubernetes -->
# Deployment factory for Fred using Docker Compose

The `deployment-factory` repository provides the Docker Compose based deployment setup for the `fred-agent` projects ecosystem. It serves as a centralized environment to orchestrate and run the common infrastructure services required by the other `fred-agent` projects.

This project helps to deploy the following support services:
- **Keycloak** – for authentication and identity management
- **SeaweedFS** – for S3-compatible object storage
- **OpenSearch** – for search and analytics capabilities (including vector store capabilities)
- **OpenFGA** – for relationship-based and fine-grained authorization
- **k3d** - for setting up a dummy kubernetes cluster (used by Fred project only for development purposes)
- **Kubernetes MCP Server** - so that AI agents can interact with Kubernetes clusters
- **Temporal** - for job orchestration
- **Neo4j** - for graph database capabilities (knowledge graphs, relationship querying)
- **Prometheus** - for metrics collection and scraping
- **Grafana** - for dashboards and metrics visualization

This repository aims to simplify local development and testing by providing a ready-to-use, reproducible environment for all shared dependencies across the `fred-agent` projects.

## Requirements

### Docker Bridge network

All these docker-compose files share the same network called `fred-shared-network`. So first, create the shared network with the following command line.

```
docker network create fred-shared-network --driver bridge
```

### Name resolution (optional)

If the browser used to access Fred's frontend or OpenSearch dashboards (basically all the UIs that may use Keycloak for SSO) is on the same machine as the one where Keycloak is hosted as a container, please add the entry `127.0.0.1 app-keycloak` into your docker host `/etc/hosts` so that your web browser can reach Keycloak instance for authentication:

```sh
grep -q '127.0.0.1.*app-keycloak' /etc/hosts || echo "127.0.0.1 app-keycloak" | sudo tee -a /etc/hosts
```

## Configuration

Please create a ``.env`` file in the ``docker-compose`` to customize your deployment by copying and adapting the ``docker/.env.template`` file:


```bash
cp docker/.env.template docker/.env
```

Here are **examples** of custom deployment params you can modify:
- ``DOCKER_COMPOSE_HOST_FQDN``
- ``POSTGRES_ADMIN_PASSWORD``
- ``POSTGRES_MAX_CONNECTIONS``
- ``KEYCLOAK_AGENTIC_CLIENT_SECRET``
- ``KEYCLOAK_KNOWLEDGE_FLOW_CLIENT_SECRET``
- ``KEYCLOAK_CONTROL_PLANE_CLIENT_SECRET``
- ``KEYCLOAK_FORCE_RELOGIN``
- ``OPENFGA_STORE_NAME``
- ``TEMPORAL_UI_PORT``
- ``SEAWEEDFS_ADMIN_USER``
- ``SEAWEEDFS_ADMIN_PASSWORD``
- ``OPENSEARCH_ADMIN_PASSWORD``
- ``PROMETHEUS_PORT``
- ``PROMETHEUS_RETENTION``
- ``GRAFANA_PORT``
- ``GRAFANA_ADMIN_USER``
- ``GRAFANA_ADMIN_PASSWORD``

## Deployment


All these services can be started separately.

Keycloak is already configured with some clients and roles - no users are pre-provisioned.

OpenSearch is already configured to be connected to Keycloak. This is a graph to show the dependencies between compose files:

```mermaid
graph TB
A(keycloak) --> E(postgres)
C(opensearch) --> A(keycloak)
I(openfga) --> E(postgres)
H(temporal) --> A(keycloak)
H(temporal) --> E(postgres)
F(k8s mcp) --> G(kubernetes)
J(prometheus)
K(grafana) --> J(prometheus)
```

Launch the components according to your needs with these command lines:

- Keycloak
```
docker compose -f docker/docker-compose-keycloak.yml -p keycloak up -d
bash docker/keycloak/keycloak-post-install.sh
```

The Keycloak post-install script is idempotent and enforces:
- clients `app`, `agentic`, `knowledge-flow`, `control-plane`, `fred-evaluation-worker`
- `agentic`, `knowledge-flow`, `control-plane`, and `fred-evaluation-worker` as confidential
  clients with service accounts enabled
- service account roles: `agentic`, `knowledge-flow`, and `control-plane` get `realm-management`
  `query-users`/`view-users` (plus `manage-users` for `control-plane` always, and for
  `knowledge-flow` when `KEYCLOAK_KF_ENABLE_MANAGE_USERS=true`); every one of the four service
  accounts, including `fred-evaluation-worker`, gets `app:service_agent` (the evaluation worker
  gets `service_agent` only, no `realm-management` role - least privilege, RFC EVAL-AUTH). No
  group-scoped role (`query-groups`/`view-groups`) is ever granted - no app calls a Keycloak
  group-admin API (AUTHZ-05/06: OpenFGA is the sole authorization source).
- client roles: only `app:service_agent` exists on the `app` client - the legacy
  `admin`/`editor`/`viewer` roles were removed from the tracked realm import entirely (AUTHZ-07);
  team and platform roles live in OpenFGA, never as Keycloak app roles or groups
- an **empty realm import**: `.users` and `.groups` are both `[]` in the tracked
  `app-realm.json.template`. Keycloak auto-creates each confidential client's
  `service-account-<clientId>` user at import time (`serviceAccountsEnabled=true`), and the
  post-install script grants it the roles above - no user or role assignment is baked into the
  tracked JSON. Self-registration is enabled on the `app` client, so the first human simply
  registers through Keycloak's own registration screen.
- forced user re-login after a Keycloak wipe (`KEYCLOAK_FORCE_RELOGIN=auto` or `true`)

- OpenFGA
```
docker compose -f docker/docker-compose-openfga.yml -p openfga up -d
bash docker/openfga/openfga-post-install.sh
```

The OpenFGA post-install script is idempotent and enforces:
- store `OPENFGA_STORE_NAME` (default: `fred`)
- no authorization model: each Fred service publishes its own model to the store at startup.
- an **empty store**: zero tuples. There is no demo identity config left in this repo to seed
  from - `fred-deployment-factory` is pure infrastructure now. The very first `platform_admin`
  goes through `POST /bootstrap/platform-admin` (AUTHZ-07) - see the root README.

### Platform and demo-data provisioning now lives in `fred`

This repo no longer carries any user, team, or role data - not even for local demos. Identity
and authorization provisioning (both the Keycloak users *and* every team/platform role) is
owned entirely by `fred`/control-plane-backend's declarative platform-import feature
(`POST /import-export/import`, `CAN_MANAGE_PLATFORM`-gated):

- The canonical demo dataset is
  `apps/control-plane-backend/tests/fixtures/import_export/demo_provisioning/` in the `fred`
  monorepo (`manifest.json` + `users.json`) - the single source of truth for every demo
  identity and every team/platform role, replacing this repo's old
  `config/configuration*.yaml` files.
- `cd apps/control-plane-backend && make build-demo-bundle` packages that fixture into
  `target/demo-provisioning-bundle.zip`.
- Upload it from **Admin → Migration** in the Fred UI (or run it against
  `apps/control-plane-backend`'s import CLI/test tooling) - one import call creates any
  missing Keycloak identity and grants every configured team/platform role.

See `docs/swift/rfc/PLATFORM-IMPORT-RFC.md` §10 in the `fred` monorepo for the full contract.

<!-- TODO: Need to check how we can specify hard dependency between Keycloak and depending services (OpenSearch, Temporal, OpenFGA) -->

- SeaweedFS
```
docker compose -f docker/docker-compose-seaweedfs.yml -p seaweedfs up -d
```

The SeaweedFS post-install job pre-creates the bucket `langfuse`.

- OpenSearch
```
docker compose -f docker/docker-compose-opensearch.yml -p opensearch up -d
```


- Lightweight Kubernetes distribution (k3d)
```
docker compose -f docker/docker-compose-kubernetes.yml -p kubernetes up -d
```

- Kubernetes MCP Server
```
docker compose -f docker/docker-compose-k8s-mcp.yml -p k8s-mcp up -d
```

- Temporal
```
docker compose -f docker/docker-compose-temporal.yml -p temporal up -d
```

- Neo4j
```
docker compose -f docker/docker-compose-neo4j.yml -p neo4j up -d
```

- Prometheus
```
docker compose -f docker/docker-compose-prometheus.yml -p prometheus up -d
```

- Grafana
```
docker compose -f docker/docker-compose-grafana.yml -p grafana up -d
```

Prometheus starts with self-scraping enabled and can load additional static targets from `docker/prometheus/targets/*.yml`.
It also scrapes the native metrics endpoints exposed in Docker Compose mode for:
- `Keycloak` on `app-keycloak:9000/metrics`
- `OpenFGA` on `openfga:2112/metrics`
- `ClickHouse` on `app-clickhouse:9363/metrics`
- `Temporal` on `app-temporal:9090/metrics`
- `SeaweedFS` on `app-seaweedfs:9327/metrics`

Grafana is pre-provisioned with a Prometheus datasource pointing to `http://app-prometheus:9090` on the shared Docker network.

### Optional Zabbix 7.0 LTS

Zabbix uses a dedicated `zabbix` database and user in the shared `app-postgres`
instance. It is disabled by default in both the `base` and `extended` stacks.
Its server joins `fred-shared-network` to reach Compose exporters. The web UI
listens on localhost only. Docker Compose, a running Docker daemon, and Fred's
Prometheus template are the prerequisites; Fred's application processes can be
started separately.

From the root of this repository, run:

```bash
make docker-up USE_ZABBIX=true
docker compose -f docker/docker-compose-zabbix.yml -p zabbix ps
```

Use `make docker-start USE_ZABBIX=true` to resume it after `make docker-stop`.
On an existing stack, `make zabbix-up` starts Zabbix directly. The Zabbix
database is created in `app-postgres` only when Zabbix starts. Set
`POSTGRES_ZABBIX_USER`, `POSTGRES_ZABBIX_DB`, `ZABBIX_DB_PASSWORD`,
`ZABBIX_PORT`, or `ZABBIX_TIMEZONE` in `docker/.env` before the first start.
`USE_ZABBIX` is a Make variable, so pass it on the command line or export it
in your shell.

`make zabbix-up` waits for the Zabbix API, imports Fred's template, and
configures the four development exporters. Rerunning it checks the existing
hosts without duplicating them. The template is read from the sibling Fred
checkout at `../fred/deploy/zabbix/fred-prometheus-by-http.yaml`. If that file
is absent, an already imported template is reused. On a fresh Zabbix database,
pass the template's local path until it is available on your Fred branch:

```bash
make zabbix-up ZABBIX_TEMPLATE_FILE=/path/to/fred-prometheus-by-http.yaml
```

Open <http://localhost:8085> and sign in as `Admin` / `zabbix` on a fresh
installation. Change the administrator password before sharing this instance.
The default database password is for local development only.

The stock **Zabbix server** host uses **Linux by Zabbix agent**, but this
minimal project does not run an agent. To avoid an unrelated availability
alarm, set that host to **Disabled** under **Data collection > Hosts**. If the
alarm is already open, close it under **Monitoring > Problems**. Leave the
Prometheus template host enabled.

To import or recheck Fred's configuration without starting Zabbix again, run:

```bash
make zabbix-provision-fred
```

The provisioning command stops if a host with the same name has a different
template or metrics URL.
Set `ZABBIX_API_URL`, `ZABBIX_ADMIN_USER`, or `ZABBIX_ADMIN_PASSWORD` in the
environment if the local Zabbix API or credentials differ from the defaults.

The HTTP scraping targets are defined in `bin/zabbix-provision-fred.py` and
installed as `{$FRED.METRICS.URL}` macros on these hosts:

| Fred process | `{$FRED.METRICS.URL}` |
| --- | --- |
| Agents API | `http://host.docker.internal:9000/metrics` |
| Knowledge Flow API | `http://host.docker.internal:9111/metrics` |
| Knowledge Flow worker | `http://host.docker.internal:9112/metrics` |
| Control Plane API | `http://host.docker.internal:9222/metrics` |

The Zabbix template defines the HTTP agent request, discovery, and numeric
metric items. The provisioning script configures scraping after Compose starts
Zabbix.
For a Compose exporter, use its service name and port on
`fred-shared-network`. Use a separate Zabbix host for each exporter instance.

After two one-minute polls (discovery, then item values), open **Monitoring >
Latest data** and select a Fred host. `fred.prometheus.raw` and
`fred.prometheus.parsed` should be supported, with discovered numeric series
and values. **Data collection > Hosts** shows the template and URL macro for
each host.

The three APIs start with `make run` in the Fred checkout. Start the Knowledge
Flow worker separately with `make -C apps/knowledge-flow-backend run-worker`.
The Control Plane worker can run separately too, but its current
development configuration has no `/metrics` exporter. A host for a stopped
process will show an unsupported HTTP item until that process starts.

The existing OpenFGA exporter can serve as a template smoke test at
`http://openfga:2112/metrics`. It does not validate Fred metrics.

`make zabbix-down` removes the Zabbix containers and keeps their database in
the shared PostgreSQL volume. `make zabbix-up` resumes the saved database.
`make docker-stop` also stops Zabbix; resume it with
`make docker-start USE_ZABBIX=true` or `make zabbix-up`. `make docker-wipe`
deletes the Zabbix database along with the other PostgreSQL databases. Existing
data in the former `zabbix_vol-zabbix-db` volume is not migrated automatically.

## Access the service interfaces

> :key: For development purposes, the password for nominative or service accounts is `Azerty123_`

`make docker-up` alone creates **no** nominative account - the Keycloak realm and the OpenFGA
store are both empty. To get working accounts, either:

- self-register through Keycloak's own registration screen, then complete the AUTHZ-07
  `/bootstrap` flow to become the first `platform_admin`; or
- upload `fred`'s demo-provisioning bundle from **Admin → Migration** (see "Platform and
  demo-data provisioning now lives in `fred`" above), which creates the same example accounts
  this repo used to seed directly - e.g. ``alice`` (OpenFGA ``platform_admin``), ``gabriel``
  (OpenFGA ``platform_observer``), ``bob`` (OpenFGA ``team_editor`` for ``northbridge`` and
  ``fredlab``), ``marc`` (OpenFGA ``team_admin`` for ``fredlab``) - all with the standard
  `Azerty123_` password. Keycloak only ever carries the identity (username/email/password);
  every authorization role lives in OpenFGA, never as a Keycloak app role or group.

Hereunder, these are the information to connect to each service with their _local service accounts_.

### Keycloak

- URL: http://$(DOCKER_COMPOSE_HOST_FQDN):8080
- Service accounts:
  - `admin`
- Realm: `app`

### OpenFGA

- APIs:
  - http://$(DOCKER_COMPOSE_HOST_FQDN):3000/playground (Playground UI)
  - http://$(DOCKER_COMPOSE_HOST_FQDN):9080 (HTTP API)
  - grpc://$(DOCKER_COMPOSE_HOST_FQDN):9081 (gRPC API)

### ClickHouse

- URLs:
  - http://$(DOCKER_COMPOSE_HOST_FQDN):8123 (HTTP API)
  - http://$(DOCKER_COMPOSE_HOST_FQDN):8123/play (built-in SQL UI)
  - tcp://$(DOCKER_COMPOSE_HOST_FQDN):9002 (native protocol)
- Service accounts:
  - `${CLICKHOUSE_USER}` (default from `.env.template`: `fred`)

### Langfuse

- URLs:
  - http://$(DOCKER_COMPOSE_HOST_FQDN):$(LANGFUSE_UI_PORT) (web-ui, default: `3001`)
- S3 bucket (default in `.env.template`):
  - `LANGFUSE_S3_EVENT_UPLOAD_BUCKET=langfuse`
  - `LANGFUSE_S3_MEDIA_UPLOAD_BUCKET=langfuse`
  - `LANGFUSE_S3_BATCH_EXPORT_BUCKET=langfuse`
- First-time setup:
  - Create your user account from the Langfuse UI (`Sign up`).
  - Create an organization.
  - Create a project in that organization.
  - Generate API keys in `Settings` -> `Projects` -> `<Project name>` -> `API Keys`.
  - Use the generated values as `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` in your environment variable file, typically `.env` in Fred.

### Grafana

- URL:
  - http://$(DOCKER_COMPOSE_HOST_FQDN):$(GRAFANA_PORT) (default: `3002`)
- Default admin account:
  - `${GRAFANA_ADMIN_USER}` / `${GRAFANA_ADMIN_PASSWORD}`

### SeaweedFS

- URLs:
  - http://$(DOCKER_COMPOSE_HOST_FQDN):8333 (S3 API)
  - http://$(DOCKER_COMPOSE_HOST_FQDN):8888 (Filer API)
  - http://$(DOCKER_COMPOSE_HOST_FQDN):9333 (Master API)
  - http://$(DOCKER_COMPOSE_HOST_FQDN):8081 (Volume API)
- Note:
  - the SeaweedFS Volume API is intentionally exposed on host port `8081` because host port `8080` is already used by Keycloak
- Service accounts:
  - `admin` (admin)
- Buckets:
   - `langfuse`

### OpenSearch

- URLs:
  - http://$(DOCKER_COMPOSE_HOST_FQDN):5601 (dashboard)
  - https://$(DOCKER_COMPOSE_HOST_FQDN):9200 (service)
- Service accounts:
  - `admin` (admin)
  - `app_ro` (read-only)
  - `app_rw` (read-write)
 - Indexes:
   - `metadata-index`
   - `vector-index`
   - `active-sessions-index`
   - `chat-interactions-index`

### Temporal

- URLs:
  - http://$(DOCKER_COMPOSE_HOST_FQDN):$(TEMPORAL_UI_PORT) (web-ui, default: `8233`)

### Neo4j

- URLs:
  - http://$(DOCKER_COMPOSE_HOST_FQDN):7474 (Browser / HTTP API)
  - bolt://$(DOCKER_COMPOSE_HOST_FQDN):7687 (Bolt protocol)
- Service accounts:
  - `neo4j` (default superuser)

### Prometheus

- URLs:
  - http://$(DOCKER_COMPOSE_HOST_FQDN):$(PROMETHEUS_PORT) (web UI / API, default: `9090`)

## Local structured logs

With the existing Docker foundation running, `make logging-up` starts Loki and Alloy
and the existing Grafana on http://localhost:3002. It preserves `docker/.env`.
Open http://localhost:3002/d/fred-local-logs/fred-logs (also the default home dashboard).
Log lines show the time first, followed by the colored level, service and message.
Service names match the colors of Fred's prod tasks in `.vscode/tasks.json`,
using bright ANSI shades in the log panel.
The time uses the dashboard's time zone and displays hours, minutes, seconds
and milliseconds. Expanded details keep the original timestamp and record.
Use the **Service** and **Severity** dropdowns to select one or more values.
Expand a line for all parsed fields and its original **raw_record**, then use
the include/exclude buttons to add **Field filters**; clear them to reset the view.
The dashboard keeps raw records in Loki unchanged and formats only query results.
Native text lines remain visible when All is selected. The displayed level
uses the collected severity or the level printed in the text, which also appears
in expanded details.
The log panel toolbar is hidden because Grafana 12.4 handles the native
level and its filter together. Use the dashboard's **Severity** dropdown.
Loki stores
`detected_level` as structured metadata (`discover_log_levels` defaults to true);
the query uses it only as a fallback for text logs without an explicit level, then
hides it from the dashboard results. The query suppresses Grafana's native
level badge so the displayed level follows the time. It also hides duplicate
`service_extracted`, `service_role_extracted` and `severity_extracted` fields
created when JSON keys match collected labels.
Original fields remain available in `raw_record`.
Refresh is manual by default so an expanded log stays open; the refresh menu
can enable automatic updates.

Local Docker Grafana is pinned to 12.4.11 for the native log panel and field-filter
controls; `GRAFANA_IMAGE` overrides the image. For free-form queries, open **Explore**,
select the **Fred Logs** datasource and use `{environment="dev"} | json`.

Select `app.log_format: json` in local Fred API/worker configuration, and capture
stdout/stderr to one `*.log` file per process under `/tmp/fred-structured-logs`.
The launcher restricts this directory to its owner (0700) and captured logs to
0600; Alloy reads the mounted directory as container root.
Override that directory with `FRED_LOG_DIR=/absolute/path make logging-up`.
The directory must be readable by the collector. Docker applications opt in with
the container label `fred.logs=true`; unrelated dependency logs are not collected.
The Docker socket grants the collector Docker API access even when mounted read-only.

Loki retains logs for 72 hours in a named volume; Alloy persists reader positions.
The collector recognizes Python seconds/nanoseconds, nginx ISO timestamps and audit
epoch timestamps, preserves original lines and keeps native text diagnostics.
Only environment, source, service, service role, severity and source file/container
are labels; operation and identity references remain queryable JSON fields.

Useful queries:

```logql
{environment="dev", severity=~"ERROR|CRITICAL"} | json
{environment="dev"} | json | correlation_id="YOUR_ID"
{environment="dev", service_role="worker"} | json | document_id="YOUR_ID"
{environment="dev", service="frontend"} | json | http_status >= 400
```

`make logging-down` stops collection without deleting stored logs. The extended
Docker stack includes logging; the ordinary stop/down/wipe commands handle it too.
This validates local output and field queries; GKE timestamp/severity promotion
still requires a canary in Cloud Logging.

### Monitor Fred worktrees

With this logging stack running, use `wtf run --grafana` from a Fred checkout.
Open the printed Grafana link to preselect that checkout and refresh every five
seconds. The **Worktree** selector also lets you switch checkouts within the
same dashboard. **Service** and **Severity** filter the log panel.

The service tiles arrange themselves across the available width and use the same
colors as the service names in the logs. Their status markers use task lifecycle
reports and readiness probes from `wtf`.
A green dot means the service is ready or the worker process is running.
An amber marker indicates startup, a red cross indicates a failure or unhealthy
service, and a gray ring indicates a stopped or offline service. A service is
offline after 30 seconds without status updates and remains visible while the
worktree has been seen within the last hour.

Alloy receives worktree logs on `127.0.0.1:12346` by default and uses the
existing Loki datasource. If you change `FRED_WORKTREE_LOG_PORT` in Docker
Compose, pass the same value to `wtf`. Worktree launches stream from memory
and keep terminal output available. Loki still retains received output for 72
hours by default.

### Switch Fred between terminal and Grafana

From deployment-factory, with Fred dependencies and per-app `.env` files prepared:

```bash
make fred-json FRED_CHECKOUT=../fred-wt-sl-output
# Ctrl+C stops all six Fred processes; collectors stay running.
make fred-text FRED_CHECKOUT=../fred-wt-sl-output
```

From another terminal, `make fred-stop` stops only the recorded launcher session.
The launcher checks for an existing session and refuses to replace it silently.
It uses temporary copies of `configuration_prod.yaml`, selecting only the log mode
and local inter-service URLs for Knowledge Flow and Control Plane. Tracked
configurations and `.env` files are untouched. API reloads watch the source packages.
The launcher uses these ports: Control Plane 9661, Knowledge Flow 9331, Fred Agents 8000 and
frontend 9583; the frontend proxies all three APIs. Workers use existing installed
Python environments directly, avoiding repeated model downloads.
JSON mode writes append-only component log files; text mode prints to the terminal.
The session record is `FRED_LOG_DIR/session.json`. Only one launcher session may use
a log directory. Existing API processes must be stopped before starting this session.
