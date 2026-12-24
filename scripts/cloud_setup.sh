#!/usr/bin/env bash
# Prepares a fresh Linux machine for this repository: a cloud session of Claude Code (Ubuntu 24.04) or a container.
# Run it again at will: what is installed and has not changed since is skipped. In doubt, delete
# .venv/ (and .venv-ha/) and run it again.
#
#   bash scripts/cloud_setup.sh       the API, its tests and ruff, in .venv/
#   bash scripts/cloud_setup.sh ha    also the tests of the Home Assistant integration, in .venv-ha/ (Python 3.14)
#
# The tests that draw the card also need Node.js, which a cloud session has: without it they are skipped or fail.
# It reaches PyPI, Ubuntu's archive when the machine has no Python 3.12 or 3.13, and GitHub for Python 3.14 (`ha`).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

case "${1:-}" in
  "" | ha) ;;
  *) echo "usage: bash scripts/cloud_setup.sh [ha]" >&2; exit 2 ;;
esac

# The versions the CI runs, able to make a virtual environment (Ubuntu ships ensurepip apart).
find_python() {
  local candidate
  for candidate in python3.13 python3.12 python3; do
    if "$candidate" -c 'import sys, ensurepip; sys.exit(not (3, 12) <= sys.version_info < (3, 14))' 2>/dev/null; then
      echo "$candidate"
      return
    fi
  done
}

# Runs the rest of the line unless <venv> already holds what its files ask for: install <venv> <file read> <command...>
install() {
  local stamp="$1/.cloud-setup" wanted
  wanted=$(cat "$2" scripts/cloud_setup.sh | sha256sum)
  if [ "$(cat "$stamp" 2>/dev/null)" = "$wanted" ]; then
    echo "$1: nothing to do"
    return
  fi
  rm -f "$stamp" # an install cut short must not pass for the one before
  "${@:3}"
  echo "$wanted" >"$stamp"
  echo "$1: installed"
}

if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
  python=$(find_python)
  if [ -z "$python" ]; then
    sudo=""
    [ "$(id -u)" = 0 ] || sudo=sudo
    $sudo apt-get update -q
    $sudo apt-get install -qy python3.12 python3.12-venv
    python=python3.12
  fi
  "$python" -m venv --clear .venv
fi
install .venv requirements.txt .venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt

if [ "${1:-}" = ha ]; then
  # Not the uv of the machine: an old one knows only the first releases of Python 3.14, and Home Assistant asks for 3.14.2.
  uv=.venv/bin/uv
  [ -x "$uv" ] || .venv/bin/python -m pip install -q --disable-pip-version-check uv
  if ! .venv-ha/bin/python -c 'import sys; sys.exit(sys.version_info < (3, 14, 2))' 2>/dev/null; then
    "$uv" venv -q --clear --python ">=3.14.2,<3.15" .venv-ha
  fi
  install .venv-ha tests_ha/requirements.txt "$uv" pip install -q --python .venv-ha/bin/python -r tests_ha/requirements.txt
fi
