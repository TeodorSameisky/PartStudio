# Deploying PartStudio on Coolify

Three Coolify resources: PostgreSQL, RustFS, and PartStudio. Enter passwords and keys only in Coolify.

## 1. PostgreSQL

1. Create a PostgreSQL 17 database resource.
2. Note its **internal** address. Do not make it publicly available.

## 2. RustFS

1. Deploy `rustfs/rustfs:1.1.0`. Do not use `latest`.
2. Set `RUSTFS_ACCESS_KEY` and `RUSTFS_SECRET_KEY` to your own values. Never keep the default `rustfsadmin`.
3. Mount a persistent volume at `/data`. A bind-mounted folder must belong to user 10001.
4. Do not give port 9000 a public domain. Expose the console (9001) only while you need it.
5. Create a bucket named `partstudio` and an access key limited to it.

## 3. Authentik

1. Create an **OAuth2/OpenID** provider: confidential client, with a signing key selected.
2. Set the redirect address, matched strictly:
   `https://YOUR-ADDRESS/accounts/oidc/authentik/login/callback/`
3. Create an application for it and limit it to the people who may use PartStudio.
4. Copy the *OpenID Configuration Issuer*, client ID and client secret.

Authentik normally sends group names in the `profile` scope. PartStudio uses them on its **Groups** page.

**Entra ID instead:** register a web application with the redirect address ending in `/accounts/oidc/entra/login/callback/`, and set `OIDC_PROVIDER_ID=entra`. The issuer is `https://login.microsoftonline.com/TENANT-ID/v2.0`. Add the *groups* claim to the ID token. Entra sends group object IDs, not names.

## 4. PartStudio

1. Create a resource from this GitHub repository through Coolify's GitHub App, branch `main`.
2. Choose the build pack **Docker Compose** with the file `/compose.yaml`.
3. Give the service `web` your domain with port 8000, for example `https://parts.example.com:8000`. The port tells Coolify where to send traffic; visitors do not see it.
4. Turn on **Connect To Predefined Network**, so PartStudio can reach the other two resources.
5. Enter the variables:

| Variable | Value |
|---|---|
| `BASE_URL` | `https://parts.example.com` |
| `SECRET_KEY` | A long random value |
| `DATABASE_URL` | The internal PostgreSQL address |
| `S3_ENDPOINT_URL` | `http://RUSTFS-CONTAINER:9000` |
| `S3_BUCKET` | `partstudio` |
| `S3_ACCESS_KEY`, `S3_SECRET_KEY` | The limited RustFS key |
| `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | From Authentik |

Set `TRUSTED_PROXY_COUNT` only if another proxy, such as Cloudflare, stands in front of Coolify. It is then 2.

Set `TIME_ZONE`, for example to `Europe/Berlin`, to show times in your own time zone. The default is UTC.

Nobody can approve a part revision, MPN or PCB revision they worked on. If you work alone, set `ALLOW_SELF_APPROVAL` to `true`.

6. Deploy. The `migrate` service prepares the database, then `web` starts. If migration fails, `web` does not start.

## 5. First use

Open a terminal in the `web` container:

```sh
python manage.py check_storage
python manage.py createsuperuser
```

The superuser is the emergency administrator. Keep its password in a password manager. Then:

1. Sign in once through Authentik with your own account.
2. Sign in as the emergency administrator and give your account the *Administrator* role.
3. Use your own account from then on.
4. Create your categories. For each one with existing parts, reserve their number range before anyone creates new parts.

### AI clients

Set `MCP_ENABLED` to `true` to let users connect AI clients through MCP. Everything a client reads is sent to the company behind it, so agree on that first.

1. Under *Administration > AI clients*, choose what clients may see at most. Prices are off at the start.
2. Each user opens *Your account > Connect an AI client* and adds the address shown there to their client.

A connection pauses when its user has not signed in to PartStudio for 7 days. PartStudio only learns at a sign-in that someone was disabled in Authentik or Entra ID, so this is the longest time their AI client can go on reading. `MCP_SIGN_IN_DAYS` changes the number of days. To stop a client at once, disable the user in PartStudio or disconnect the client.

A client on the user's computer, such as Claude Code, must be able to open PartStudio from there. Clients that run in the cloud, such as connectors on claude.ai, need an address that is reachable from the internet. PartStudio itself needs outgoing `https` to read the public description of a client. It also needs it for exchange rates from `api.frankfurter.dev`; set `EXCHANGE_RATES_URL` to your own copy of that service, or to `off`.

### Distributor prices

Each provider needs its own access key. Create it with a company account, then set it in Coolify and restart PartStudio:

| Provider | Create the key at | Variables |
|---|---|---|
| DigiKey | [developer.digikey.com](https://developer.digikey.com/): a production app with *Product Information V4* | `DIGIKEY_CLIENT_ID`, `DIGIKEY_CLIENT_SECRET` |
| Mouser | [mouser.com/api-hub](https://www.mouser.com/api-hub/): *Search API* | `MOUSER_API_KEY` |
| Farnell | [partner.element14.com](https://partner.element14.com/): *Product Search API* | `FARNELL_API_KEY` |
| Octopart | [portal.nexar.com](https://portal.nexar.com/): an app with the *Supply* scope | `NEXAR_CLIENT_ID`, `NEXAR_CLIENT_SECRET` |

`PRICE_COUNTRY` (default `DE`) selects the shop. Mouser ignores it and uses the country of your account. Then turn the provider on under *Administration > Prices* and use *Check connection*.

PartStudio sends only the MPN, the country and the currency. It needs outgoing `https` to `api.digikey.com`, `api.mouser.com`, `api.element14.com`, `identity.nexar.com` and `api.nexar.com`.

### Expired prices

Once a distributor is connected, add a scheduled task in Coolify for the `web` container, every hour:

```sh
python manage.py delete_expired_prices
```

Expired prices are never shown, and any visit to an MPN page also deletes them. The task covers quiet times.

## 6. Backups

All services share one server, so both backups must leave it.

- **Database:** in the PostgreSQL resource, schedule a daily backup to an external S3 provider.
- **Files:** copy the `partstudio` bucket daily to an external location, for example with `rclone copy`. Files are never changed, so a copy that only adds is safe. Do not use a mode that deletes.

Run the file copy **after** the database backup. A newer file copy is harmless; an older one can miss files that the database expects.

### Restore

1. Restore the files into the bucket.
2. Restore the database into an **empty** database:
   `pg_restore --no-owner --exit-on-error -d DATABASE_URL backup.dump`
3. Run `python manage.py migrate`, in case the application is newer than the backup.
4. Run `python manage.py verify_files`. It must report 0 missing and 0 damaged.

Practise this before entering real data, and again now and then.

## 7. Checks

| Address or command | Meaning |
|---|---|
| `/healthz` | The process answers |
| `/readyz` | The database is reachable and fully migrated |
| `python manage.py check_storage` | Files can be written, read and deleted |
| `python manage.py verify_files` | Every recorded file exists and is undamaged |
