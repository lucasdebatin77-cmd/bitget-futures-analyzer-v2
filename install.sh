#!/bin/bash
# Install BitgetFuturesAnalyzer v2.0

echo "🚀 Installing BitgetFuturesAnalyzer v2.0..."
echo "============================================"

# Check Python version
python_version=$(python3 --version 2>&1 | awk '{print $2}')
echo "Python version: $python_version"

# Create virtual environment
echo "Creating virtual environment..."
python3 -m venv venv
source venv/bin/activate

# Install dependencies
echo "Installing dependencies..."
pip install --upgrade pip
pip install -r requirements.txt

# Create directories
echo "Creating directories..."
mkdir -p signals logs dashboard config

# Copy config template
echo "Setting up configuration..."
cp config/config.yaml.template config/config.yaml

echo ""
echo "✅ Installation complete!"
echo ""
echo "Next steps:"
echo "1. Edit config/config.yaml with your API keys"
echo "2. Run: python -m src.analyzer"
echo "3. Or use Docker: docker-compose up -d"
echo ""
echo "Dashboard will be available at: http://localhost:8080"
