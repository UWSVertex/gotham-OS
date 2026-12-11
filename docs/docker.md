# Running Gotham OS with Docker

Gotham runs as one Docker container. You need Docker and nothing else. The same steps work on Linux, Mac and Windows.

## Install

1. Install and start Docker: **Docker Desktop** (Mac, Windows) or **Docker Engine** (Linux).
2. Run this one line:

   ```bash
   git clone https://github.com/UWSVertex/gotham-OS.git && cd gotham-OS && docker compose up -d --build
   ```

3. Open http://localhost:8000. The **Vault** panel opens: click through your folders to your Obsidian vault and press **Use this vault**. The map fills in right away.

That's all. No `.env` file is needed. The first build takes a few minutes. After that, `docker compose up -d` starts it in seconds. You can change the vault any time with **Vault** in the Launch menu, and Gotham remembers your choice.

### What Gotham can see

To let you choose the vault, Docker gives Gotham your home folder (it appears inside the container as `/host-home`), plus the drive in `GOTHAM_DRIVE` if you set one. Gotham can read and write files there. It only lists folders in the Vault panel and only changes files in the vault you choose, but if you'd rather not share your whole home folder, remove the `/host-home` line from `compose.yaml` and set `GOTHAM_VAULT` in `.env` instead (see below).

On Windows, Docker Desktop does not pass file-change events from your drives into the container, so Gotham checks the vault for changes every 2 seconds instead. It does this by itself; set `AGENTOS_WATCH_POLL_SECONDS` under `environment:` in `compose.yaml` to change the interval.

On Linux, files are written as user id 1000. If your own user id is different (check with `id -u`), add `user: "<your id>:<your group id>"` under `gotham:` in `compose.yaml`, or saving notes into the vault will fail.

### Optional settings (`.env`)

Copy `.env.example` to `.env` (PowerShell: `copy .env.example .env`) only if you want to change one of these:

- `GOTHAM_VAULT`: a fixed default vault folder, used until you choose another one in Gotham.
- `GOTHAM_DRIVE`: another drive or folder the Vault panel can browse, for a vault outside your home folder (for example `GOTHAM_DRIVE=D:/` on Windows). It appears as a button next to **Home**. Gotham can read and write it like the home folder.
- `GOTHAM_SECRET_KEY`: leave empty and Gotham makes one on first start and keeps it.
- `GOTHAM_TOKEN` and `GOTHAM_ALLOWED_HOSTS`: for opening Gotham from another device (see Safety notes).
- `OLLAMA_URL`, `VOICESTUDIO_URL`, `VOICESTUDIO_API_KEY`: see below.

## Everyday commands

```bash
docker compose up -d       # start
docker compose down        # stop
docker compose logs -f gotham   # see what it is doing
```

## Optional: voice and local models

Gotham works without these. Add them only when you want them.

- **VoiceStudio** (Alfred's voice; needs an NVIDIA GPU): set `VOICESTUDIO_API_KEY` in `.env`, then `docker compose --profile voice up -d --build`. Manage voices at http://localhost:3900.
- **Ollama** (local language models): `docker compose --profile ollama up -d --build`, then `docker compose exec ollama ollama pull gemma4:12b`. Set `OLLAMA_URL=http://ollama:11434` in `.env`.
- **Ollama or VoiceStudio already installed on your computer:** leave the profiles off and point Gotham at them with `OLLAMA_URL=http://host.docker.internal:11434` and `VOICESTUDIO_URL=http://host.docker.internal:3900`. Ollama must listen on all interfaces for this to work from the container.

NVIDIA GPUs need the NVIDIA Container Toolkit on the host. Docker on a Mac cannot use the Apple GPU, so on a Mac run Ollama and VoiceStudio as normal apps.

## Safety notes

- The port is bound to `127.0.0.1`, so only this computer can connect. To use Gotham from another device, set `GOTHAM_TOKEN` and `GOTHAM_ALLOWED_HOSTS`, change the port mapping to `"8000:8000"`, and reach it through Tailscale or a VPN, never a public port.
- The microphone in the browser needs HTTPS when Gotham is opened from another device.
- Never sync the `gotham-data` volume with Obsidian Sync or Git. Only the vault is synced.
- VoiceStudio's default voice-model weights are licensed for non-commercial use.
