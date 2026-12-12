#!/usr/bin/env bash
set -euo pipefail

# Universal Agent Skill installer:
# Keeps ~/.agents/skills/boycott-claude as the canonical symlink and optionally
# links detected agent skill directories so the skill works everywhere.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SKILL_SRC="${REPO_ROOT}/.agents/skills/boycott-claude"
SKILL_NAME="boycott-claude"

LINK_ALL=false
if [[ "${1:-}" == "--all" ]]; then
  LINK_ALL=true
fi

if [[ ! -f "${SKILL_SRC}/SKILL.md" ]]; then
  echo "ERROR: Expected SKILL.md at ${SKILL_SRC}/SKILL.md" >&2
  exit 1
fi

# 1. Canonical open-standard home: ~/.agents/skills/
mkdir -p "${HOME}/.agents/skills"
ln -sfn "${SKILL_SRC}" "${HOME}/.agents/skills/${SKILL_NAME}"
echo "[canonical] ~/.agents/skills/${SKILL_NAME} -> ${SKILL_SRC}"

# 2. Compatibility relative symlinks for other installed agent directories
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

echo "Done. Universal skill '${SKILL_NAME}' is ready."
