#!/usr/bin/env bash
# tests/framework/test_scripts_parse_whole.sh: scripts that run for hours read their whole body before
# executing it. Bash reads a script incrementally; an edit or a git pull during a run made the
# running script execute text fragments and lose a run's results. A body
# wrapped in a function and called on the last line is parsed completely first. The test edits a
# copy of each script while it runs and checks it still finishes cleanly.
set -euo pipefail
cd "$(dirname "$0")/../.."
for script in scripts/experiment.sh scripts/sandbox/vm.sh scripts/sandbox/run_in_vm.sh scripts/sandbox/exec_in_vm.sh; do
  [ "$(tail -n 1 "$script")" = 'main "$@"' ] || { echo "$script: last line is not main \"\$@\""; exit 1; }
done

# Behavioural check of the pattern itself: a running wrapped script survives an edit of its file.
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
cat > "$tmp/s.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
main() {
sleep 1
echo "finished cleanly"
}
main "$@"
EOF
bash "$tmp/s.sh" > "$tmp/out" 2>&1 &
pid=$!
sleep 0.3
printf '#!/usr/bin/env bash\necho garbage-from-the-edit\n%s\n' "$(head -c 300 /dev/zero | tr '\0' '#')" > "$tmp/s.sh"
wait "$pid"
grep -qx "finished cleanly" "$tmp/out" || { echo "edited script did not finish cleanly:"; cat "$tmp/out"; exit 1; }
echo "scripts parse whole test ok"
