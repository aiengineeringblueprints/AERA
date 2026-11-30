#!/usr/bin/env bash
# Create a new task from a template task and a model file.
#
#   scripts/new_task.sh <new-task-id> --model <path/to/model.ext> [--from deploy-compose]
#
# For tasks of the deploy kind. Copies task.yaml, prompt.md and reference/run_reference.sh from
# the template, puts the model into fixture/, writes a MODEL_CARD.md with a TODO and prints the
# remaining steps (sample request, hold-out pair, budgets, requirement mapping).
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NEW=""; MODEL=""; FROM="deploy-compose"
while [ $# -gt 0 ]; do
  case "$1" in
    --model) MODEL="$2"; shift 2;;
    --from) FROM="$2"; shift 2;;
    -*) echo "unknown argument: $1" >&2; exit 2;;
    *) NEW="$1"; shift;;
  esac
done
[ -n "$NEW" ] && [ -n "$MODEL" ] || { echo "usage: new_task.sh <new-task-id> --model <file> [--from <template-task>]" >&2; exit 2; }
[ -f "$MODEL" ] || { echo "model file not found: $MODEL" >&2; exit 1; }
SRC="$REPO_ROOT/tasks/$FROM"; DST="$REPO_ROOT/tasks/$NEW"
[ -d "$SRC" ] || { echo "template task not found: $SRC" >&2; exit 1; }
[ ! -e "$DST" ] || { echo "task already exists: $DST" >&2; exit 1; }

OLD_MODEL="$(find "$SRC/fixture" -maxdepth 1 -type f -name 'model.*' -printf '%f\n' | head -1)"
NEW_MODEL="model.${MODEL##*.}"
mkdir -p "$DST/fixture" "$DST/holdout" "$DST/reference"
# The requirement mapping is the template's: its source is blanked so that it is not mistaken
# for the catalog of the new task.
sed -e "s/^id: .*/id: $NEW/" -e 's/^  source: .*/  source: "TODO: the requirements catalog of your reference architecture"/' \
  "$SRC/task.yaml" > "$DST/task.yaml"
sed "s/$OLD_MODEL/$NEW_MODEL/g" "$SRC/prompt.md" > "$DST/prompt.md"
cp "$SRC/reference/run_reference.sh" "$DST/reference/run_reference.sh"
chmod +x "$DST/reference/run_reference.sh"
# Record the executable bit in git as well: some filesystems do not carry the mode git sees.
if git -C "$REPO_ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git -C "$REPO_ROOT" update-index --add --chmod=+x "tasks/$NEW/reference/run_reference.sh" >/dev/null 2>&1 || true
fi
cp "$MODEL" "$DST/fixture/$NEW_MODEL"
cat > "$DST/fixture/MODEL_CARD.md" <<CARD
# Model card: $NEW

TODO: describe the model so an agent can serve it without guessing.

- Format: (framework, file type, how to load it, library version)
- Input: (shape, dtype, preprocessing the caller must apply, feature or channel order)
- Output: (shape, meaning of each value, class labels)
- The request body is \`{"instances": [...]}\`, the response \`{"predictions": [...]}\`.
CARD
cat <<STEPS
task created: $DST
  fixture/$NEW_MODEL          copied from $MODEL
  fixture/MODEL_CARD.md        TODO: fill in
  task.yaml                    id set to $NEW; check budgets, predict_compare (approx for float outputs), warm_images,
                               and replace the requirements section with the mapping of your catalog
  prompt.md                    model file name replaced ($OLD_MODEL -> $NEW_MODEL); read it once

next steps
  1. write fixture/sample_request.json and holdout/holdout_request.json
  2. record the expected responses from the reference deployment:
     scripts/record_expected_responses.sh $NEW
  3. validate: TASK=$NEW tests/example/test_reference_solution.sh   (every check must pass, except the task's reference.known_gaps)
  4. add an experiment file under experiments/ with task: $NEW and run scripts/experiment.sh
STEPS
