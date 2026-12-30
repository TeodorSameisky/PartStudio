# Running PartStudio on a server

This guide uses [Coolify](https://coolify.io) 4. In one project you make three resources: PostgreSQL, the
storage for the files, and PartStudio. Enter passwords and keys only in Coolify, never in this repository. How
the running system works is described in [operations.md](architecture/operations.md).

The names of pages and buttons are those of Coolify 4.7 and Authentik 2025.10. Coolify keeps what you
entered only after you pressed *Save changes*.

You already use the first version of PartStudio? Read
[Moving from the first version](#moving-from-the-first-version) before you deploy anything.

You need:

- **An address that can stay for many years**, such as `parts.example.com`, with a DNS entry that leads to your
  server. The links of parts contain it, and KiCad stores them in schematics. It has to be `https`. Coolify gets
  the certificate by itself if the server can be reached from the internet.
- **A sign-in provider**, Authentik or Entra ID. You can add it later. Until then only the emergency
  administrator can sign in.
- **A place for backups** that is not on this server.
- **2 GB of free memory**: one for PartStudio, its database and the storage, and one more for the minutes in which
  Coolify builds a new version.

**First give Coolify itself an `https` address**, because its pages show passwords that you have to copy.
Enter it under *Settings → General → URL*. A name that your hoster gave the server is enough. Then close the
ports 8000, 6001 and 6002 to the internet. Coolify needs them only as long as it has no address.

## 1. PostgreSQL

1. Create the resource **PostgreSQL** and choose version 17, which PartStudio is tested with. Coolify
   suggests a newer one.
2. Start it and copy the *Postgres URL (internal)*. Leave the access *Private*.

## 2. The storage for the files

[compose.storage.yaml](../compose.storage.yaml) runs RustFS. It makes the bucket `partstudio`, and a key that can
use nothing but this bucket. Nobody can reach it from outside.

1. Create the resource **Docker Compose**, paste the content of this file and press *Create Service*.
2. In the section *Network*, set *Predefined network* to *Connect to the predefined Coolify network*. Without it,
   PartStudio cannot reach the storage.
3. Deploy. In the end the log of `setup`, under *Runtime Logs*, says *Made the bucket and the key.*
4. Coolify made up all passwords. Under *Environment Variables* you find the two that PartStudio needs:
   `SERVICE_USER_PARTSTUDIO` and `SERVICE_PASSWORD_PARTSTUDIO`. Do not take the two with `RUSTFS`. They
   can do everything in the storage.
5. Note the name of the container `files`. Coolify adds the ID of the resource to it, such as
   `files-vk8s4o0…`. The ID is also in the address of the page, after `service/`.

**Whoever deletes this resource deletes all files**, because Coolify offers to delete its volume as well.

Azure Blob Storage works too: set `STORAGE_BACKEND=azure`, `AZURE_CONNECTION_STRING` and `AZURE_CONTAINER`, and
leave out the variables that begin with `S3_`.

## 3. Sign-in

**Authentik:**

1. Under *Applications → Applications*, press *Create with Provider*. In newer versions it is
   *New Application → with New Provider*. The address of the issuer contains the slug of the application, so
   do not change the slug later.
2. Choose *OAuth2/OpenID Provider*, the authorization flow with *implicit consent*, and the client type
   *Confidential*. A signing key is not needed.
3. Set the redirect address, matched strictly:
   `https://YOUR-ADDRESS/accounts/oidc/authentik/login/callback/`
4. Copy the client ID and the client secret. The *OpenID Configuration Issuer* is on the page of the
   finished provider.
5. Limit the application to the people who may use PartStudio.

Authentik normally sends group names in the `profile` scope. PartStudio uses them under
*Administration → Groups*.

**Entra ID:** register a web application with the redirect address
`https://YOUR-ADDRESS/accounts/oidc/entra/login/callback/`, and set `OIDC_PROVIDER_ID=entra` and
`OIDC_PROVIDER_NAME=Entra ID`. The issuer is `https://login.microsoftonline.com/TENANT-ID/v2.0`. Add the
*groups* claim to the ID token. Entra sends the IDs of groups, not their names.

## 4. PartStudio

1. Create the resource **Public Git Repository** with the address of this repository on GitHub, and press
   *Check Repository*. The branch is `main`.
2. If Coolify offers to import `.env.example`, **do not do it**. Its values are for work on your own computer.
3. Choose the build pack **Docker Compose** with the file `/compose.yaml`, and press *Continue*.
4. Under *Domains → Add Domain*, choose the service **`web`**. Coolify suggests `migrate`, which is wrong.
   Enter your address, for example `https://parts.example.com`, and the port 8000. The port tells Coolify
   where to send traffic; visitors do not see it. If Coolify adds the same address with `www.`, delete that
   one.
5. Under *Advanced → Docker compose*, set *Predefined network* to *Connect to the predefined Coolify network*,
   so PartStudio can reach the other two resources.
6. Under *Environment Variables*, open *Developer View*, replace everything there with these lines, and fill
   them in. Coolify adds the optional variables again by itself.

   ```sh
   BASE_URL=https://parts.example.com
   TIME_ZONE=Europe/Berlin
   # coolify: literal buildtime=false
   SECRET_KEY=
   # coolify: literal buildtime=false
   DATABASE_URL=
   S3_ENDPOINT_URL=http://files-RESOURCE-ID:9000
   S3_BUCKET=partstudio
   # coolify: literal buildtime=false
   S3_ACCESS_KEY=
   # coolify: literal buildtime=false
   S3_SECRET_KEY=
   OIDC_ISSUER_URL=
   OIDC_CLIENT_ID=
   # coolify: literal buildtime=false
   OIDC_CLIENT_SECRET=
   ```

   | Variable | Value |
   |---|---|
   | `BASE_URL` | The address people open, without the port |
   | `SECRET_KEY` | A long random value, at least 32 characters, such as the output of `openssl rand -hex 32` |
   | `DATABASE_URL` | The *Postgres URL (internal)* from step 1 |
   | `S3_ENDPOINT_URL` | The name of the container `files` from step 2, with port 9000 |
   | `S3_ACCESS_KEY`, `S3_SECRET_KEY` | `SERVICE_USER_PARTSTUDIO` and `SERVICE_PASSWORD_PARTSTUDIO` of the storage |
   | `OIDC_…` | From the sign-in provider. Leave them empty if you have none yet. |

7. Deploy. The service `migrate` prepares the database, then `web` and `worker` start. If it fails, they
   do not start, and its log says why.

If the newest lines are missing under *Runtime Logs*, set *Lines* to 30. Coolify cuts off the end of a long
log.

All other settings are optional and explained in [.env.example](../.env.example). Two that you may want:

- `ALLOW_SELF_APPROVAL=true` if you work alone. Otherwise nobody can approve what they worked on.
- `TRUSTED_PROXY_COUNT=2` if another proxy, such as Cloudflare, stands in front of Coolify.

Only `SOURCE_COMMIT` must not be there, not even empty. Coolify gives PartStudio the commit that runs by itself,
but only if no variable has this name. *Report an issue* sends it along as the version.

**If large uploads break off after a minute:** the proxy of Coolify gives every request 60 seconds. A file of
200 MB, the largest that PartStudio takes, needs a connection with 30 Mbit/s for that. To give more time, add
`--entrypoints.https.transport.respondingTimeouts.readTimeout=5m` to the commands of the proxy in the settings
of the server.

## 5. First use

Under *Terminal*, choose the container `web-…`:

```sh
python manage.py check_storage
python manage.py check_worker
python manage.py createsuperuser --username emergency --email ""
```

The last command makes the emergency administrator, for the day when the sign-in provider does not work.
It asks for a password of at least 14 characters, and shows nothing while you type or paste it. Keep the
password in a password manager. If the terminal does not react any more, load the page again. Then:

1. Sign in once with your own account. Authentik takes the account that is already signed in there, often
   its built-in administrator. The name of the account appears in approvals and in the audit log, so it
   should be your own. Change it in Authentik, or press
   *Use another account* on the sign-in page.
2. Sign in as the emergency administrator and give your account the role *Administrator* under
   *Administration → People*. People appear there after their first sign-in.
3. If you have a YubiKey or another security key (FIDO2, or the older U2F), protect the emergency
   administrator with it now, as described below.
4. Use your own account from then on. Give roles to the others, one by one or by group. *Administrator* is
   only for managing: who prepares parts also needs *Engineer* or *Librarian*, and who approves them
   *Approver*.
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

## 6. KiCad

It has to be KiCad 11 or newer. Nothing has to be switched on in PartStudio:

1. Give everyone who uses KiCad a role with the privilege *Use the library in an EDA tool*. Engineers,
   librarians and approvers have it from the start.
2. Each of them opens their account, then *KiCad*, and follows the steps there: once for every computer, and
   once for the panel beside the schematic. [kicad-setup.md](kicad-setup.md) shows every step with a picture.
3. Look at *Administration → KiCad*. It shows whether the package was built, and who uses it.

Every computer must be able to open PartStudio, and for the panel KiCad insists on `https`. The addresses
for the package manager contain a key that belongs to one computer, and **the log of your proxy contains
these addresses too**. Keep that log short, or leave the path `/kicad/` out of it. What such a key can do is
described in [security.md](architecture/security.md#kicad).

Three settings that you may want:

- `KICAD_SIGN_IN_DAYS`: KiCad gets no more data if its user has not signed in to PartStudio for 30 days. The
  reason is the same as for the AI clients below.
- `KLC_EXCEPT`: rules of the KiCad Library Convention that nobody has to follow in your company, such as
  `S3.3 F5.4`.
- `KICAD_VERSION`: the oldest version that somebody still uses, 11 at the start. Files of a newer KiCad are
  refused until you raise it, because the others could not open them.

### A copy in a Git repository

KiCad does not need it. It gives you a readable history and a second copy of the approved symbols and
footprints. On GitHub:

1. Create a private repository only for this. Nobody else should write there: PartStudio puts its files back
   with its next copy.
2. Create a [fine-grained
   token](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)
   for *Only select repositories* with this one repository, and the permission *Contents: Read and write*.
   It needs no other. If the repository belongs to an organisation, one of its owners may have to approve
   the token.
3. Set `KICAD_GIT_URL` to the address of the repository, such as `https://github.com/company/library.git`, and
   `KICAD_GIT_TOKEN` to the token. The branch is `main`, unless you set `KICAD_GIT_BRANCH`.
4. Restart PartStudio and run the job *Copy the library to the Git repository* under *Administration → KiCad*.

**The token can expire.** GitHub limits it to 366 days for organisations, unless they decide otherwise. Then
the job fails and says so, and everything else goes on. The next copy after you replaced the token brings
all that was missed.

If a rule protects the branch, the owner of the token must be allowed to push to it without a pull request.

## 7. AI clients

Set `MCP_ENABLED` to `true` to let people connect AI clients through MCP. Everything a client reads is
sent to the company behind it, so agree on that first.

1. Under *Administration → AI clients*, choose what clients may do at most. At the start they can only read
   parts and products. Costs, and everything under *Prepare*, are off.
2. Each person opens their account, then *AI clients*, and adds the address shown there to their client.
   PartStudio then asks them what this client may do.

With *Prepare*, a client can make drafts of parts, MPNs, CAD data and PCB revisions. Its person checks them and
sends them for approval. A client can never approve or release anything. The audit log shows what clients did:
choose *Anybody via an AI client* there.

After an update, clients may still know the old tools. Connect again in the client if a new one is missing. To
give a client more than before, use *Account → AI clients*.

A connection pauses when its person has not signed in to PartStudio for 7 days. PartStudio only learns
at a sign-in that someone was disabled in Authentik or Entra ID, so this is the longest time their AI
client can go on reading. `MCP_SIGN_IN_DAYS` changes the number of days. To stop a client at once,
disable the person in PartStudio or disconnect the client.

A client on somebody's computer, such as Claude Code, must be able to open PartStudio from there. The Claude
app opens the page for the sign-in only over `https`, so it refuses a PartStudio without it, for example one
that runs on your own computer to develop it.
Clients that run in the cloud, such as connectors on claude.ai, need an address that is reachable from
the internet. PartStudio itself needs outgoing `https` to read the public description of a client.

## 8. Prices and exchange rates

Each distributor needs its own access key. Create it with a company account, set it in Coolify and
restart PartStudio:

| Provider | Create the key at | Variables |
|---|---|---|
| DigiKey | [developer.digikey.com](https://developer.digikey.com/): a production app with *Product Information V4* | `DIGIKEY_CLIENT_ID`, `DIGIKEY_CLIENT_SECRET` |
| Mouser | [mouser.com/api-hub](https://www.mouser.com/api-hub/): *Search API* | `MOUSER_API_KEY` |
| Farnell | [partner.element14.com](https://partner.element14.com/): *Product Search API* | `FARNELL_API_KEY` |
| Octopart | [portal.nexar.com](https://portal.nexar.com/): an app with the *Supply* scope | `NEXAR_CLIENT_ID`, `NEXAR_CLIENT_SECRET` |

Then turn the provider on under *Administration → Price providers* and check its connection there.
Set its quota there too: the requests per day that your account has, or for Octopart the parts per month.
It starts with 1,000 for DigiKey, Mouser and Farnell, and with none for Octopart. PartStudio stops asking
when the quota is used up, and the same page shows how much was used.

`PRICE_COUNTRY` (default `DE`) selects the shop. Mouser ignores it and uses the country of your account.
PartStudio sends only the MPN, the country and the currency. It needs outgoing `https` to
`api.digikey.com`, `api.mouser.com`, `api.element14.com`, `identity.nexar.com` and `api.nexar.com`.

All costs are shown in euros until you choose another default currency under *Administration → Currency*.
The worker loads exchange rates of the European Central Bank from `api.frankfurter.dev`.
`EXCHANGE_RATES_URL` can name your own copy of that service, or be `off`. It also deletes expired prices.
Nothing has to be scheduled in Coolify.

## 9. Updates

GitHub tests every push to `main`. If everything passed, it can tell Coolify to deploy, so that a mistake which
a test finds never goes live. Once PartStudio runs, set this up:

1. In Coolify, switch on the API under *Settings → Advanced → API access*. Under *Keys & Tokens → API Tokens*,
   create a token with the permission *deploy* and no other.
2. In the resource of PartStudio, copy the address under *Webhooks → Deploy webhook*.
3. On GitHub, open the settings of the repository, then *Secrets and variables → Actions*. Add the address as
   `COOLIFY_WEBHOOK` and the token as `COOLIFY_TOKEN`.

Without these secrets, or if GitHub cannot reach your Coolify, press *Redeploy* there after the tests
passed.

For each update:

1. Check that the last backup of the database is fresh.
2. Push or merge to `main`. When Coolify deploys, `migrate` changes the database, then the new version starts.
   During that time PartStudio cannot be reached.
3. Look at *Administration → Jobs*. It says whether the worker runs and how its jobs went.

## 10. Backups

If all services share one server, both backups must leave it.

- **Database:** in the PostgreSQL resource, schedule a daily backup to an external storage. Coolify can use
  S3, SFTP, FTPS and WebDAV for it.
- **Files:** copy the `partstudio` bucket daily to an external location, for example with `rclone copy`.
  Files are never changed, so a copy that only adds is safe. Do not use a mode that deletes. The folder
  `packages/` can be left out, because the worker builds the packages for KiCad again.

Run the file copy **after** the database backup. A newer copy of the files is harmless, an older one can
miss files that the database expects.

### Restore

1. Restore the files into the bucket.
2. Restore the database into an **empty** database:
   `pg_restore --no-owner --exit-on-error -d DATABASE_URL backup.dump`
3. Run `python manage.py migrate`, in case the application is newer than the backup.
4. Run `python manage.py verify_files`. It must report 0 missing and 0 damaged.
5. Run the job *Build the package for KiCad* under *Administration → Jobs*.

Practise this before you enter real data, and again now and then.

## 11. Checks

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
- The privileges for CAD data did nothing in the first version. Now they do, so check which roles have them.
  Those for parity and export are gone.
- PCB revisions, MPNs and part revisions that were *withdrawn* or *removed* are now called *discarded*.

**Going back:** set `DATABASE_URL` to the old database again and deploy commit `3091d33`. What was entered
in the new version since then is not in the old database.
