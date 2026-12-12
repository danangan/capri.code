#!/usr/bin/env bash
# Model-checks the task run lifecycle (model/RunLifecycle.tla) with TLC.
#
#   check.sh                 every case below; exits 1 if any result is unexpected
#   check.sh --trace NAME    the code's counterexample for one property, in full
#
# Each case is: switches | property | expected result. The switches pick a variant of
# the code: none is the code as it is, others break a step on purpose (it must fail)
# or apply a fix (the finding must go away).
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
VERSION=1.7.4
SHA256=936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88
JAR="${TLA2TOOLS_JAR:-$HOME/.cache/capri-formal/tla2tools-$VERSION.jar}"

CASES=(
  # The code: each property is a known finding (see SKILL.md)
  "|OwnedTasksExist|finding"
  "|RequestNotLost|finding"
  "|UnfinishedRunsHaveAnOwner|finding"
  # Fixes, which make the findings go away
  "fix_atomic_start|OwnedTasksExist|pass"
  "fix_atomic_start|RequestNotLost|pass"
  "fix_cancel_ends_waiting|UnfinishedRunsHaveAnOwner|pass"
  # Broken variants of the fixed code, which each property must catch. While the
  # findings stand, these and the fixes above are what catch a new break.
  "fix_atomic_start,delete_ignores_runs|OwnedTasksExist|fail"
  "fix_cancel_ends_waiting,recover_keeps_running|UnfinishedRunsHaveAnOwner|fail"
)

if [ ! -f "$JAR" ]; then
  mkdir -p "$(dirname "$JAR")"
  echo "Downloading TLA+ tools $VERSION to $JAR" >&2
  curl -fsSL -o "$JAR" "https://github.com/tlaplus/tlaplus/releases/download/v$VERSION/tla2tools.jar"
fi
echo "$SHA256  $JAR" | shasum -a 256 -c - >/dev/null || { echo "$JAR doesn't match the pinned checksum" >&2; exit 2; }
command -v java >/dev/null || { echo "TLC needs Java 11 or later on the PATH" >&2; exit 2; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cp "$HERE/model/RunLifecycle.tla" "$WORK/"

# run_tlc SWITCHES PROPERTY: prints TLC's output
run_tlc() {
  local switches="" s parts=()
  [ -n "$1" ] && IFS=',' read -ra parts <<< "$1"
  # ${parts[@]+...}: macOS's bash 3.2 treats an empty array as unset under set -u
  for s in ${parts[@]+"${parts[@]}"}; do
    [ -n "$s" ] && switches="${switches:+$switches, }\"$s\""
  done
  cat > "$WORK/case.cfg" <<EOF
SPECIFICATION Spec
CONSTANTS
  OneTime = {o}
  Scheduled = {s}
  Limits = {1, 2}
  MaxInterruptions = 2
  MaxStarts = 2
  Switches = {$switches}
INVARIANT $2
CHECK_DEADLOCK FALSE
EOF
  (cd "$WORK" && java -XX:+UseParallelGC -cp "$JAR" tlc2.TLC -workers 1 -cleanup \
    -metadir "$WORK/states" -config case.cfg RunLifecycle.tla 2>&1) || true
}

if [ "${1:-}" = "--trace" ]; then
  run_tlc "" "${2:?property name}"
  exit 0
fi

unexpected=0
for entry in "${CASES[@]}"; do
  IFS='|' read -r switches property expected <<< "$entry"
  output="$(run_tlc "$switches" "$property")"
  if grep -q "Invariant $property is violated" <<< "$output"; then
    actual=fail
  elif grep -q "No error has been found" <<< "$output"; then
    actual=pass
  else
    echo "ERROR    ${switches:-code} $property: TLC didn't finish" >&2
    echo "$output" | tail -20 >&2
    exit 2
  fi
  states="$(grep -oE '[0-9]+ distinct states found' <<< "$output" | tail -1 || true)"
  want="$expected"; [ "$expected" = finding ] && want=fail
  if [ "$actual" = "$want" ]; then
    printf 'ok       %-50s %-27s %-8s %s\n' "${switches:-code}" "$property" "$expected" "$states"
  else
    printf 'UNEXPECTED %-48s %-27s got %s, expected %s\n' "${switches:-code}" "$property" "$actual" "$expected"
    unexpected=1
  fi
done
exit $unexpected
