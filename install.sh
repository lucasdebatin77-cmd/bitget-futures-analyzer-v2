#!/usr/bin/env bash
# Install BitgetFuturesAnalyzer v2.1
set -euo pipefail

echo "🚀 Installing BitgetFuturesAnalyzer v2.1..."

# Check Python
if ! command -v python3 >/dev/null 2>&1; then
  echo "❌ python3 not found. Install Python 3.10+ first." >&2
  exit 1
fi

py_major_minor=$(python3 -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')
required="3.10"
if [ "$(printf '%s\n' "$required" "$py_major_minor" | sort -V | head -n1)" != "$required" ]; then
  echo "❌ Python >= $required required (found $py_major_minor)" >&2
  exit 1
fi
echo "✓ Python $py_major_minor detected"

# Venv
if [ ! -d venv ]; then
  echo "→ Creating virtual environment..."
  python3 -m venv venv
fi
# shellcheck disable=SC1091
source venv/bin/activate

echo "→ Upgrading pip..."
pip install --upgrade pip >/dev/null

echo "→ Installing dependencies..."
pip install -r requirements.txt

echo "→ Creating directories..."
mkdir -p signals logs dashboard config data

if [ ! -f config/config.yaml ]; then
  echo "→ Copying config template..."
  cp config/config.yaml.template config/config.yaml
else
  echo "✓ config/config.yaml already exists"
fi

if [ ! -f .env ]; then
  cp .env.example .env
  echo "→ Created .env from template. Edit with your credentials."
fi

echo ""
echo "✅ Installation complete."
echo ""
echo "Next steps:"
echo "  1. Edit .env with your API keys and DASHBOARD_TOKEN."
echo "  2. Run tests:    pip install -r requirements-dev.txt && pytest"
echo "  3. Run analyzer: python -m src.analyzer"
echo "  4. Or Docker:    docker compose up -d --build"
echo ""
echo "Dashboard: http://localhost:8081"
echo "API:       http://localhost:8080 (bearer \$DASHBOARD_TOKEN)"
echo "Metrics:   http://localhost:9090/metrics"
