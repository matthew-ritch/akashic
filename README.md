# Akashic

Akashic aligns your product and engineering organizations and prevents product drift.

v0 conducts an automated cognitive walkthrough of your product and generates an implicit spec. 

Diff it against your actual spec to see where your product story needs work.

## Requirements

- Docker
- An LLM API key

## Install

```sh
git clone https://github.com/matthew-ritch/akashic
cd v0
./install.sh
```

Add your API key to your shell profile:

```sh
# Anthropic (default)
export AKASHIC_LLM_API_KEY=sk-ant-...

# OpenAI or compatible endpoint
export AKASHIC_LLM_API_KEY=sk-...
export AKASHIC_LLM_BASE_URL=https://api.openai.com/v1
export AKASHIC_LLM_MODEL=gpt-4o
```

## Usage

**Scan an app:**

```sh
akashic scan https://your-app.com
```

Opens a report at http://localhost:4040/report when done.

**Scan with a specific focus:**

```sh
akashic scan https://your-app.com --instruction "focus on the onboarding flow"
```

**Re-serve a previous report:**

```sh
akashic report --latest
```

**List past scans:**

```sh
akashic list
```

## Auth

For apps that require login, save your session first:

```sh
akashic login https://your-app.com
```

This opens a browser window. Log in normally, then press ENTER. The session is saved to `~/.akashic/auth/` and used automatically on future scans.

> **Note:** `login` runs natively (not in Docker) because it needs a real browser window. It requires `playwright install chromium` to be run once after install — `install.sh` handles this if Python 3.12+ is available.

