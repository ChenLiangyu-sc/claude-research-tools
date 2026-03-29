#!/bin/bash
# GitHub Tracker wrapper script
# Usage: github_tracker.sh <command> [args...]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(dirname "$SCRIPT_DIR")"

# Activate virtual environment and run github-tracker
source "$SKILL_DIR/.venv/bin/activate"
cd "$SKILL_DIR"
python -m github_tracker.cli "$@"
