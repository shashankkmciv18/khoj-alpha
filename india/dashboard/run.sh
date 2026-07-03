#!/bin/bash
# Start the India Trading Dashboard
cd "$(dirname "$0")"
echo "Starting India Trading Dashboard at http://localhost:8000"
python3 server.py
