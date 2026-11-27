# Docker Desktop on Windows

Docker was unavailable during the current local verification. These instructions are for a later manual check; they do not mean the image or container has been tested.

## Install and start Docker Desktop

1. Review Docker's current [Windows installation guide](https://docs.docker.com/desktop/setup/install/windows-install/) and its system requirements.
2. Install Docker Desktop for Windows. The WSL 2 backend is the usual choice for Linux containers; follow Docker's current prompts and reboot if requested.
3. Start Docker Desktop and wait for the engine to report that it is running.
4. In PowerShell, verify the CLI and Compose plugin:

   ```powershell
   wsl --version
   docker version
   docker compose version
   ```

   If WSL is missing or outdated, follow the linked Docker/Microsoft instructions rather than changing application networking.

## Build and run NaaPani V2 locally

Do not overwrite an existing `.env`: it may already contain the Sarvam key. If there is no `.env`, copy the example and add a local `SECRET_KEY` without publishing it. Keep the existing key backend-only.

```powershell
Set-Location C:\NaaPani-V2
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose config --quiet
docker compose up --build -d
Invoke-RestMethod http://127.0.0.1:5052/health
docker compose ps
```

The published host binding is loopback-only at `127.0.0.1:5052`; the container's internal port is 5000. Do not change the host binding to `0.0.0.0` or expose this unauthenticated, single-worker app to a network.

The expected health response is `status=ok` and `database=connected`. If port 5052 is already in use, set `HOST_PORT` to another free local port in the current PowerShell session before running Compose:

```powershell
$env:HOST_PORT = "5053"
docker compose up --build -d
Invoke-RestMethod http://127.0.0.1:5053/health
```

## SQLite persistence check

Compose stores SQLite at `/data/naapani.sqlite3` in the named `naapani_data` volume. Use only a clearly labeled test record for a persistence check:

1. Confirm the container health endpoint.
2. Save one disposable test record through the app and confirm it appears in history.
3. Restart only the container with `docker compose restart web`.
4. Confirm health and that the same test record remains.

Do not use the existing local database as a test database. `docker compose down` stops/removes the container but keeps the named database volume. **Do not use `docker compose down -v`**, which deletes that volume.

## Stop

```powershell
docker compose down
```

This leaves the named SQLite volume in place. Docker setup/build/health/persistence verification still needs to be performed manually on a machine with Docker Desktop.
