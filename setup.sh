#!/usr/bin/env bash
# Asks which models to use and writes the answers to .env, the one settings
# file. Run it again any time: your current values are the defaults.
set -euo pipefail
cd "$(dirname "$0")"

fail() { echo "Error: $1" >&2; exit 1; }

command -v docker >/dev/null || fail "Docker is required: https://docs.docker.com/get-docker/"
docker compose version >/dev/null 2>&1 || fail "Docker Compose v2 is required (docker compose)."
[[ -t 0 ]] || fail "setup.sh asks questions. Without a terminal, copy .env.example to .env and edit it."

[[ -f .env ]] || cp .env.example .env
chmod 600 .env  # it holds keys

get() { sed -n "s/^$1=//p" .env | tail -n1; }

set_var() {
  local key="$1" value="$2" line found=false tmp
  tmp="$(mktemp .env.XXXXXX)"
  while IFS= read -r line || [[ -n "${line}" ]]; do
    if [[ "${line}" == "${key}="* ]]; then
      printf '%s=%s\n' "${key}" "${value}"; found=true
    else
      printf '%s\n' "${line}"
    fi
  done < .env > "${tmp}"
  [[ "${found}" == true ]] || printf '%s=%s\n' "${key}" "${value}" >> "${tmp}"
  mv "${tmp}" .env
}

# ask VAR "Question" [default]: the current value wins over the default.
ask() {
  local current reply
  current="$(get "$1")"; current="${current:-${3:-}}"
  read -r -p "$2${current:+ [${current}]}: " reply
  set_var "$1" "${reply:-${current}}"
}

ask_secret() {
  local current reply
  current="$(get "$1")"
  read -r -s -p "$2${current:+ [keep the current one]}: " reply; echo
  set_var "$1" "${reply:-${current}}"
}

# A container's "localhost" is the container, not this machine.
fix_localhost() {
  local value
  value="$(get "$1")"
  set_var "$1" "$(sed -E 's#//(localhost|127\.0\.0\.1)([:/]|$)#//host.docker.internal\2#' <<< "${value}")"
}

yes_no() { local reply; read -r -p "$1 [y/N]: " reply; [[ "${reply}" =~ ^[Yy] ]]; }

echo "Where does the chat model run?"
echo "  1) Ollama, on this machine"
echo "  2) OpenRouter"
echo "  3) Another OpenAI-compatible server"
read -r -p "Choose 1, 2 or 3 (Enter keeps the current settings): " where
case "${where}" in
  1) set_var LLM_BASE_URL "http://host.docker.internal:11434/v1"; set_var LLM_API_KEY "" ;;
  2) set_var LLM_BASE_URL "https://openrouter.ai/api/v1"; ask_secret LLM_API_KEY "OpenRouter key" ;;
  3) ask LLM_BASE_URL "Address, ending in /v1"; fix_localhost LLM_BASE_URL
     ask_secret LLM_API_KEY "Key (blank if it needs none)" ;;
  "") [[ -n "$(get LLM_BASE_URL)" ]] || fail "No settings to keep yet: choose 1, 2 or 3." ;;
  *) fail "Choose 1, 2 or 3." ;;
esac

echo
ask LLM_MODEL "Chat model (it must support tool calling)"
[[ -n "$(get LLM_MODEL)" ]] || fail "A chat model is required."
ask EMBEDDING_MODEL "Embedding model, on the same server"
[[ -n "$(get EMBEDDING_MODEL)" ]] || fail "An embedding model is required."
echo "Optional: a small, quick model that sorts questions before the chat model."
ask CLASSIFIER_MODEL "Classifier model (Enter to leave as it is)"

echo
if yes_no "Add web search (runs SearXNG here), for rulings the rules don't settle?"; then
  set_var COMPOSE_PROFILES search
  set_var SEARXNG_URL http://searxng:8080
  [[ -n "$(get SEARXNG_SECRET)" ]] || set_var SEARXNG_SECRET "$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')"
else
  set_var COMPOSE_PROFILES ""
  set_var SEARXNG_URL ""
fi

echo
echo "Saved to .env. Start the judge with:"
echo
echo "    docker compose up -d --build"
echo
echo "The first start downloads and indexes the rules, which takes a few minutes."
echo "Then ask it something: ./scripts/chat_cli.py, or http://localhost:$(p="$(get PORT)"; echo "${p:-8000}")"
if [[ "$(get LLM_BASE_URL)" == *host.docker.internal:11434* ]]; then
  echo
  echo "For Ollama: pull both models first, and see \"Ollama\" in README.md. It must"
  echo "accept connections from Docker and use a context of at least 16k tokens."
fi
