# openvoice_setup

Everything customised on the home OpenVoiceOS Raspberry Pi (Debian 13 trixie, aarch64) on top of a
stock [ovos-installer](https://github.com/OpenVoiceOS/ovos-installer) run, so the box can be rebuilt from scratch.

No secrets or host-specific identifiers are stored here. Tokens and keys are `${PLACEHOLDERS}` filled from a git-ignored `setup.env` at
install time, and the login user, LAN IP and UID/GID are `__TOKENS__` replaced by `install/apply.sh`; the familIA proxy's AWS credentials live only in `/etc/familIA/proxy.env` on the Pi.

Related repositories:

| Repo | What |
|---|---|
| [familIA](https://github.com/mahdsip/familIA) | Lambda + API Gateway `/ask` (the LLM brain), Terraform, original proxy script |
| [home-mcp](https://github.com/mahdsip/home-mcp) | MCP server (Home Assistant, Plex, Nextcloud, PhotoPrism, Prometheus) the proxy calls over SSH. Installed on its own host; not duplicated here |

## Architecture

```
mic -> OVOS (wake word, STT, intents) --skills--> Home Assistant, Plex, OCP ...
                     |
                     +-- no intent matched -> persona "familIA" -> familIA proxy (127.0.0.1:8080)
                                                                    |-- SigV4 --> API Gateway /ask (familIA Lambda)
                                                                    '-- ssh, forced command --> home-mcp tools
browser -> HiveMind webchat (:9090) -> HiveMind core (:5678) -> OVOS messagebus (127.0.0.1:8181)
browser -> Open WebUI (:3000) -> familIA proxy (no OVOS: no skills, no Home Assistant control)
```

### Full picture: this Pi, the home LAN and the familIA cloud

How this Pi fits with [home-mcp](https://github.com/mahdsip/home-mcp) on the
home LAN and with the [familIA](https://github.com/mahdsip/familIA) backend in
AWS. The AWS side is documented in detail in the familIA repository.

```mermaid
flowchart TD
    subgraph Local["Your machine"]
      Disk[Local document folders<br/>+ WhatsApp chats as Markdown]
    end

    subgraph Pi["Raspberry Pi (OVOS)"]
      OV[OpenVoice server] -->|OpenAI API, localhost| PX[OpenAI-compat proxy<br/>+ MCP client]
    end

    subgraph Home["Home LAN"]
      MCP[home-mcp<br/>MCP Pi]
      MCP -->|HTTP, outbound only| PROM[Prometheus]
      MCP -->|allowlisted lights/plugs| HA[Home Assistant]
      MCP -->|read-only| PLEX[Plex · PhotoPrism]
      MCP -->|CalDAV / CardDAV| NC[Nextcloud]
    end

    OMIDEV[Omi wearable + app]

    subgraph AWSOMI["AWS — Omi bucket region (omi-server)"]
      OB[(S3 Omi webhooks<br/>events/memory · events/day_summary)]
      OB -->|ObjectCreated| CV[Omi converter Lambda]
    end

    subgraph AWS["AWS — eu-central-1"]
      API[API Gateway HTTP API<br/>IAM auth] --> ORCH[Orchestrator Lambda]
      ORCH -->|intent + answer + live tools<br/>Converse| GEN[(Claude Haiku 4.5<br/>generation)]
      ORCH -->|personal? RAG first<br/>lambda:InvokeFunction| QL[Retriever Lambda]
      QL -->|Retrieve chunks only| KB[Bedrock Knowledge Base]
      S3[(S3 documents<br/>KMS-encrypted)]
      S3O[(S3 Omi documents<br/>Markdown, KMS-encrypted)]
      KB -->|data source 1: documents| S3
      KB -->|data source 2: Omi| S3O
      KB -->|embed chunks + questions| EMB[(Titan Text v2<br/>embeddings)]
      KB -->|parse tables, layout,<br/>scanned PDFs| PARSE[(Claude Haiku 4.5<br/>FM parsing)]
      KB -->|write / search vectors| V[(S3 Vectors)]
      KB -->|extracted images<br/>multimodal| SUP[(S3 supplemental)]
      S3 -->|ObjectCreated/Removed| AS[Auto-sync Lambda]
      S3O -->|ObjectCreated/Removed *.md| AS
      SCH[EventBridge weekly<br/>one per data source] --> AS
      AS -->|StartIngestionJob<br/>per data source| KB
      KMS[(KMS CMK)] -. encrypts .- S3
      KMS -. encrypts .- S3O
      KMS -. encrypts .- V
      KMS -. encrypts .- SUP
    end

    Disk -->|weekly sync_docs.sh<br/>+ metadata sidecars| S3
    PX -->|POST /ask, SigV4| API
    PX -->|SSH, stdio MCP<br/>forced command| MCP
    OMIDEV -->|webhooks| OB
    CV -->|Markdown + .metadata.json| S3O
```

## tiki: talk to the assistant from a terminal
`tiki/` is a small command-line client that sends what you type to OVOS through HiveMind, exactly as a voice
satellite would, and prints what OVOS says back: OVOS skills first, then the familIA persona (documents,
conversations and home MCP tools). Built like `myagent` in the `llm` repo: shell entry point, a `tiki_cli`
package, a local `.venv`, private settings outside git (`~/.config/tiki/credentials.env`, 600).

```bash
cd tiki
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt   # pinned like requirements/hivemind.txt
ln -sfn "$PWD/tiki" ~/.local/bin/tiki
# on the OVOS Pi, as the HiveMind user: create a client and note its access key and password
~/.venvs/hivemind/bin/hivemind-core add-client --name tiki-<host>
tiki setup      # host, port, access key and password (hidden)
tiki doctor     # config, permissions, network, handshake
tiki            # interactive; or: tiki "¿qué tengo mañana?"
```
HiveMind listens on the LAN only (`BIND_IP`), so tiki works from home; outside, publish port 5678 inside a
VPN first. Tests: `.venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest tiki/tests`.

## What is customised

| Area | Files | Why |
|---|---|---|
| OVOS config | `ovos/config/mycroft.conf` | es-ES, Vosk STT (`vosk-model-small-es-0.3`), Piper TTS `es_ES-sharvard-medium`, wake word "hey tiki" (Vosk, `contains` rule; "hey mycroft" disabled), Silero VAD, intent pipeline with the familIA persona last |
| familIA persona | `ovos/config/ovos_persona/familIA.json` | OpenAI solver pointed at the local proxy |
| Skill settings | `ovos/config/skills/*/settings.json`, `ovos/config/apps/*` | Home Assistant URL/token, Plex URL/token, alerts, disabled Wolfram |
| Plex skill | `skills/ovos-skill-plex/` | own skill (`ovos-skill-plex.mahdsip`), Spanish locale |
| Q104 skill | `skills/ovos-skill-q104/` | own OCP skill (`ovos-skill-q104.mahdsip`): Q104 Kansas City radio from the household's Tvheadend (channel 301, which needs the tv VPN) |
| OCP Spanish intents | `patches/ovos-ocp-pipeline-plugin-1.1.18-es-play-intent.diff` | adds "pon/ponme música de ...", "quiero escuchar ...", playlists |
| HiveMind core | `hivemind/config/server.json`, `systemd/system/hivemind-core.service` | websocket on the LAN IP, agent on the local messagebus |
| HiveMind webchat | `hivemind/webchat/` + `patches/hivemind-*.diff` | see below |
| familIA proxy | `familia-proxy/` | deployed version (newer than `familIA/scripts`), incl. the MCP bridge |
| Open WebUI | `open-webui/env.example`, `systemd/system/open-webui.service` | chat UI on the proxy, 1.6 GB memory cap, sign-ups pending approval |
| systemd | `systemd/` | all OVOS/HiveMind/proxy/Open WebUI units and drop-ins (mimalloc, RT priority, no swap), tmpfs state sync, apt upgrades at 03:00, tty1 autologin |
| System tuning | `system/etc/` | sysctl, zram/swap, BFQ scheduler, USB audio, tmpfs for `/tmp` and OVOS state |
| Audio / desktop | `user-config/` | PipeWire low latency + noise suppression, WirePlumber capture volume/no idle, labwc/kanshi |
| Python envs | `requirements/` | exact `pip freeze` + Python version of each venv |

Most of `systemd/`, `system/` and `user-config/` is generated by ovos-installer's tuning step; it is kept so a
rebuild ends up identical even if the installer changes.

### HiveMind webchat fixes

Upstream `hivemind-webchat` 0.2.2 loads its JS from `jarbashivemind.github.io` and binds to all interfaces. Here:

- `static/js/vendor/` vendors `asmcrypto.js`, `webcrypto-shim.js` (identical to upstream) and a patched
  `hivemind.js` (`patches/hivemind-js-vs-upstream.diff`):
  - per-browser session id (HiveMind 4 rejects non-admin clients on the shared `default` session);
  - replies to the server `HELLO` with that session. Without it HiveMind never registers the client: answers were
    spoken on the Pi's speaker instead of shown in the chat;
  - decrypts replies as UTF-8 (accents were garbled);
  - sends `lang: es-ES`.
- `templates/index.html` loads the vendored scripts with a `?v=` cache-buster (bump it after changing the JS).
- `hivemind-webchat-local` binds Tornado to `WEBCHAT_BIND` (default loopback) instead of every interface.

## Rebuild

1. Flash Raspberry Pi OS (Debian 13) and run ovos-installer (Spanish, tuning on). Reserve the
   Pi's IP on the router if the services will be exposed on the LAN.
2. On the Pi: `sudo apt install gettext-base patch rsync git unzip curl` and clone this repo.
3. `cp setup.env.example setup.env` and fill it in. `BIND_IP` defaults to `127.0.0.1` (nothing exposed); set the
   Pi's LAN IP to use the webchat, HiveMind and Open WebUI from other devices.
4. `./install/apply.sh` (or individual sections: `system user systemd ovos hivemind proxy openwebui`).
5. Manual steps the script prints:
   - fill `/etc/familIA/proxy.env` (`sudoedit`, template in `familia-proxy/proxy.env.example`);
   - create the webchat client: `~/.venvs/hivemind/bin/hivemind-core add-client --name webchat-casa`, and enter
     its access key and crypto key in the webchat page;
   - optional home-mcp tools: set `MCP_SERVER_COMMAND` and authorise the proxy key on the MCP host
     (home-mcp `deploy/authorize_proxy_key.sh`);
   - Open WebUI: open `http://<BIND_IP>:3000`, create the admin account first, then disable sign-ups.
   - optional remote access to Open WebUI, inside a Tailscale tailnet only (no Funnel): install
     Tailscale from `pkgs.tailscale.com/stable/debian/trixie`, `sudo tailscale up --hostname=<name>` and
     `sudo tailscale serve --bg http://<BIND_IP>:3000`; it is then served at `https://<name>.<tailnet>.ts.net`.
6. `sudo reboot` (fstab/sysctl/udev changes) and check: `systemctl --failed`, say "qué hora es".

## Keeping this repo up to date

`pip install --upgrade` of `hivemind-webchat` or `ovos-ocp-pipeline-plugin` overwrites the patched files: re-run
`./install/apply.sh hivemind` / `ovos`. After changing anything on the Pi, copy it back here; never copy real
`settings.json`, `proxy.env`, `open-webui/env` or `~/.config/hivemind-core/*.credentials` without replacing the
secrets with placeholders.
