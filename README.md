# zeroday-scanner

A small, dependency-free daemon that watches authoritative public vulnerability
feeds and raises a **desktop notification** the moment a new actively-exploited
or High/Critical vulnerability appears.

It monitors the feeds defenders actually use to catch real in-the-wild
exploitation — not dark-web/leak-site scraping:

- **CISA KEV** (Known Exploited Vulnerabilities) — the authoritative "being
  exploited right now" catalog.
- **NVD** — newly published CVEs, filtered to High/Critical (CVSS ≥ 7.0).

## Why it won't spam you

On the **first** poll of each source, the current feed contents are recorded as
a baseline *without* notifying. Only vulnerabilities that appear **after** that
baseline trigger an alert. So you get pinged about genuinely new items, not the
entire back-catalog.

## Requirements

- **Python 3.9+**. No third-party packages — standard library only.
- A desktop notification backend (auto-detected):
  - **Linux**: `notify-send` (install `libnotify-bin` / `libnotify`)
  - **macOS**: `osascript` (built in)
  - **Windows**: PowerShell (built in)
  - If none is available, alerts still print to the console/log.

## Quick start

```bash
# 1. Confirm notifications actually reach your desktop
python -m scanner --test-notify

# 2. See what it *would* alert on right now, without notifying or saving state
python -m scanner --once --dry-run

# 3. Establish the baseline (first real run: records current feeds, no alerts)
python -m scanner --once

# 4. Run it as a daemon (polls every 30 min by default)
python -m scanner
```

Stop the daemon with Ctrl-C; it shuts down cleanly after the current cycle.

## Configuration

Everything is optional. Precedence: built-in defaults < `config.json` <
environment variables. Copy `config.example.json` to `config.json` to customize,
or set env vars.

| Env var | config.json key | Default | Meaning |
|---|---|---|---|
| `SCANNER_INTERVAL` | `interval` | `1800` | Seconds between polls |
| `SCANNER_SOURCES` | `sources` | `cisa_kev,nvd` | Which feeds to watch |
| `SCANNER_MIN_CVSS` | `min_cvss` | `7.0` | NVD severity floor (base score) |
| `SCANNER_KEYWORDS` | `keywords` | *(none)* | Only alert if text matches one of these (e.g. `cisco,nginx,fortinet`) — great for narrowing to your own stack |
| `SCANNER_STATE_FILE` | `state_file` | `~/.local/state/zeroday-scanner/state.json` | Where seen-ids are persisted |
| `SCANNER_MAX_NOTIFICATIONS` | `max_notifications` | `5` | Max individual popups per poll before collapsing to a summary |
| `SCANNER_HTTP_TIMEOUT` | `http_timeout` | `30` | HTTP timeout (seconds) |
| `SCANNER_NVD_LOOKBACK_DAYS` | `nvd_lookback_days` | `7` | How far back the first NVD poll seeds |
| `NVD_API_KEY` | `nvd_api_key` | *(none)* | Optional [NVD API key](https://nvd.nist.gov/developers/request-an-api-key) for a higher rate limit |

### Narrow alerts to your stack

```bash
SCANNER_KEYWORDS="cisco,fortinet,nginx,log4j,vmware" python -m scanner
```

## Run it in the background

### Linux (systemd user service)

Create `~/.config/systemd/user/zeroday-scanner.service`:

```ini
[Unit]
Description=zeroday-scanner
After=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/zeroday-scanner
ExecStart=/usr/bin/python3 -m scanner
Restart=on-failure
# Optional: Environment=SCANNER_KEYWORDS=cisco,nginx

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now zeroday-scanner
# Needs a running graphical session for notify-send to reach your desktop.
# To keep it running after logout: loginctl enable-linger $USER
journalctl --user -u zeroday-scanner -f   # watch its logs
```

### macOS (launchd)

Create `~/Library/LaunchAgents/com.local.zeroday-scanner.plist` pointing
`ProgramArguments` at `python3 -m scanner` with `WorkingDirectory` set to this
repo, then `launchctl load ~/Library/LaunchAgents/com.local.zeroday-scanner.plist`.

## How it works

```
sources/  -> each feed normalizes into a Finding
state.py  -> remembers which ids were already seen (atomic JSON store)
daemon.py -> poll loop: fetch, diff against state, notify on new, persist
notify.py -> native desktop notification (+ console fallback)
```

Every source emits the same `Finding` shape, so dedupe, notification, and
logging never care which feed an item came from. A source failing one cycle is
logged and retried with exponential backoff; it never crashes the daemon or
affects other sources.

## Development / tests

Tests use only the standard library and never touch the network (feeds are
mocked from saved fixtures in `tests/fixtures/`):

```bash
python -m unittest discover -s tests -v
# or, if you have pytest:
python -m pytest
```

## Scope note

This tool tracks **published, authoritative disclosures** of vulnerabilities
that are being exploited or are High/Critical severity — the signal defenders
use for patch prioritization and threat awareness. It intentionally does not
attempt to source unpublished exploit code.
