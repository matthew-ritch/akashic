# Akashic

Akashic aligns your product and engineering organizations.

## Features

- Run an automated cognitive walkthrough of your product
- Diff that against your spec to see misalignments

For some sample diffs against popular apps, check out: 
- https://matthewritch.com/akashic/linear
- https://matthewritch.com/akashic/plausible
- https://matthewritch.com/akashic/basecamp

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

**Diff your app against your spec:**

```sh
akashic scan https://your-app.com --spec ./path/to/your-spec.md
```

Opens a report at http://localhost:4040/diff when done.


**Scan your app without a spec:**

```sh
akashic scan https://your-app.com
```

Opens a report at http://localhost:4040/report when done.

**Run `akashic --help` or `akashic [CMD] --help` for more**

## Auth

For apps that require login, save your session first:

```sh
akashic login https://your-app.com
```

This opens a browser window. Log in normally, then press ENTER. The session is saved to `~/.akashic/auth/` and used automatically on future scans.

`login` runs natively (not in Docker) because it needs a real browser window. It requires `playwright install chromium` to be run once after install. `install.sh` handles this if Python 3.12+ is available.

## Examples

Run akashic against one of the examples in `./test_pairs`:

```sh
akashic login https://linear.app
akashic scan https://linear.app --spec ./test_pairs/linear_spec.md
```
