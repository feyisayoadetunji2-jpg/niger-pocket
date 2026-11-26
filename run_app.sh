#!/usr/bin/env bash
# ==============================================================================
# NaijaPocket One-Click App Runner
# ==============================================================================

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR/backend" || exit 1

# Activate virtual environment
if [ -d ".venv" ]; then
    source .venv/bin/activate
elif [ -d "../venv" ]; then
    source ../venv/bin/activate
else
    echo "❌ Virtual environment not found. Please create one with 'python3 -m venv .venv'."
    exit 1
fi

echo "=============================================================="
echo "🚀 Starting NaijaPocket..."
echo "📍 Backend API & Frontend App: http://127.0.0.1:8000"
echo "👉 Open your browser at: http://127.0.0.1:8000"
echo "⏹️  Press Ctrl+C to stop the server"
echo "=============================================================="

# Launch Django development server
python manage.py runserver 8000
