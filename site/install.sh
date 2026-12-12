#!/usr/bin/env bash
set -euo pipefail

# boycott-claude universal Agent Skill installer
# Usage:
#   curl -fsSL https://kongeskog.github.io/boycott-claude/install.sh | bash
#
# Installs the lightweight boycott-claude dependency-guidance skill directly into
# ~/.agents/skills/boycott-claude (plus relative compatibility symlinks for any
# detected ~/.codex, ~/.claude, or ~/.opencode directories). No git clone or Python
# required.
#
# Optional flags:
#   --all       Create compatibility symlinks for ~/.codex, ~/.claude, and ~/.opencode even if not yet present
#   --with-cli  Also clone the repository and install the optional boycott-claude Python CLI

SKILL_NAME="boycott-claude"
SKILL_DIR="${HOME}/.agents/skills/${SKILL_NAME}"
PRIMARY_BASE="${BOYCOTT_CLAUDE_SKILL_BASE:-https://kongeskog.github.io/boycott-claude/skill}"
FALLBACK_BASE="https://raw.githubusercontent.com/kongeskog/boycott-claude/main/.agents/skills/boycott-claude"

LINK_ALL=false
WITH_CLI=false
for arg in "$@"; do
  case "${arg}" in
    --all) LINK_ALL=true ;;
    --with-cli) WITH_CLI=true ;;
  esac
done

fetch_file() {
  local rel_path="$1"
  local dest="$2"
  mkdir -p "$(dirname "${dest}")"
  if curl -fsSL "${PRIMARY_BASE}/${rel_path}" -o "${dest}" 2>/dev/null; then
    return 0
  fi
  curl -fsSL "${FALLBACK_BASE}/${rel_path}" -o "${dest}"
}

if ! command -v curl >/dev/null 2>&1; then
  echo "ERROR: curl is required. Install curl and re-run." >&2
  exit 1
fi

echo "Installing ${SKILL_NAME} Agent Skill into ${SKILL_DIR}..."

# Replace any legacy symlink pointing at a local clone with a clean standalone skill directory
if [[ -L "${SKILL_DIR}" ]]; then
  rm -f "${SKILL_DIR}"
fi

mkdir -p "${SKILL_DIR}/references"
fetch_file "SKILL.md" "${SKILL_DIR}/SKILL.md"
fetch_file "references/scoring-rubric.md" "${SKILL_DIR}/references/scoring-rubric.md"
rm -f "${SKILL_DIR}/references/workflows.md"
echo "[canonical] ${SKILL_DIR}"

link_compat() {
  local base_dir="$1"
  local label="$2"
  if [[ "${LINK_ALL}" == "true" || -d "${base_dir}" ]]; then
    mkdir -p "${base_dir}/skills"
    ln -sfn "../../.agents/skills/${SKILL_NAME}" "${base_dir}/skills/${SKILL_NAME}"
    echo "[compat]    ${label}/skills/${SKILL_NAME} -> ../../.agents/skills/${SKILL_NAME}"
  fi
}

link_compat "${HOME}/.codex" "~/.codex"
link_compat "${HOME}/.claude" "~/.claude"
link_compat "${HOME}/.opencode" "~/.opencode"

if [[ "${WITH_CLI}" == "true" ]]; then
  REPO_URL="${BOYCOTT_CLAUDE_REPO_URL:-https://github.com/kongeskog/boycott-claude.git}"
  INSTALL_DIR="${BOYCOTT_CLAUDE_HOME:-${HOME}/.local/share/boycott-claude}"
  if ! command -v git >/dev/null 2>&1; then
    echo "ERROR: git is required for --with-cli." >&2
    exit 1
  fi
  mkdir -p "$(dirname "${INSTALL_DIR}")"
  if [[ -d "${INSTALL_DIR}/.git" ]]; then
    git -C "${INSTALL_DIR}" pull --ff-only origin main || true
  else
    git clone --depth 1 "${REPO_URL}" "${INSTALL_DIR}"
  fi
  if command -v uv >/dev/null 2>&1; then
    uv tool install -e "${INSTALL_DIR}" --force
  elif command -v pipx >/dev/null 2>&1; then
    pipx install -e "${INSTALL_DIR}" --force
  elif command -v python3 >/dev/null 2>&1; then
    python3 -m pip install --user -e "${INSTALL_DIR}"
  else
    echo "WARNING: Neither uv, pipx, nor python3 found; skipped CLI install." >&2
  fi
fi

echo ""
echo "boycott-claude skill is installed."
echo "  Canonical path: ${SKILL_DIR}/SKILL.md"
echo "  Your coding agent will now consult this skill when adding or choosing dependencies."
