# Local development stack

Two local forms of Fred, both documented in the [README](../README.md):
**k3d**, which deploys as production does, and **Docker Compose**, the fast loop to
debug an application on the host. This file is the technical reference for
infrastructure, applications and diagnostics.

For **Swift and Weaver side by side on k3d**, see [their boundaries](SWIFT-WEAVER.md),
which also covers the reset procedure. Docker Compose alternates between their isolated data stacks.

For raw Compose internals (network, `.env`, per-service files), see
[`../docker/README.md`](../docker/README.md).

**Prerequisites (Compose):** Docker, Docker Compose (`docker compose`), `bash`, `jq`,
`curl`, plus the build tools of a Fred Weaver checkout (Rust, uv, Node).

## Docker Compose quickstart

For development with Fred processes on the host. Install Docker Compose and the
checkout's build tools (Rust, uv, Node). Add `127.0.0.1 keycloak app-keycloak` to
`/etc/hosts`. Export `MISTRAL_API_KEY` for the default demo model policy;
`OPENAI_API_KEY` is optional and must contain a real OpenAI key on Weaver.
Stop k3d with `make k3d-stop` before starting Compose: they use the same ports.

Weaver:

```bash
make docker-up                          # the backing services: PostgreSQL, Keycloak, OpenSearch, Temporal...
make docker-prepare DIR=/path/to/fred   # prepares your checkout, starts nothing, prints the bootstrap token
make -C /path/to/fred run               # every Fred process in this terminal
```

Instead of `make run`, start each component in its own terminal
(`make -C /path/to/fred/apps/<component> run`), or ask your coding assistant to start Fred.
`docker-prepare` lists both. Then open <http://localhost:5173>.

To explore the logs in Grafana instead: `make fred-json FRED_CHECKOUT=/path/to/fred`, then open
<http://localhost:3002/d/fred-local-logs/fred-logs> ([details](../docker/README.md#local-structured-logs)).

Swift, in support: `make docker-swift-up`, then `make run` in the Swift checkout.

| I want to | Run |
| --- | --- |
| Restart Fred | `make -C /path/to/fred run` again |
| Change or add a model key | Export it, then `make docker-prepare` again |
| Switch between Weaver and Swift | Stop Fred, then `make docker-up` or `make docker-swift-up` |
| Stop everything, delete nothing | `make docker-stop` |
| Resume | `make docker-start` (Swift: `make docker-swift-start`) |
| **Delete Weaver data**, keep accounts | **`make docker-wipe`**, then `make docker-up` |
| **Delete Swift data**, keep accounts | **`make docker-swift-wipe`**, then `make docker-swift-up` |
| **Delete all accounts** (both) | **`make docker-wipe-auth`**, then `make docker-up` |

