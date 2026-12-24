#!/bin/zsh
set -eu
cd "${0:A:h}/.."
exec .venv/bin/python -I scripts/obsidian_demo.py --web --site BE --scope shared
