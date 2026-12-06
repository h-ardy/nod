#!/bin/sh
# Runs every Nod test suite (needs python3 with aiohttp, mcp, cryptography, pillow, pyyaml, numpy, pytesseract; g++; git; brew install tesseract).
# The agent test also checks the Anthropic SDK path if the anthropic package is installed (no key or network needed).
set -e
cd "$(dirname "$0")"
(cd firmware/sim && ./build.sh && python3 firmware_test.py)
(cd host && python3 tests/e2e_test.py && python3 tests/chain_test.py && python3 tests/rules_test.py && python3 tests/log_test.py)
python3 airlock/tests/imagelab_sim_test.py
python3 airlock/tests/snapshot_test.py
python3 airlock/tests/airlock_test.py
python3 airlock/tests/recipe_test.py
PYTHONPATH=host python3 host/tests/agent_test.py