Optional Zabbix 7.0 LTS monitoring: `make docker-up USE_ZABBIX=true` (and
`make docker-start USE_ZABBIX=true` after stopping), or `make zabbix-up` on an existing
stack. Follow the [Zabbix Compose procedure](../docker/README.md#optional-zabbix-70-lts).

First login: register, paste the bootstrap token printed by `docker-prepare`,
then accept the terms. Continue with Fred's
[first start](https://github.com/ThalesGroup/fred/blob/weaver/deploy/k3d/README.md#first-start).

### Mock MCP OAuth

Start the mock from the deployment factory.

```bash
make mock-mcp-oauth-up
```

The Swift checkout enables **OAuth Ping** in
`apps/fred-agents/config/mcp_catalog_external.yaml`. Its Streamable HTTP entry
uses `auth_mode: oauth` and `url: http://localhost:8445/mcp` without any
`settings.oauth`. Fred discovers the issuer and scopes and registers a public
client at the advertised endpoint.

From the Swift checkout, with `apps/fred-agents/config/.env` already present,
run `make setup-mcp-oauth-key` to set the encryption key, then `make run`.
If the backends are already running, restart Fred Agents with `make run` in
`apps/fred-agents` to reload the catalog and start the frontend with `make run`
in `apps/frontend`.

As a platform administrator, enable **OAuth Ping** for the test team in
Technical console > Features. Select it for a test agent, open
[the local chat](http://localhost:5173) and connect from the puzzle menu.
Enter the demo credentials shown on the
ping-pong sign-in page and submit the form to authorize Fred. The mock listens at
`http://localhost:8445/mcp` and sends the browser back to
`http://localhost:5173/fred/agents/v2/agents/mcp-oauth/callback`. To use another
local frontend origin, set `MOCK_MCP_OAUTH_CALLBACK_URL` when starting the mock
and match `mcp_oauth.public_runtime_url` in Fred Agents.

Call `oauth_ping` and expect `mcp-oauth-pong`. Call it again after 60 seconds
to exercise refresh. The mock accepts public registrations only for the configured
callback. Compose retains the last 128 dynamic public clients in
`mock-oauth-clients` across restarts. User grants expire on restart, so
reconnect from the chat.
Stop the mock with
`make mock-mcp-oauth-down`.

### OAuth Ping with Keycloak

With the Compose Keycloak running, run `make mock-mcp-oauth-keycloak-up`.
This provisions the `mcp-dev` realm and starts the resource server on
`http://localhost:8446/mcp`. In the Swift checkout, run
`make setup-mcp-oauth-key` before starting Fred Agents and use the local
`oauth-ping-keycloak` entry in `apps/fred-agents/config/mcp_catalog_external.yaml`.
The callback uses the usual `http://localhost:5173` frontend.

Enable **OAuth Ping (Keycloak)** for the test team in Technical console > Features.
Attach it to a test agent, then connect it from the external tool connections
menu in the chat.
On Keycloak, sign in as `admin` with demo password `Azerty123_`, then grant
access. The realm issues access tokens for the MCP resource with a 60-second
lifetime. `make mock-mcp-oauth-keycloak-down` stops the resource server and
keeps the realm.

To test SSO reuse, first sign in to the [mcp-dev account console](http://localhost:8080/realms/mcp-dev/account/). The first request for `offline_access` only creates an offline session when there is no existing browser session. [Keycloak upgrade guide](https://www.keycloak.org/docs/latest/upgrading/index.html).

### OAuth Ping on k3d

After `make k3d-up`, use a Swift checkout with MCP OAuth discovery support.
The OAuth setup uses `jq` and your host CA bundle. If the bundle lives outside the default
system paths, pass `K3D_CA_BUNDLE=/path/to/ca-bundle.crt` to the setup command.

```bash
make k3d-mock-mcp-oauth-up
make k3d-app FRED=swift APP=fred DIR=../fred VALUES=k3d-apps/fred/mcp-oauth-swift.yaml
make k3d-mock-mcp-oauth-forward
```

The optional release starts both servers behind one HTTPS ingress.

| Swift catalog entry | MCP URL | Sign-in |
| --- | --- | --- |
| OAuth Ping | `https://app-keycloak:8447/discovery/mcp` | Fred discovers the issuer and registers a public client from the MCP URL. Use the credentials on the ping-pong page. |
| OAuth Ping (Keycloak) | `https://app-keycloak:8447/mcp` | Keycloak uses the `fred-mcp-dev` client in the `mcp-dev` realm. Sign in with the same demo account. |

Use the standard `/etc/hosts` entry for `app-keycloak` and keep the port forward
running. The release mounts its CA alongside the system trust bundle in Fred
Agents. Export the CA for the test browser.

```bash
mkdir -p .cache/k3d-apps/mcp-oauth
kubectl --context k3d-fred -n fred-infra get secret mcp-oauth-dev-tls \
  -o jsonpath='{.data.ca\.crt}' | base64 -d > .cache/k3d-apps/mcp-oauth/ca.crt
```

Import the CA into your test browser's trust store, then open
<http://localhost:8088>. In Technical console > Features, enable the servers for
the test team. Both entries use `team_scope: admin_gated`. Test one at a time
since both expose `oauth_ping`. Attach the selected server to a test agent,
connect from the chat and check that `oauth_ping` returns `mcp-oauth-pong`.

Redeploy Swift with its regular values before running
`make k3d-mock-mcp-oauth-down`. This keeps the realm, TLS credentials, encryption
key and Discovery client registry. Reconnect after restarting Discovery because
user grants live in memory.

## Docker Compose: Weaver (default) or Swift on the host

The Compose services and k3d publish the same host ports: stop one before starting the
other (`make k3d-stop`, `make docker-stop`).

```bash
make docker-up                  # Weaver infrastructure
make docker-swift-up            # Swift infrastructure (support), including OpenFGA; same ports, separate data
make docker-stop                # stop Swift, Weaver and Keycloak; keep everything
# Add STACK=extended for Prometheus, Grafana, ClickHouse and Langfuse
```

`make docker-up` prepares what Weaver relies on, as `make k3d-up` does for the line
`weaver`, on `localhost` ports; the token issuer is `http://keycloak:8080/realms/app`, as
on k3d:

| Service | What Weaver gets |
| --- | --- |
| PostgreSQL `:5432` | The empty database `fred_weaver`. Its roles and schemas are Fred's `deploy/postgres/bootstrap.sql`. Also `evaluation` for fred-agent-evaluator |
| Keycloak `:8080` | Realm `app`, the clients `app`, `agentic`, `knowledge-flow`, `control-plane`, `knowledge-flow-worker` and the delegation client `fred-delegation` |
| SeaweedFS `:8333` | The documents bucket `app-content-documents` |
| OpenSearch `:9200` | Security initialized; Fred creates its indexes and search pipeline |
| Temporal `:7233` | The namespace `fred-weaver` |

Every application connects with the administrator of each service (OpenSearch, S3)
and the local default secrets (`Azerty123_`). The least-privilege identities of k3d
are not provisioned on Docker.

`make docker-prepare DIR=<checkout>` then prepares that checkout to run on the host, as
`make k3d-app` deploys it, and starts nothing. `bin/docker-prepare` types, in the checkout:

| Step | What it does | On k3d |
| --- | --- | --- |
| `make setup-env` | `config/.env` of each application: local secrets, bootstrap token, the exported `MISTRAL_API_KEY`/`OPENAI_API_KEY` | `fred-secrets`, `fred-model-credentials` |
| `make docker-prepare` | Database roles and schemas, Control Plane schema, worker contract (replayable) | The chart's `postgresBootstrap` hook and migration Jobs |
| `make run`, typed by you or your coding assistant | The six processes, each with its `configuration_prod.yaml` (`configuration_worker.yaml` for the worker) | The six deployments, with `values-weaver.yaml` |

The configurations carry k3d's values with `localhost` addresses; only the log format
differs (text, not JSON). The monitor needs Kubernetes and does not run on Docker.
The first login is Fred's [first start](https://github.com/ThalesGroup/fred/blob/weaver/deploy/k3d/README.md#first-start),
the same as on k3d.

To repair an existing realm after updating this checkout, run
`KEYCLOAK_FORCE_RELOGIN=false bash docker/keycloak/keycloak-post-install.sh`, then sign
out and sign in again. The script is idempotent.

Pausing and resuming (a reboot, or closing the laptop for the day):

```bash
make docker-stop     # stop Swift, Weaver and Keycloak; keep their containers
make docker-start    # resume Weaver and Keycloak, in dependency order
```

`docker-start` resumes the existing data containers without rerunning their
post-install jobs. A switch between Swift and Weaver keeps Keycloak running;
`docker-stop` and `docker-wipe` stop it. Use `docker-up`
only to build the stack from nothing. Services carry `restart: unless-stopped`,
so after a host reboot they come back on their own — unless you stopped them
with `docker-stop`, which is remembered.

Cleanup:

```bash
make docker-wipe       # docker-stop, then delete Weaver's data; Keycloak accounts kept
make docker-wipe-auth  # delete Keycloak and every account, for Swift and Weaver
```

Weaver is installed from scratch only: after a Fred schema change, `make docker-wipe`,
then `make docker-up` and `make docker-prepare` again. Ordinary switches require no wipe.
Switch to Swift with `make docker-swift-up`; back to Weaver with `make docker-up`.
See [Docker data boundaries](../docker/README.md#switch-between-swift-and-weaver).

Extended-profile endpoints: Prometheus `:9090`, Grafana `:3002`, ClickHouse `:8123/play`,
Langfuse `:3001`. Per-service targets also exist (`make keycloak-up`, `make opensearch-up`,
`make temporal-up`, …).

Zabbix 7.0 LTS is an opt-in Compose project outside both `STACK` profiles. Run
`make zabbix-up` and use the [Zabbix procedure](../docker/README.md#optional-zabbix-70-lts)
to import Fred's Prometheus template and check collected values.

## Identity provider portability

These Swift profiles start from `make docker-swift-up`, the Keycloak baseline. These opt-in
local profiles accompany [Fred issue #2862](https://github.com/ThalesGroup/fred/issues/2862)
and [draft PR #2863](https://github.com/ThalesGroup/fred/pull/2863). Follow the
Docker Compose path above for each profile; run `make validation-report`
from the sibling `fred` checkout after starting its applications. The UI
self-test still needs a browser. Use a fresh test deployment when comparing
provider identities, personal spaces or administrator bootstrap state.

1. **Keycloak baseline:** run the Docker Compose path above without an OIDC overlay.
   Application checkpoints exclude shared Keycloak; use the explicit revert command
   below to undo the generic OIDC profile.
2. **Keycloak with generic OIDC claims:** run `make keycloak-generic-oidc STRICT=1`,
   generate the three Fred backend configs with
   `scripts/prepare_identity_provider_configs.py --profile generic_oidc`, and restart
   the Fred applications. Run `local-testing/demo/seed-keycloak-users.sh`, then
   `local-testing/scripts/warm-local-directory.sh` before importing the demo
   bundle. The strict profile removes legacy role claims and Keycloak Admin API
   rights from the service accounts. Use `make keycloak-generic-oidc-revert` to
   restore the baseline realm settings.
3. **Mock OIDC, without Keycloak:** run `make mock-oidc-up`, generate the
   Fred configs with `scripts/prepare_identity_provider_configs.py --profile mock_oidc`,
   restart Fred, and stop
   Keycloak with `docker stop app-keycloak`. The mock issuer is
   `http://localhost:8090/fred`. After testing, run `make mock-oidc-down` and
   restore the Keycloak checkpoint.
4. **Microsoft Entra ID:** follow the app registrations and generator command in
   `fred/docs/swift/platform/IDENTITY-PROVIDERS.md`. Supply six public UUIDs,
   workload secrets through the environment and the configured token lifetime;
   then run the Fred validation report and UI self-test against that tenant.
5. **ZITADEL:** run `make zitadel-configure SWIFT_SRC=../fred` or the matching
   Fred VS Code launch task. The factory provisions clients and generates
   configs and a private credentials file under `/tmp/fred-idp-tests/zitadel/`.
   Follow the ZITADEL procedure below for identity and delegation checks.

Use `make checkpoint-restore NAME=kc-baseline` followed by `make docker-swift-up` to
return to the saved baseline without reprovisioning from scratch. Keep each
profile's complete configuration in a separate temporary `CONFIG_FILE`.
Use the Fred generator or the ZITADEL provisioner: the tracked example overlays
are references, not launchable `CONFIG_FILE` values. These commands prepare
host-run Fred applications; Kubernetes provider rollout uses Fred's chart and
migration guide and still needs a fresh deployment and administrator self-test.

## Stack profiles: `base` vs `extended`

`STACK` selects Docker Compose services only. The k3d commands use a fixed base infrastructure:

| `STACK` | Services |
|---------|----------|
| `base` (default) | Minimal stack — Docker drops ClickHouse, Langfuse, Redis, Prometheus, Grafana |
| `extended` | Full stack, including ClickHouse, Langfuse (+ Redis, Docker only), Prometheus, Grafana |

The local k3d commands always use the base infrastructure with Prometheus,
Grafana and Fluent Bit. There is no stack/profile override on those commands.

## k3d: one local installation

Use the [README](../README.md) for the public commands. They are thin wrappers:

| File | Owns |
| --- | --- |
| `k3d/cluster.yaml` | The cluster, for `k3d cluster create --config` |
| `helmfile.yaml` | The infrastructure release, `fred-stack` in `fred-infra` |
| `k3d/` (chart), `k3d/values.yaml` | COTS and, under `lines`, what each Fred release line gets |
| `k3d-apps/<APP>/helmfile.yaml.gotmpl` | An application, with one Helmfile environment per line it runs on |
| `k3d-apps/fred/values-<line>.yaml` | Fred's plain values on that line |
| `bin/k3d-app` | The order an operator follows: render, build and import a checkout's images, sync |

The infrastructure chart renders, for each entry of `lines`, the namespace `fred-<line>`, its
`fred-secrets`, its other Secrets and its `ExternalName` aliases, and its post-install Jobs
create the line's database and Temporal namespace. S3 identities and policies
(`s3`, `files/seaweedfs/policies.yaml`), OpenSearch accounts and the search pipeline
(`opensearch`) and Keycloak service clients (`keycloak.serviceClients`) are values too.
To add a line, add it under `lines` and give an application an environment and a values file.

A helmfile declares only the environments it supports, so Helmfile itself refuses another
line. `k3d-apps/fred` checks `DIR` against the line's `checkoutMarker`, and refuses a line
without a published release when there is no `DIR`.

Weaver uses database `fred_weaver`, whose SQL owners come from its chart's
`postgresBootstrap` hook. The infrastructure's `fred_swift` database retains Swift's
owner and extension initialization.

`make k3d-validate` renders infrastructure only. `make k3d-app-validate` renders
the selected application, using the last build's image references when available. Neither
proves that builds or user journeys work. `make k3d-app` builds the selected checkout.
`make k3d-wipe` removes the cluster and this checkout's generated application cache.

Swift's published Fred release uses the PyMuPDF Knowledge Flow image and processors by
default. Set `K3D_PYMUPDF=false` for the standard published image. A Swift checkout
uses its own built Knowledge Flow image; its preparation worker is configured separately.
Weaver keeps its own Knowledge Flow configuration.

### Prepare k3d for Fred integration tests

Run the harness from the **Fred checkout**, after deploying the applications and
importing the demo bundle through **Admin > Migration**. The factory provisions
infrastructure; it does not prepare all the authorizations required by these tests.
The detailed, authoritative procedure lives in
[Fred's validation README](https://github.com/ThalesGroup/fred/blob/swift/validation/README.md#run-against-the-existing-k3d-deployment).

Before the first run:

- **Use the trusted realm address.** The workstation's `keycloak` alias must resolve
  to `127.0.0.1`. Fred's pods trust `http://keycloak:8080/realms/app`; requesting a
  token through `localhost` can produce an issuer they reject. Fred's public APIs
  use the ingress on `http://<line>.localhost:8088`.
- **Allow the harness to log in as the demo users.** In the Keycloak admin console
  at `http://keycloak:8080`, select realm **app**, then
  `Clients > app > Settings > Capability config`. Switch **Direct access grants**
  **On** and **Save**.
  Record the original value. The factory defaults it to **Off**: browser sign-in
  uses the authorization-code flow, whereas the harness needs the password grant
  to exercise each demo identity without a browser. This enables authentication;
  it does not give those users additional Fred roles. No restart is needed.
- **Allow the test agent, document capability and model for the test team.** In
  Fred's **Admin > Features**, enable **Test Assistant (no LLM)**,
  **document_access** and the configured default chat model for `fredlab` (or your
  `FRED_TEST_TEAM`), via a platform default or explicit team grant. Record changes.
  A running runtime pod does not imply team access. Graph-agent activation checks
  model authorization even when the diagnostic agent makes no chat LLM call.
  Document tests also require the Knowledge Flow worker and working embeddings.

Then, from your Fred checkout:

```bash
make integration-test-k3d
```

This selects the endpoint URLs and writes `validation/report.md` and
`validation/report.xml`. It does not deploy services, import demos, or change
Keycloak/Fred permissions. `make validation-report` remains the configurable
entry point; its default direct application ports do not target k3d.

**Keep the prerequisites enabled for the whole manual testing session**, including
reruns. Restore the recorded settings when that session ends. If they are restored
between runs, the next Make invocation fails again. Recheck after a fresh cluster
or infrastructure reprovisioning; do not change the shared realm templates or
production settings to accommodate local tests.

Repeated setup errors mentioning `Keycloak login/refresh failed for 'alice'` and
`Keycloak rejected the password grant` mean the common setup could not authenticate
its demo administrator. They do not represent hundreds of independent isolation
failures. `ModelNotUsableError` means the test team's configured model is unavailable.
The **Admin > Self-test** UI uses the already signed-in browser token, so its success
does not verify the harness's password-grant prerequisite.

### The k3d application contract

Fred and its open-source applications are defined here, in `k3d-apps/<APP>/`: the
instance's values, deployed from the published chart and images (`APP=<app>`,
`RELEASE=<version>` or the [Helmfile default](HOW-IT-WORKS.md): latest numbered v5
development chart, or Swift's Renovate-managed pin, validated by `.github/workflows/validate.yml`).
Their repositories keep only
`deploy/k3d/build`: with `DIR=<checkout>`, `bin/k3d-app` runs it and the helmfile takes the
chart from `DIR`. `RELEASE` and `DIR` exclude each other.

Any other application is defined in its own repository: `DIR` is a checkout whose
`deploy/k3d/` holds the files below, or that directory itself. Nothing about it lives here.

A standalone application can declare `bench` as its Helmfile environment and create
`fred-bench` with Helm's `createNamespace`. This is an application namespace shared
by the benchmark clients, not an additional Fred release line: do not add it to the
infrastructure's `lines`, provision databases, or create Fred bootstrap credentials.
The mock OpenAI checkout uses this contract; see the [k3d recipes](../README.md#k3d).
Its service is `http://mock-openai-server.fred-bench.svc.cluster.local:8383/v1`.
Deploying it does not change Swift or Weaver's model configuration.

| File | Required | What |
| --- | --- | --- |
| `helmfile.yaml.gotmpl` | yes | Ordinary Helmfile: `environments` naming the lines it runs on, its releases in `namespace: fred-{{ .Environment.Name }}`, its k3d values, then `K3D_IMAGE_VALUES` when set. Use Helmfile hooks for read-only checks |
| `build` | no | Builds its images; writes `$K3D_APP_OUT/images.txt` (one reference per line, tagged by content) and `$K3D_APP_OUT/images.yaml` (the Helm values selecting them). Receives an `IMAGE_TAG` specific to that checkout, `FRED`, `FRED_LIBS` and `FRED_REPO`. Runs when `DIR` is given |

Label each block of its values `address`, `secret`, `posture`, `choice`, `models` or
`sizing`. Helm's values schema is enforced at render time. Build logs and image values stay
in this repository's ignored `.cache/k3d-apps/<line>/<application>-<checkout-hash>/`.

What an application can rely on, the **platform contract**: the namespace of its Fred release line
(`fred-swift`, `fred-weaver`, with the infrastructure in `fred-infra`); the
infrastructure services by name (`postgres:5432`,
`opensearch:9200`, `temporal:7233`, `seaweedfs:8333`); the OIDC issuer
`http://keycloak:8080/realms/app`; and the credentials of its `fred-secrets`
(`k3d/templates/lines.yaml`), plus the operator's own Secrets
(`fred-model-credentials`), read by `secretKeyRef`, never copied into a values file.

**Identities.** A service client an application needs is declared in `k3d/values.yaml`, or a
`make k3d-up VALUES=...` overlay:

```yaml
keycloak:
  serviceClients:
    fred-evaluation-worker:                        # a confidential client with a service account
      secretKey: KEYCLOAK_EVAL_WORKER_CLIENT_SECRET # its key in fred-secrets, on every line
      secret: Azerty123_                           # a local default, as in `auth`
      grants: [app/service_agent]                  # <client>/<role> for its service account
```

The Keycloak post-install Job creates or fixes each client and adds each grant, with optional
`representation` and `protocolMappers`, and never deletes. The application's values read the
secret by `secretKeyRef`; nothing in the application holds Keycloak's admin. The platform's own
identities (the realm, the `app` client and its roles, Fred's backend clients) are in
`k3d/files/scripts/keycloak-post-install-k8s.sh`.

Docker Compose does not read these files: it is the fast loop to debug an app, and
`docker/keycloak/keycloak-post-install.sh` gives the apps fixed identities with local
default secrets.

**Registering with Weaver.** The step-by-step procedure is [Weaver applications](APPLICATIONS.md).
Deploy the evaluator with
`make k3d-app FRED=weaver APP=fred-evaluator DIR=/path/to/fred-agent-evaluator FRED_LIBS=local FRED_REPO=/path/to/fred`
when using unreleased Fred libraries. Its line values select `fred-weaver` in Temporal
and the `MISTRAL_API_KEY` key of `fred-model-credentials`. Infrastructure supplies the
evaluation database credentials and the worker's existing trusted-delegation role
and `client_id` claim. Apply changed infrastructure with `make k3d-up` before installing.
These local defaults supply one evaluation database and worker identity, for one
owning organization; do not run Swift and Weaver evaluator releases against them
simultaneously. The evaluator chart's notes give the exact UI/API upstreams. The
organization Owner registers and authorizes them in **Administration > Features >
Apps**, with no platform activation. No Fred Helm registration or restart is needed.
The [application recipe](APPLICATIONS.md) explains the dedicated resources required
before deploying another instance for another organization.

**Registering with Swift.** What Fred serves is its chart's `registrations`, keyed by `app_id`
or `client_id` (a chart from 3.9.0 on), in Fred's values:
[values-swift.yaml](../k3d-apps/fred/values-swift.yaml) for this repository's applications, or a
`VALUES` file on `make k3d-app FRED=<line> APP=fred` for yours:

```yaml
registrations:
  applications:
    acme-forecast:                 # the app_id
      ui_prefix: /apps/acme-forecast
      version: 1.0.0
      icon: insights
      display_name: { en: "Forecast", fr: "Prévisions" }
      description: { en: "...", fr: "..." }
      enabled: true
      gateway:                     # what the frontend gateway proxies to
        ui_upstream: http://acme-forecast-ui.fred-swift.svc.cluster.local:8080
        service_upstream: http://acme-forecast-api.fred-swift.svc.cluster.local:8000
        service_required: true
  knowledgeBasePublishers:         # a Knowledge Base's client and the prefix it owns
    kb-fred.opentext:
      prefix: fred.opentext
```

Registration alone grants nothing: a platform admin enables an application or a Knowledge
Base per team (**Admin > Features**).

## Application library development

Select application source with `DIR` on `make k3d-app`. The product build hook
owns its library build. `FRED_LIBS=local FRED_REPO=/path/to/fred` reaches a satellite's
build, for local Fred libraries; it does not select a namespace.

## Infrastructure and initial data

Docker Compose commands start backing services. `make k3d-up` starts
the COTS and prepares each line's boundaries. Fred
applications require a separate `make k3d-app` command. A fresh installation begins
with an empty Keycloak realm (self-registration enabled), PostgreSQL and Temporal.
Docker preserves shared authentication across data-stack switches; each data stack
has its own PostgreSQL container and persistent volumes. Swift keeps its existing
databases and OpenFGA; Weaver gets the empty `fred_weaver` database. Both get the
`evaluation` database of fred-agent-evaluator.
Neither creates business data. There are no demo users, no Keycloak groups and no app roles baked in by either
backend. The imported Keycloak realm template never carries team groups, and no
script in this repo ever creates a Keycloak group.

The k3d foundation creates `fred_swift` (Swift), `keycloak`, `data` (tabular/vector),
`openfga` (reserved for adding Swift), `evaluation`, `temporal` and
`temporal_visibility`; a post-install Job creates each line's database, here `fred_weaver`.

Keycloak also gets the `fred-delegation` client with its `delegation_caller` role, granted
to the `agentic`, `knowledge-flow` and `control-plane` service accounts, on Docker as on
k3d: holding it is what lets a workload speak for a person. Weaver's configurations
(k3d values, and the `configuration_prod.yaml` files run on the host) turn delegation on.

Every identity and role - platform (`platform_admin`/`platform_observer`) and team
(`team_admin`/`team_editor`/`team_analyst`/`team_member`) - is provisioned afterwards by
`fred`/control-plane-backend's declarative platform-import feature
(the **Provisioning** import), not by this repo. See the Docker Compose path above for
the first login.

## Configuration

`make docker-up` creates `docker/.env.weaver` (`docker/.env` for Swift and shared Keycloak)
from `docker/.env.template` when missing — edit the template for custom values. Keycloak backend client secrets:

- **Compose:** `KEYCLOAK_AGENTIC_CLIENT_SECRET`, `KEYCLOAK_KNOWLEDGE_FLOW_CLIENT_SECRET`,
  `KEYCLOAK_CONTROL_PLANE_CLIENT_SECRET` in `docker/.env.template`.
- **k3d:** `auth.keycloak*ClientSecret` in `k3d/values.yaml`. They land in the `fred-secrets`
  Secret, which the Fred apps read by reference (`k3d-apps/fred/values.yaml`): one place to
  change them.

## Real non-Keycloak provider: ZITADEL

This opt-in profile runs ZITADEL v4.19.2, its Login UI, a private PostgreSQL and
an HTTP/2 proxy on **http://localhost:8091**. It has its own Compose project and
volumes; it neither resets Fred nor changes Keycloak. Compose configuration
follows [ZITADEL's local deployment](https://zitadel.com/docs/self-hosting/deploy/compose).

From deployment-factory:

```bash
make zitadel-configure SWIFT_SRC=../fred
make zitadel-status
```

The first start downloads images. Local credentials are generated once in
`docker/zitadel/.env` (ignored, owner-only). The bootstrap operator PAT and
resumable provisioning state are also ignored under `docker/zitadel/state/`.
Do not publish these files. The provider is bound to loopback and is a local
HTTP development deployment, not a production configuration.

Provisioning creates the Fred project, a public SPA using code + PKCE and JWT
access tokens, and three machine users with client secrets. Only `agentic`
holds `delegation_caller`; all three workloads hold `service_agent`. A
[complement-token action](https://zitadel.com/docs/apis/actions/complement-token)
projects roles from this specific project into Fred's flat `roles` claim.
The project ID is the API audience requested through ZITADEL's project scope.
M2M requests also explicitly request the assigned role scopes; requesting only
the audience does not include the workload roles.
People keep their provider-issued non-UUID IDs; Fred normalizes them.

Complete schema-validated configs, the conversation policy catalog and a private
`service-credentials.env` are generated under `/tmp/fred-idp-tests/zitadel/`.
For manual launches, source the credentials in each backend terminal, select
that directory's CONFIG_FILE, set FRED_LOCAL_DELEGATION_FILE empty and
FRED_JWT_MAX_LIFETIME_SECONDS=5400; use the Fred identity-provider launch guide.
Existing backend `.env` files still supply database, storage and model settings.
The new secrets use ZITADEL-specific environment names and do not replace the
Keycloak secrets.

With the matching Fred checkout, VS Code task **IDP zitadel — launch all** handles
preparation and all six applications. Run **Fred — kill all** before switching.
Visit http://localhost:8091/ui/console and log in as
`fred-admin@zitadel.localhost` (the generated file records the exact login).
The provisioner creates this console administrator separately because initial
machine bootstrapping does not create a human administrator. Display its initial
login details locally; the first login may require a password change:

```bash
cat docker/zitadel/state/admin-login.json
```

Create test users in the console, then sign in to Fred in a private window.
If Fred was already bootstrapped with another provider, its root admin marker
is retained: a new ZITADEL identity cannot reuse bootstrap. For a fresh admin
walkthrough, use an explicitly reset/checkpointed test platform or have an
existing Fred admin assign the role after the new person has authenticated.
ZITADEL administrator status does not grant Fred platform administrator status.

The generated ZITADEL configs enable CGU version `v1` in all three backends.
Restart Fred after regeneration; a new user must accept before entering the app.
Previously accepted `v1` is retained. Root bootstrap is deployment-wide and is
not reopened when changing providers.

Check CGU acceptance for a new user, personal-space identity,
local user lookup, the JWT self-test, document/agent delegation, and isolation
between two users. The live checks are independent from Keycloak. Keep optional
samples/evaluator runtimes in mind when selecting an agent.

```bash
make zitadel-down  # preserves users and volumes; does not stop Fred
```

`docker-wipe` targets the usual Foundation stack, not the opt-in ZITADEL project.
If deliberately wiping ZITADEL, also remove its ignored provisioning state before
running configure again; retained IDs otherwise refer to deleted resources.

Verification (2026-09-28): all four ZITADEL containers reached readiness;
discovery and the console responded; the SPA authorization request with PKCE
reached the real login page; all three workload JWT signatures, issuer,
audience, expiration and assigned roles were verified using Fred's installed JWT
library. All three generated configs passed their JSON schemas and Fred provider
validation. Offline tests cover required claims and exclusive delegation roles.
The Fred PR #2863 local ZITADEL walkthrough was declared successful by the developer on 2026-10-01; no exported administrator self-test report is attached. Fresh Kubernetes acceptance remains separate.

## Weaver analytics history over HTTPS (k3d)

> **Obsolete reader.** Since Fred #3959 Control Plane computes analytics from its own
> PostgreSQL data and no longer reads OpenSearch: `storage.history`, the
> `fred-analytics-reader` identity and Secret, and Control Plane's OpenSearch CA mount
> were removed. Below, only the OpenSearch server HTTPS procedure still applies; it
> awaits revision. An existing cluster keeps the former reader Secret and OpenSearch
> user (`helm.sh/resource-policy: keep`); delete them manually if wanted.

Configuration and migration procedure; authenticated UI acceptance is still required. The existing
`POST /control-plane/v1/analytics/query` reader uses `storage.history`, the
`fred-analytics-reader` Secret and `https://opensearch:9200/weaver-kpi`. Its OpenSearch
role allows only search (including shard phases) and mapping reads on that concrete
index. No cluster privileges, writes or producer credential enter Control Plane.
The reader is provisioned only with the HTTPS override enabled; the unchanged
legacy installation does not provision its credential through unverified TLS.
User/organization authorization remains in Control Plane; no analytics API changes.

### HTTP boundary and trust

Only `plugins.security.ssl.http.pemcert_filepath` and `pemkey_filepath` are overridden
with `-E` arguments. Transport certificates/settings, `admin_dn`, HTTP client-certificate
CA trust (`root-ca.pem`), client authentication and the security index are preserved.
In particular, the new HTTP server CA does not replace the CA that authenticates
existing admin clients. An admin client must trust the new server CA when it connects
to HTTPS, while continuing to present its existing certificate/key.

The existing `create_self_certs.sh` is not used: it generates transport/admin material,
lacks SANs and is not connected to this deployment. No `securityadmin.sh`, security
index reset, volume recreation or general demo-security replacement is needed.
The supported separation follows [OpenSearch 2.19 TLS configuration](https://docs.opensearch.org/2.19/security/configuration/tls/).

The operator owns a persistent, versioned Secret in `fred-infra` with **only**
`tls.crt` (server chain), `tls.key` (PKCS#8) and `ca.crt` (public server CA). Helm
references its name; Helm never generates or rotates certificates. Public CA data
alone goes into `opensearch-http-ca` ConfigMaps in `fred-infra` and `fred-weaver`.
OpenSearch probes and the existing HTTP provisioning Jobs use this CA in TLS mode.
Dashboards, Fluent Bit and existing Python transport policies are outside this lot.

Weaver mounts the public workstation CA bundle from the infrastructure-owned
`node-ca` ConfigMap, as a directory without `subPath`. `make k3d-up` refreshes this
snapshot from the system bundle. Replacing the host file (for example during an
OS certificate update) cannot break new pod mounts. Restart clients after an
intentional trust change if they cache their TLS roots. The node's own registry
trust remains separate; no certificate verification is disabled.

Control Plane retains `SSL_CERT_FILE=/etc/fred/node-ca/ca-certificates.crt` and adds
`SSL_CERT_DIR=/etc/fred/opensearch-ca`. In the pinned Linux dependency chain
(reqwest 0.13.5 `rustls` -> rustls-platform-verifier 0.7.1 -> rustls-native-certs 0.8.4),
the loader reads **both** the file and the directory. Thus corporate/public trust
stays present, and hostname/chain checks stay enabled. No Rust CA option is added.
Recheck this property when upgrading those dependencies; a successful curl alone
is not evidence that the Control Plane client accepts the certificate.

### Prepare certificates locally (no cluster changes)

For a fresh installation, `make k3d-up` creates this material automatically.
The manual procedure below is for explicit issuance or renewal.

Use a persistent operator directory outside Git, permissions 0700, with an offline
backup of the CA key. Never put `ca.key` in a Secret, application mount or Helm values.
The following is a one-time CA creation; it refuses to overwrite existing material:

```bash
umask 077
certdir="$HOME/.local/share/fred/k3d/opensearch-http"
mkdir -p "$certdir"
test ! -e "$certdir/ca.key" && test ! -e "$certdir/ca.crt" || exit 1
openssl req -x509 -newkey rsa:3072 -nodes -sha256 -days 3650 \
  -keyout "$certdir/ca.key" -out "$certdir/ca.crt" \
  -subj '/CN=Fred k3d OpenSearch HTTP CA' \
  -addext 'basicConstraints=critical,CA:TRUE,pathlen:0' \
  -addext 'keyUsage=critical,keyCertSign,cRLSign'
```

For initial issuance or explicit renewal, reuse that CA and choose a **new** directory
and Secret name (for example `2026-11-13` / `opensearch-http-20261113`). Keep the previous
version for rollback. CA expiry must extend beyond the leaf expiry:

```bash
umask 077
certdir="$HOME/.local/share/fred/k3d/opensearch-http"
leafdir="$certdir/2026-11-13"          # change for each issuance
openssl x509 -in "$certdir/ca.crt" -noout -checkend 31536000
mkdir "$leafdir"                     # deliberately fails if it exists
cat > "$leafdir/extensions.cnf" <<'EXT'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:opensearch,DNS:opensearch.fred-infra,DNS:opensearch.fred-infra.svc,DNS:opensearch.fred-infra.svc.cluster.local,DNS:opensearch.fred-weaver,DNS:opensearch.fred-weaver.svc,DNS:opensearch.fred-weaver.svc.cluster.local,DNS:opensearch.fred-swift,DNS:opensearch.fred-swift.svc,DNS:opensearch.fred-swift.svc.cluster.local,DNS:localhost,IP:127.0.0.1,IP:::1
EXT
openssl req -new -newkey rsa:3072 -nodes -sha256 \
  -keyout "$leafdir/tls.key" -out "$leafdir/server.csr" -subj '/CN=opensearch'
openssl x509 -req -in "$leafdir/server.csr" -CA "$certdir/ca.crt" \
  -CAkey "$certdir/ca.key" -set_serial "0x$(openssl rand -hex 16)" \
  -out "$leafdir/server.crt" -days 365 -sha256 -extfile "$leafdir/extensions.cnf"
cat "$leafdir/server.crt" "$certdir/ca.crt" > "$leafdir/tls.crt"
cp "$certdir/ca.crt" "$leafdir/ca.crt"
openssl verify -CAfile "$certdir/ca.crt" -purpose sslserver \
  -verify_hostname opensearch "$leafdir/server.crt"
openssl pkey -in "$leafdir/tls.key" -pubout | openssl sha256
openssl x509 -in "$leafdir/server.crt" -pubkey -noout | openssl sha256
```

The two public-key hashes must match. SANs cover the short URL hostname, all three
namespace service names and localhost for probes/port forwarding. ExternalName DNS
resolution does not replace the original URL hostname during TLS verification.
Add any genuinely used external DNS name before signing; do not disable name checks.

Create a private operator values file (no private key, only public trust):

```bash
{
  printf 'opensearch:\n  httpTls:\n    existingSecret: opensearch-http-20261113\n    caBundle: |\n'
  sed 's/^/      /' "$certdir/ca.crt"
} > "$certdir/http-tls.values.yaml"
helm template fred-stack k3d -n fred-infra -f "$certdir/http-tls.values.yaml" >/dev/null
helm template fred-app /path/to/fred/deploy/charts/fred -n fred-weaver \
  -f k3d-apps/fred/values-weaver.yaml >/dev/null
```

Keep this values file at `~/.local/share/fred/k3d/opensearch-http/http-tls.values.yaml`.
`make k3d-up` and `make k3d-validate` load it automatically when present, before
any explicit `VALUES` overrides. Direct Helm/Helmfile commands still need the file
passed explicitly. `make k3d-start` only resumes the existing cluster.
Do not remove the retained file while the installation uses this TLS identity.
Render stdout may contain generated passwords: discard it or protect it; never paste
it in logs. Offline `helm template` cannot exercise `lookup` and produces temporary
passwords, not a manifest to apply. Use Helm upgrade/Helmfile sync for deployment.

### Existing shared cluster: Dimi's deployment order

1. Schedule a maintenance window for **both Swift and Weaver**. OpenSearch has one
   replica and one PVC. `Recreate` stops the old pod before opening that data directory
   in the replacement: HTTPS searches, ingestion, analytics and log/KPI delivery are
   unavailable until recovery. Allow several minutes; actual duration is unmeasured.
   Pause demo traffic and ingestion, let active turns finish. In-memory KPI queues may
   lose events during the outage; do not promise replay. PostgreSQL, Keycloak and S3
   need no restart. The later Control Plane deployment has its own restart window.
2. Record Helm release revisions (`helm history fred-stack -n fred-infra`, `helm history
   fred-app -n fred-weaver`, both with `--kube-context k3d-fred`), current values in a
   protected file, pod image, existing config, and certificate fingerprints. Record
   index UUIDs/document counts and current identity/role mappings using an authorized
   administrator. Ensure the existing data/security-index backup is recoverable;
   never replace those indexes to install a certificate. Check existing admin client
   certificates and add the new public server CA to their client-side trust.
3. Create the versioned server Secret; this alone does not restart anything:

   ```bash
   kubectl --context k3d-fred -n fred-infra create secret generic opensearch-http-20261113 \
     --from-file=tls.crt="$leafdir/tls.crt" --from-file=tls.key="$leafdir/tls.key" \
     --from-file=ca.crt="$leafdir/ca.crt"
   ```

4. During the window, run `make k3d-up` (include the installation's other existing
   override files via `VALUES` if needed; the retained TLS file loads automatically). This standard command
   reconciles the infrastructure and reruns its existing provisioning hooks, including
   Keycloak and S3; review the rendered diff beforehand. It installs public trust,
   restarts OpenSearch with the same PVC, then provisions the reader via the existing
   `opensearch-identities` REST Job. No application is built or deployed by this step.
   Observe rollout and Job completion. Do not continue on failure.
   The current Makefile guard rejects `VALUES` containing multiple paths. Merge
   additional installation overrides into one protected values file before this
   command; retain it for subsequent upgrades. The automatic TLS file is separate.
5. Verify TLS, existing certificate-based administration, index UUIDs/counts and
   identities. Verify the reader's mapping/search requests and forbidden writes as
   below. Verify Swift search, dashboards and log/KPI collection before resuming traffic.
6. Deploy Weaver only: `make k3d-app FRED=weaver APP=fred DIR=/path/to/weaver/fred`.
   Use the regenerated application chart schema from this lot. No Swift redeployment
   is required. Authenticate to analytics, then receive the UI as below.

### New installation, renewal and rollback

On a new machine, run **`make k3d-up`** once. It generates a local CA and a
one-year server certificate under `~/.local/share/fred/k3d/opensearch-http/`,
saves `http-tls.values.yaml`, restores the Kubernetes Secret and installs the
infrastructure with HTTPS trust. No separate OpenSearch setup is needed.
The CA private key stays local. Back up this directory to preserve the identity.

After a wipe, with the local certificates and `http-tls.values.yaml` retained,
run **`make k3d-up`**. It recreates the cluster, restores the missing OpenSearch
HTTP certificate Secret and then installs the infrastructure. No manual namespace
or Secret creation is needed for this path.

Restoration uses the effective chart values (including explicit `VALUES`
overrides). An existing Secret is never changed. For a missing Secret, the
factory looks for `tls.crt` and `tls.key` in
`~/.local/share/fred/k3d/opensearch-http/` and its immediate subdirectories. It
checks the configured CA, certificate validity, the `opensearch` hostname and the
matching private key. Only the server key is uploaded; the CA private key stays
local. Missing or ambiguous material stops the command before Helm installation.
Restore missing local files from your backup; if several certificates match,
select the intended directory with `K3D_TLS_CERT_DIR=/path/to/certificate make k3d-up`.
Automatic issuance only applies when local material is absent and OpenSearch is
not already installed. Partial local material is not overwritten. Existing
installations without saved TLS values must follow the maintenance procedure
above, not reinstall or wipe. Existing certificates are never renewed automatically.

Renew the leaf before expiry (check with `openssl x509 -checkend 2592000`), using the
same CA, new files and new Secret name. Update `existingSecret` in the retained values
file and perform the same maintenance procedure. Name changes trigger a pod rollout;
unchanged values do not rotate certificates. Never edit mounted leaf files in place
and assume automatic reload. Keep the previous Secret until acceptance.

For a CA replacement, distribute an overlap bundle (old + new public CA) in `caBundle`,
redeploy Control Plane to load it, then switch the server Secret during maintenance.
Retain both roots through acceptance and rollback; remove the old root only after all
clients have moved and restarted. CA replacement is explicit, not part of each upgrade.

Reader credentials are generated once, stored in the kept `fred-analytics-reader`
Secret in `fred-weaver`, and reused by Helm `lookup`. Back up that Secret: deleting
it causes a new credential at the next upgrade. Rotation is explicit: change that
Secret, run infrastructure provisioning, then restart Control Plane to load the new
environment variable. This creates a brief reader outage; other identities are unchanged.

If the HTTP switch fails, leave Weaver on its previous application revision. Restore
the previous `existingSecret` and public CA bundle (or the pre-migration TLS-disabled
values for the first switch), and upgrade infrastructure with the same preserved PVC.
This is **another shared OpenSearch interruption**. Do not reset the security index.
If Weaver was already deployed, roll back its Helm release first with `helm rollback
fred-app <recorded-revision> -n fred-weaver --kube-context k3d-fred --wait`, then restore
infrastructure. A pre-migration reader cannot verify the demo server: historical
analytics must return to being unconfigured/unavailable, never to insecure TLS.
Prefer this targeted values rollback over rolling all of `fred-stack` back (which
could also undo unrelated shared services). Keep the additive reader identity/Secret
until a separate cleanup decision. Verify Swift and collection again before reopening.

### Regressions and reception (prepared; execute with Dimi)

- Offline: `python3 -m unittest discover -s tests -p test_opensearch_history.py` covers
  HTTP-only manifests, trust distribution, credential wiring, stable certificate
  references and local certificate verification (correct CA, wrong CA, wrong name).
- Rust: the existing configuration-schema regression now checks history's actual
  fields, preventing its generic `Config` name from resolving to capability workers.
  Dimi runs the scoped OpenAPI test and the usual tests/quality checks; generation
  and Helm rendering are not substitutes for those checks.
- Deployed TLS: from `fred-weaver`, use the reader and public CA for
  `GET /weaver-kpi/_mapping` and `POST /weaver-kpi/_search` (`size: 0`), both 200.
  Send the actual composite/`top_hits` aggregation from the Rust reader too: role
  sufficiency is not established by a plain search. A wrong CA and a URL hostname
  outside the SANs must fail TLS, not produce an HTTP response. Use private curl
  config files for credentials; no passwords in terminal output or shell history.
- Privileges: on a disposable acceptance cluster with the same role, assert 403 for
  indexing a disposable document into `weaver-kpi`, mapping PUT and access to another
  index (including `k3d-logs-*`). If an unexpected write succeeds, stop acceptance
  and remove only the fixture using an administrator. Never test writes against
  shared business records. Also assert the reader has no security administration.
- Idempotence: on the acceptance cluster, retain private hashes of the server Secret,
  reader Secret and index UUIDs; run the **same** Helm upgrade twice with the retained
  TLS values. Confirm hashes/UUIDs unchanged, no certificate-related pod rollout,
  reader still works, writers still work, and transport/admin fingerprints unchanged.
  An offline rendering cannot prove live `lookup` behavior.
- Call the authenticated Control Plane analytics endpoint with a real organization,
  then receive Acme's counters/rankings in the UI. Compare current SQL sessions and
  `agent.turn_completed` events in the same `[since, until)` window; the earlier
  2-conversation/4-event/2-agent observation is not a fixed expected value. Exercise
  Globex isolation, revoked access, error/HITL turns, consumption/impact and legacy
  dashboards. Confirm new events continue to arrive after the rollout. The real
  Control Plane request validates the pinned reqwest trust path; also check existing
  external HTTPS model connections still work with the original CA bundle.

Local preparation on 2026-11-13: certificate chain, service names and public-key match
verified; infrastructure (legacy/HTTPS) and Weaver Helm manifests rendered without
printing Secrets, and configuration schema regenerated. No regression suite,
code-quality, deployment, restart or shared data change was executed. Certificate
material is under `~/.local/share/fred/k3d/opensearch-http/2026-11-13`; the retained
operator values file is `~/.local/share/fred/k3d/opensearch-http/http-tls.values.yaml`.
The certificate expires on 2027-11-13; renew ahead of that date.

Migration executed with Dimi's authorization on 2026-11-13: `fred-stack` revision 2
and rebuilt Weaver `fred-app` revision 8 are deployed; Swift stays at revision 3.
OpenSearch stop to authenticated recovery observation took 108 seconds. A cold
volume archive (readability and checksum checked, restore not exercised), release
configuration and verification results are retained privately under
`~/.local/share/fred/k3d/opensearch-http/migration-20261113T071818Z`.
All 24 pre-existing index UUIDs, transport/admin certificates and existing roles
were preserved. Strict TLS, certificate-based administration, reader mapping and
composite searches succeeded; wrong CA/hostname failed, other-index/security reads
returned 403. Both new KPI quantity fields are now mapped as `long`; no historical
backfill was performed. Weaver/Swift HTTP health checks passed. Authenticated Rust
analytics/UI reception, fresh installation, regression suites and code-quality
remain unverified by this migration.

Files in this increment (existing analytics changes are not part of it):

| Repository | Changed files |
| --- | --- |
| Factory: deployment | `k3d/values.yaml`, `k3d/templates/opensearch.yaml`, `k3d/templates/opensearch-http-ca.yaml`, `k3d/templates/jobs.yaml`, `k3d/templates/_helpers.tpl`, `k3d-apps/fred/values-weaver.yaml` |
| Factory: regression/documentation | `tests/test_opensearch_history.py`, `README.md`, `docs/LOCAL-DEVELOPMENT.md` |
| Fred: schema source/regression | `apps/control-plane/src/config.rs` (+2 lines, schema metadata only), `apps/control-plane/tests/openapi.rs` (+5 lines) |
| Fred: generated artifacts | `apps/control-plane/config/schema/configuration.schema.json`, `deploy/charts/fred/values.schema.json` |

No new application service, API, adapter or runtime TLS code; deployment configuration
adds 146 lines and removes 8, with 135 lines of prepared factory regressions.
