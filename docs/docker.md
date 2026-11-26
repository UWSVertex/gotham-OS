# Running Gotham OS with Docker

Gotham runs as one container. VoiceStudio (Alfred's voice) and Ollama (the brain) can run as containers next to it, or as normal apps on the computer.

| Service | What it does | Port (this computer only) |
|---|---|---|
| `gotham` | The city, the HUD, the agent API, the file watcher | 8000 |
| `voicestudio` (profile `voice`) | Speech: Alfred's voice and transcription | 3900 |
| `ollama` (profile `ollama`) | Local language models | 11434 |

## 1. One-time setup

```bash
cp .env.example .env
```

Edit `.env`:
- `GOTHAM_VAULT`: the folder of your Obsidian vault (the one Obsidian Sync keeps up to date)
- `GOTHAM_SECRET_KEY` and `VOICESTUDIO_API_KEY`: long random values, for example from `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`

## 2. Linux desktop (RTX 5060 Ti)

GPU containers need the **NVIDIA Container Toolkit** on the host. Check it with:

```bash
docker run --rm --gpus all nvidia/cuda:12.8.0-base-ubuntu22.04 nvidia-smi
```

**Option A — Ollama stays a normal app (models you already downloaded stay where they are):**

Ollama listens only on 127.0.0.1 by default, which a container cannot reach. Let it listen on all interfaces and keep it firewalled from the network:

```bash
sudo systemctl edit ollama
```

Add `Environment="OLLAMA_HOST=0.0.0.0"` under `[Service]`, then:

```bash
sudo systemctl restart ollama
```

Start Gotham and VoiceStudio:

```bash
docker compose --profile voice up -d --build
```

**Option B — Ollama in a container too:** set `OLLAMA_URL=http://ollama:11434` in `.env`, then:

```bash
docker compose --profile voice --profile ollama up -d --build
docker compose exec ollama ollama pull gemma4:12b
```

Models downloaded on the host are not shared with the container; pull them again.

## 3. MacBook (Apple Silicon)

Docker on a Mac cannot use the Apple GPU. Run **Ollama** and **VoiceStudio** as the normal Mac apps, and only Gotham in Docker:
- In `.env`: `OLLAMA_URL=http://host.docker.internal:11434` and `VOICESTUDIO_URL=http://host.docker.internal:3900`

```bash
docker compose up -d --build
```

## 4. Open it

- Gotham: http://localhost:8000 (with a token: `http://localhost:8000/#token=<GOTHAM_TOKEN>`)
- VoiceStudio, to install models and design or clone Alfred's voice: http://localhost:3900 (sign in with `VOICESTUDIO_API_KEY`)

Useful commands:

```bash
docker compose logs -f gotham
docker compose ps
docker compose down
```

## Safety notes

- Ports are bound to `127.0.0.1`, so only this computer can connect. To use Gotham from another device, set `GOTHAM_TOKEN` and `GOTHAM_ALLOWED_HOSTS`, change the port mapping to `"8000:8000"`, and reach it through Tailscale or a VPN, never a public port.
- The microphone in the browser needs HTTPS when Gotham is opened from another device (for example Tailscale's certificates).
- Never sync the `gotham-data` volume with Obsidian Sync or Git; only the vault is synced.
- VoiceStudio's default voice-model weights are licensed for non-commercial use.
