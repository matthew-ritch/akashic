#!/bin/sh
set -e

# Build Docker image
echo "Building Docker image..."
docker build -t akashic .

# Install wrapper to /usr/local/bin
WRAPPER=/usr/local/bin/akashic
echo "Installing akashic to $WRAPPER..."

cat > "$WRAPPER" << 'WRAPPER_EOF'
#!/bin/sh
# login needs a headed browser — run natively outside Docker
if [ "$1" = "login" ]; then
    python3 -m akashic "$@"
    exit $?
fi

docker run --rm -it \
    -e AKASHIC_LLM_API_KEY="${AKASHIC_LLM_API_KEY}" \
    -e AKASHIC_LLM_BASE_URL="${AKASHIC_LLM_BASE_URL}" \
    -e AKASHIC_LLM_MODEL="${AKASHIC_LLM_MODEL}" \
    -v akashic-data:/scans \
    -v "$HOME/.akashic:/root/.akashic" \
    -p 4040:4040 \
    akashic "$@"
WRAPPER_EOF

chmod +x "$WRAPPER"

# Install Python package natively for the login command
if command -v python3 >/dev/null 2>&1; then
    PY_VERSION=$(python3 -c "import sys; print(sys.version_info >= (3, 12))" 2>/dev/null)
    if [ "$PY_VERSION" = "True" ]; then
        echo "Installing Python package for login command..."
        pip3 install -e . --quiet
        python3 -m playwright install chromium --quiet
    else
        echo "Warning: Python 3.12+ not found. 'akashic login' will not work."
        echo "         For auth, install Python 3.12+ and re-run install.sh."
    fi
else
    echo "Warning: Python not found. 'akashic login' will not work."
fi

echo ""
echo "Done. Add to your shell profile:"
echo "  export AKASHIC_LLM_API_KEY=sk-ant-..."
echo ""
echo "Then run:"
echo "  akashic scan https://your-app.com"
