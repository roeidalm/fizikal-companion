# Container deployment and releases

The initial public release is **0.3.0**. It runs the complete application using
synthetic demo clubs. Live Fizikal authentication and native account actions
remain unavailable. No provider credentials are required to evaluate it.

## Run a published version

Download `docker-compose.yml` and `SHA256SUMS` from the GitHub release, verify
the checksum, and run:

```sh
sha256sum --check --ignore-missing SHA256SUMS
docker compose -f docker-compose.yml pull
docker compose -f docker-compose.yml up -d
```

The image is `ghcr.io/roeidalm/fizikal-companion:0.3.0`, with Linux amd64 and
arm64 variants. The interface is bound to http://127.0.0.1:8188. For remote
access, use an SSH tunnel or your existing authenticated reverse proxy.
The first visit offers demo setup; its server key is generated locally.

The Compose service uses UID 65534, a read-only root filesystem, no Linux
capabilities, no privilege escalation, and a writable named `/data` volume.
The volume holds the database and private configuration. It is never included
in the repository, container image, integration ZIP, or release assets.

`FIZIKAL_IMAGE` can override the default image with an exact version or digest:

```sh
FIZIKAL_IMAGE=ghcr.io/roeidalm/fizikal-companion:0.3.0 docker compose up -d
```

## Upgrades and moving hosts

Back up `/data` before upgrading. Keep the Compose project name and named
volume stable. Do not use `down --volumes` on an installation whose data you
want to retain. Existing bind mounts must be writable by UID 65534.

[Encrypted state transfer](../docs/state-transfer-he.md) preserves the local
server key, clubs, journal and rules. Keep the original server stopped while
cutting over, so two copies cannot run the same automation simultaneously.
This does not transfer native-app device credentials or attestation keys.

## Release process

1. Update the project and integration versions, release Compose default and
   reviewed `releases/vX.Y.Z.md` notes.
2. Run Python, JavaScript, privacy, source parity and integration checks.
3. Push the reviewed changes, then create the matching `vX.Y.Z` tag.
4. The tag workflow runs all checks, builds on native amd64 and arm64 runners,
   publishes images with provenance and SBOM, and verifies the platform index.
5. Both published platform variants are pulled and exercised through setup,
   booking, cancellation, waitlists, calendar export, journal, club isolation
   and restart persistence. Only then is the GitHub release created.

Release assets contain the Home Assistant integration, Compose file and
checksums. All actions that publish are pinned to reviewed commit SHAs and
use the workflow's short-lived GitHub token; no personal token is stored.

The first GHCR package starts private under GitHub's registry defaults. Its
owner must make that package public once; anonymous pulling is checked during
the initial publication. Subsequent releases reuse the package visibility.

## Build locally

From the repository root:

```sh
docker build --target test -f fizikal-server/Dockerfile -t fizikal-test .
docker build --target runtime -f fizikal-server/Dockerfile -t fizikal-runtime .
docker compose -f deploy/docker-compose.yml up --build -d
```

The build context excludes runtime configuration, credentials, databases,
captures, backup archives, private keys and local research evidence.
