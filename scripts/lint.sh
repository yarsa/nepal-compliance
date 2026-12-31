#!/usr/bin/env bash
# Run the Frappe Linter workflow (.github/workflows/semgrep-rules.yml) on this computer.
#   scripts/lint.sh           check your files, including uncommitted ones
#   scripts/lint.sh <commit>  check one commit
# Exits 1 when a check fails, 2 when the tools could not be set up.
set -uo pipefail

root=$(git rev-parse --show-toplevel) || exit 2
cd "$root" || exit 2
# inside a hook, git sets variables that would point the commands below at this repo
unset $(git rev-parse --local-env-vars)
cache="${XDG_CACHE_HOME:-$HOME/.cache}/nepal-compliance-lint"
bin="$cache/venv/bin"
rules="$cache/frappe-semgrep-rules"
workflow=.github/workflows/semgrep-rules.yml
typos=$(sed -n 's/.*crate-ci\/typos@v\([0-9.]*\).*/\1/p' "$workflow")
work=$(mktemp -d) || exit 2
trap 'rm -rf "$work"' EXIT

# CI always installs the newest semgrep, so look for updates once a day
today="$(date +%F) typos $typos"
if [ "$(cat "$cache/checked" 2>/dev/null)" != "$today" ]; then
  echo "Updating the lint tools..."
  mkdir -p "$cache"
  [ -x "$bin/python" ] || python3 -m venv "$cache/venv"
  if "$bin/python" -m pip install -q --disable-pip-version-check --upgrade semgrep "typos==$typos"; then
    echo "$today" > "$cache/checked"
  else
    echo "Could not update the tools, using the ones already installed." >&2
  fi
fi

if [ -d "$rules" ]; then
  git -C "$rules" pull -q --depth 1 --rebase || echo "Could not update the rules, using the last copy." >&2
else
  git clone -q --depth 1 https://github.com/frappe/semgrep-rules.git "$rules"
fi
if [ ! -x "$bin/semgrep" ] || [ ! -x "$bin/typos" ] || [ ! -d "$rules/rules" ]; then
  echo "Could not set up the linter. Check your internet connection and try again." >&2
  exit 2
fi

if [ $# -gt 0 ]; then
  commit=$(git rev-parse --verify "$1^{commit}") || exit 2
else
  # a temporary commit of every file, made without touching the real index or branch
  export GIT_INDEX_FILE="$work/index"
  git read-tree HEAD && git add -A || exit 2
  commit=$(git commit-tree "$(git write-tree)" -p HEAD -m lint) || exit 2
  unset GIT_INDEX_FILE
fi

# a clean checkout with the rules inside, as in CI
objects=$(cd "$(git rev-parse --git-path objects)" && pwd) || exit 2
git init -q --object-format="$(git rev-parse --show-object-format)" "$work/repo" || exit 2
# borrow this repo's objects; git clone would leave them out when the repo is shallow
echo "$objects" > "$work/repo/.git/objects/info/alternates"
[ -f "$objects/../shallow" ] && cp "$objects/../shallow" "$work/repo/.git/shallow"
cd "$work/repo" || exit 2
git -c advice.detachedHead=false checkout -q "$commit" || exit 2

failed=0
echo "Spell Check with Typos"
"$bin/typos" . || failed=1

cp -R "$rules" frappe-semgrep-rules
echo "Frappe Linter"
SEMGREP_SEND_METRICS=off SEMGREP_SETTINGS_FILE="$work/settings.yml" PATH="$bin:$PATH" \
  semgrep ci --config ./frappe-semgrep-rules/rules > "$work/semgrep.txt" 2>&1
code=$?
if [ $code -ne 0 ]; then
  cat "$work/semgrep.txt"
  failed=1
fi

[ $failed -eq 0 ] && echo "All checks passed." || echo "Fix the problems above before pushing." >&2
exit $failed
