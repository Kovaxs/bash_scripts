#!/usr/bin/env bash
# Run all tests (or a single tool's tests: ./test.sh wt, ./test.sh setup).
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
verbose=()
targets=()

for arg in "$@"; do
  case "$arg" in
    -v|--verbose) verbose+=(-v) ;;
    -h|--help)
      printf 'Usage: ./test.sh [-v] [tool|setup ...]\n'
      exit 0
      ;;
    *) targets+=("$arg") ;;
  esac
done

run_dir() {
  local dir=$1
  printf '==> %s\n' "${dir#"$repo_root/"}"
  python3 -m unittest discover -s "$dir" -p 'test_*.py' "${verbose[@]}"
}

if [[ ${#targets[@]} -eq 0 ]]; then
  run_dir "$repo_root/tests"
  while IFS= read -r test_dir; do
    [[ -n $test_dir ]] || continue
    run_dir "$test_dir"
  done < <(find "$repo_root/tools" -mindepth 2 -maxdepth 2 -type d -name tests | sort)
  exit 0
fi

for target in "${targets[@]}"; do
  if [[ $target == setup ]]; then
    run_dir "$repo_root/tests"
  elif [[ -d "$repo_root/tools/$target/tests" ]]; then
    run_dir "$repo_root/tools/$target/tests"
  else
    printf 'test.sh: unknown test target: %s\n' "$target" >&2
    exit 2
  fi
done
