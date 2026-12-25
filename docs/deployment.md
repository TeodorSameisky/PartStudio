# Running PartStudio on a server

This guide uses Coolify. Three resources: PostgreSQL, RustFS for the files, and PartStudio. Enter
passwords and keys only in Coolify, never in this repository. How the running system works is described
in [operations.md](architecture/operations.md).

You already use the first version of PartStudio? Read
[Moving from the first version](#moving-from-the-first-version) before you deploy anything.

## 1. PostgreSQL

1. Create a PostgreSQL 17 database resource.
2. Note its **internal** address. Do not make it publicly available.

## 2. RustFS

1. Deploy `rustfs/rustfs:1.1.0`. Do not use `latest`.
2. Set `RUSTFS_ACCESS_KEY` and `RUSTFS_SECRET_KEY` to your own values. Never keep the default `rustfsadmin`.
3. Mount a persistent volume at `/data`. A bind-mounted folder must belong to user 10001.
4. Do not give port 9000 a public domain. Expose the console (9001) only while you need it.
5. Create a bucket named `partstudio` and an access key limited to it.

Azure Blob Storage works too: set `STORAGE_BACKEND=azure`, `AZURE_CONNECTION_STRING` and
`AZURE_CONTAINER`.

## 3. Sign-in

**Authentik:**

1. Create an **OAuth2/OpenID** provider: confidential client, with a signing key selected.
2. Set the redirect address, matched strictly:
   `https://YOUR-ADDRESS/accounts/oidc/authentik/login/callback/`
3. Create an application for it and limit it to the people who may use PartStudio.
4. Copy the *OpenID Configuration Issuer*, client ID and client secret.

Authentik normally sends group names in the `profile` scope. PartStudio uses them under
*Administration → Groups*.

**Entra ID:** register a web application with the redirect address
`https://YOUR-ADDRESS/accounts/oidc/entra/login/callback/`, and set `OIDC_PROVIDER_ID=entra` and
`OIDC_PROVIDER_NAME=Entra ID`. The issuer is `https://login.microsoftonline.com/TENANT-ID/v2.0`. Add the
*groups* claim to the ID token. Entra sends the IDs of groups, not their names.

## 4. PartStudio

**Choose an address that can stay for many years.** The links of parts contain it, and they will be
stored in EDA symbols and schematics.

1. Create a resource from this GitHub repository through Coolify's GitHub App, branch `main`.
2. Choose the build pack **Docker Compose** with the file `/compose.yaml`.
3. Give the service `web` your domain with port 8000, for example `https://parts.example.com:8000`. The
   port tells Coolify where to send traffic; visitors do not see it.
4. Turn on **Connect To Predefined Network**, so PartStudio can reach the other two resources.
5. Enter the variables:

| Variable | Value |
|---|---|
| `BASE_URL` | `https://parts.example.com` |
| `SECRET_KEY` | A long random value, at least 32 characters |
| `DATABASE_URL` | The internal PostgreSQL address |
| `S3_ENDPOINT_URL` | `http://RUSTFS-CONTAINER:9000` |
| `S3_BUCKET` | `partstudio` |
| `S3_ACCESS_KEY`, `S3_SECRET_KEY` | The limited RustFS key |
| `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | From the sign-in provider |

6. Deploy. The service `migrate` prepares the database, then `web` and `worker` start. If it fails, they
   do not start, and its log says why.

All other settings are optional and explained in [.env.example](../.env.example). Three that you may want:

- `TIME_ZONE`, for example `Europe/Berlin`. The default is UTC.
- `ALLOW_SELF_APPROVAL=true` if you work alone. Otherwise nobody can approve what they worked on.
- `TRUSTED_PROXY_COUNT=2` if another proxy, such as Cloudflare, stands in front of Coolify.

## 5. First use

Open a terminal in the `web` container:

```sh
python manage.py check_storage
python manage.py createsuperuser
```

The superuser is the emergency administrator, for the day when the sign-in provider does not work. Keep
its password in a password manager. Then:

1. Sign in once with your own account.
2. Sign in as the emergency administrator and give your account the role *Administrator*.
3. If you have a YubiKey or another security key (FIDO2, or the older U2F), protect the emergency
   administrator with it now, as described below.
4. Use your own account from then on. Give roles to the others, one by one or by group.
5. Under *Administration → Organisations*, rename the first organisation and check how it numbers its
   parts. Add more if parts of your company have numbers of their own. While there is only one, nobody
   sees it on the other pages.
6. Under *Administration → Categories*, create your categories and their parameters. Only administrators
   can do this.
7. If existing parts have numbers that look like the ones PartStudio issues, reserve them on the page
   of the organisation **before** anyone creates new parts. New parts skip reserved numbers.

**A security key for the emergency administrator.** This account can do everything, and without a key its
password is all that protects it. While you are signed in with it, open the account at the bottom of the
menu and add the key under *Security keys*. From then on, signing in needs the password and the key. Add a
second key and keep it in a safe place. If all of them are lost, this command removes them, and the
password alone is enough again:

```sh
python manage.py remove_security_keys <username>
```

Keys only work at the host name in `BASE_URL`, so add them when the address is final.

## 6. AI clients

Set `MCP_ENABLED` to `true` to let people connect AI clients through MCP. Everything a client reads is
sent to the company behind it, so agree on that first.

1. Under *Administration → AI clients*, choose what clients may see at most. Prices are off at the start.
2. Each person opens their account, then *AI clients*, and adds the address shown there to their client.

A connection pauses when its person has not signed in to PartStudio for 7 days. PartStudio only learns
at a sign-in that someone was disabled in Authentik or Entra ID, so this is the longest time their AI
client can go on reading. `MCP_SIGN_IN_DAYS` changes the number of days. To stop a client at once,
disable the person in PartStudio or disconnect the client.

A client on somebody's computer, such as Claude Code, must be able to open PartStudio from there.
Clients that run in the cloud, such as connectors on claude.ai, need an address that is reachable from
the internet. PartStudio itself needs outgoing `https` to read the public description of a client.

## 7. Prices and exchange rates

Each distributor needs its own access key. Create it with a company account, set it in Coolify and
restart PartStudio:

| Provider | Create the key at | Variables |
|---|---|---|
| DigiKey | [developer.digikey.com](https://developer.digikey.com/): a production app with *Product Information V4* | `DIGIKEY_CLIENT_ID`, `DIGIKEY_CLIENT_SECRET` |
| Mouser | [mouser.com/api-hub](https://www.mouser.com/api-hub/): *Search API* | `MOUSER_API_KEY` |
| Farnell | [partner.element14.com](https://partner.element14.com/): *Product Search API* | `FARNELL_API_KEY` |
| Octopart | [portal.nexar.com](https://portal.nexar.com/): an app with the *Supply* scope | `NEXAR_CLIENT_ID`, `NEXAR_CLIENT_SECRET` |

Then turn the provider on under *Administration → Price providers* and check its connection there.

`PRICE_COUNTRY` (default `DE`) selects the shop. Mouser ignores it and uses the country of your account.
PartStudio sends only the MPN, the country and the currency. It needs outgoing `https` to
`api.digikey.com`, `api.mouser.com`, `api.element14.com`, `identity.nexar.com` and `api.nexar.com`.

The worker loads exchange rates of the European Central Bank from `api.frankfurter.dev`.
`EXCHANGE_RATES_URL` can name your own copy of that service, or be `off`. It also deletes expired prices.
Nothing has to be scheduled in Coolify.

## 8. Updates

Coolify deploys whenever `main` is pushed. So merge only what passed the tests.

1. Check that the last backup of the database is fresh.
2. Merge. `migrate` changes the database, then the new version starts.
3. Look at *Administration → Jobs*. It says whether the worker runs and how its jobs went.

## 9. Backups

If all services share one server, both backups must leave it.

- **Database:** in the PostgreSQL resource, schedule a daily backup to an external S3 provider.
- **Files:** copy the `partstudio` bucket daily to an external location, for example with `rclone copy`.
  Files are never changed, so a copy that only adds is safe. Do not use a mode that deletes.

Run the file copy **after** the database backup. A newer copy of the files is harmless, an older one can
miss files that the database expects.

### Restore

1. Restore the files into the bucket.
2. Restore the database into an **empty** database:
   `pg_restore --no-owner --exit-on-error -d DATABASE_URL backup.dump`
3. Run `python manage.py migrate`, in case the application is newer than the backup.
4. Run `python manage.py verify_files`. It must report 0 missing and 0 damaged.

Practise this before you enter real data, and again now and then.

## 10. Checks

| Address or command | Meaning |
|---|---|
| `/healthz` | The process answers |
| `/readyz` | The database is reachable and fully migrated |
| `python manage.py check_worker` | The worker runs |
| `python manage.py check_storage` | Files can be written, read and deleted |
| `python manage.py verify_files` | Every recorded file exists and is undamaged. `--fast` only checks that it exists. |

## Moving from the first version

The present version stores its data in other tables, so it needs a **new, empty database**. One command
copies everything from the old one: people and their roles, parts with their numbers, approvals and
history, products, PCBs and prices. The old database is only read. The files stay where they are.

If you deploy the present version on the old database by mistake, `migrate` stops with an explanation and
changes nothing.

1. Deploy the last commit of the first version, `3091d33`, if you have not. The import needs a database
   that is up to date.
2. Back up the old database.
3. Create a second database in the same PostgreSQL resource, in its terminal:
   `createdb -U postgres partstudio`
4. In Coolify, change the end of `DATABASE_URL` to the name of the new database. Leave all other
   variables as they are, above all the ones for the storage and `OIDC_PROVIDER_ID`.
5. Delete the scheduled task `delete_expired_prices`. The worker does this now.
6. Deploy the present version. Do **not** create a superuser and do not sign in yet, because the import
   needs an empty database.
7. In the terminal of the `web` container, start the import. This takes the address and the password from
   `DATABASE_URL`, so only the name of the old database is needed, for example `postgres`:

   ```sh
   python manage.py import_first_version "${DATABASE_URL%/*}/postgres"
   ```

   It lists how much it copied, and checks that all files are in the storage. If anything goes wrong,
   nothing is copied, and you can start it again.
8. Sign in and compare some parts and products with what you know.

What is different afterwards:

- Everybody has to sign in again, with the same account as before. The emergency administrator keeps its
  password.
- AI clients have to be connected again.
- Only administrators manage categories. If other roles had this right, the import names them. You can
  give it back under *Administration → Roles*.
- All parts belong to one organisation, called *Main*. Rename it under *Administration → Organisations*,
  and add the others there.
- Privileges for CAD data, parity and export are gone, because nothing used them yet. They come back with
  the connection of the EDA tools.
- PCB revisions, MPNs and part revisions that were *withdrawn* or *removed* are now called *discarded*.

**Going back:** set `DATABASE_URL` to the old database again and deploy commit `3091d33`. What was entered
in the new version since then is not in the old database.
