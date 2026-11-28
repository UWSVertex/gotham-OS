# Running Gotham OS with Docker

Gotham runs as one Docker container. You need Docker and nothing else. The same steps work on Linux, Mac and Windows.

## Install

1. Install and start Docker: **Docker Desktop** (Mac, Windows) or **Docker Engine** (Linux).
2. In the Gotham OS folder, copy the settings file:

   ```bash
   cp .env.example .env
   ```

   On Windows PowerShell use `copy .env.example .env`.

3. Edit `.env` and set two values:
   - `GOTHAM_VAULT`: the folder of your Obsidian vault.
   - `GOTHAM_SECRET_KEY`: a long random text. Create one with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.

4. Start Gotham:

   ```bash
   docker compose up -d --build
   ```

5. Open http://localhost:8000 in your browser.

The first build takes a few minutes. After that, `docker compose up -d` starts it in seconds.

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
