#!/usr/bin/env bash
set -euo pipefail

# boycott-claude universal installer
# Usage: curl -fsSL https://kongeskog.github.io/boycott-claude/install.sh | bash
#
# Installs the boycott-claude CLI and symlinks the universal Agent Skill
# canonically into ~/.agents/skills/boycott-claude (plus compatibility links
# for detected ~/.codex, ~/.claude, and ~/.opencode directories).

REPO_URL="${BOYCOTT_CLAUDE_REPO_URL:-https://github.com/kongeskog/boycott-claude.git}"
INSTALL_DIR="${BOYCOTT_CLAUDE_HOME:-${HOME}/.local/share/boycott-claude}"

echo "Installing boycott-claude into ${INSTALL_DIR}..."

if ! command -v git >/dev/null 2>&1; then
  echo "ERROR: git is required. Install git and re-run." >&2
  exit 1
fi

mkdir -p "$(dirname "${INSTALL_DIR}")"
if [[ -d "${INSTALL_DIR}/.git" ]]; then
  echo "[repo] Updating existing checkout in ${INSTALL_DIR}..."
  git -C "${INSTALL_DIR}" pull --ff-only origin main || true
else
  echo "[repo] Cloning ${REPO_URL}..."
  git clone --depth 1 "${REPO_URL}" "${INSTALL_DIR}"
fi

echo "[cli]  Installing boycott-claude CLI..."
if command -v uv >/dev/null 2>&1; then
  uv tool install -e "${INSTALL_DIR}" --force
elif command -v pipx >/dev/null 2>&1; then
  pipx install -e "${INSTALL_DIR}" --force
elif command -v python3 >/dev/null 2>&1; then
  python3 -m pip install --user -e "${INSTALL_DIR}"
else
  echo "WARNING: Neither uv, pipx, nor python3 was found; skipped CLI install." >&2
  echo "         Install uv (https://docs.astral.sh/uv/) then run: uv tool install -e ${INSTALL_DIR}" >&2
fi

echo "[skill] Installing universal Agent Skill (.agents-first)..."
bash "${INSTALL_DIR}/scripts/install-skill.sh"

echo ""
echo "boycott-claude is installed."
echo "  Skill (canonical): ~/.agents/skills/boycott-claude"
echo "  Repository:        ${INSTALL_DIR}"
echo ""
echo "Try it now:"
echo "  boycott-claude audit . --score-missing --max-live 10"
echo "  boycott-claude score owner/repo"
