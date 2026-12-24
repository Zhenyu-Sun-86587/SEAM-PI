#!/usr/bin/env bash
# SEAM owns the workflow. Pi runs the model-backed phases only.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd -P)"
PI_DIR="$REPO_ROOT/src/workflow/pi"

usage() {
  cat <<'USAGE'
Usage: bash src/workflow/run_operator.sh OPERATOR_TASK_DIR KERNELBENCH_ROOT --target-soc SOC [options]
  --workflow kernelbench|controlled   Select the workflow (default: kernelbench)
  --controlled-budget PATH     JSON file with whole-task limits for Controlled
  --controlled-kb PATH         Fixed Ascend C SQLite index (missing index uses cards)
  --operator-output-dir DIR    New task output directory
  --operator-constraints PATH  API policy (default: docs/operator_constraints.example.json)
  --run-id ID                  Unique task ID
  --provider NAME              Pi provider name (default: local-qwen)
  --model NAME                 Model ID (default: qwen3.8-27b)
  --base-url URL               OpenAI-compatible API (default: http://127.0.0.1:8002/v1)
  --api-key-env NAME           Environment variable containing the API key (default: LOCAL_QWEN_KEY)
  --python PATH                Python with SEAM + NPU dependencies
  --phase-timeout SECONDS      Default phase budget (default: 7200)
  --device N|auto              Pin a card or lease one from SEAM_NPU_POOL for evaluation
  --max-iter N                 Accepted for compatibility; the YAML defines the repair limit
  --keep-workspace             Workspace is always retained
USAGE
}
fail() { echo "$*" >&2; exit 2; }
if [[ ${1:-} == -h || ${1:-} == --help ]]; then usage; exit 0; fi
if (( $# < 2 )); then usage >&2; exit 2; fi
TASK_DIR="$(realpath -e -- "$1")"
KERNELBENCH_ROOT="$(realpath -e -- "$2")"
shift 2
TARGET_SOC='' OUTPUT_DIR='' RUN_ID='' WORKFLOW=kernelbench
POLICY_PATH="$REPO_ROOT/docs/operator_constraints.example.json"
SEAM_PROVIDER="${SEAM_PROVIDER:-local-qwen}"
SEAM_MODEL="${SEAM_MODEL:-qwen3.8-27b}"
SEAM_BASE_URL="${SEAM_BASE_URL:-http://127.0.0.1:8002/v1}"
SEAM_API_KEY_ENV="${SEAM_API_KEY_ENV:-LOCAL_QWEN_KEY}"
PYTHON_BIN="${SEAM_PYTHON:-$(command -v python3)}"
PHASE_TIMEOUT="${SEAM_PHASE_TIMEOUT:-7200}"
DEVICE="${SEAM_ASCEND_DEVICE:-}"
while (( $# )); do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --keep-workspace) shift; continue ;;
  esac
  [[ -n ${2:-} ]] || fail "$1 requires a value"
  case "$1" in
    --workflow) WORKFLOW="$2" ;;
    --controlled-budget) SEAM_CONTROLLED_BUDGET="$(realpath -e -- "$2")"; export SEAM_CONTROLLED_BUDGET ;;
    --controlled-kb) SEAM_CONTROLLED_KB="$(realpath -m -- "$2")"; export SEAM_CONTROLLED_KB ;;
    --target-soc) TARGET_SOC="$2" ;;
    --operator-output-dir) OUTPUT_DIR="$2" ;;
    --operator-constraints) POLICY_PATH="$(realpath -e -- "$2")" ;;
    --run-id) RUN_ID="$2" ;;
    --provider) SEAM_PROVIDER="$2" ;;
    --model) SEAM_MODEL="$2" ;;
    --base-url) SEAM_BASE_URL="$2" ;;
    --api-key-env) SEAM_API_KEY_ENV="$2" ;;
    --python) PYTHON_BIN="$2" ;;
    --phase-timeout) PHASE_TIMEOUT="$2" ;;
    --device) DEVICE="$2" ;;
    --max-iter) [[ $2 =~ ^[1-9][0-9]*$ ]] || fail 'Invalid --max-iter' ;;
    *) fail "Unknown option: $1" ;;
  esac
  shift 2
done
[[ -n $TARGET_SOC ]] || fail '--target-soc is required'
[[ $WORKFLOW == kernelbench || $WORKFLOW == controlled ]] || fail 'Invalid --workflow'
[[ $PHASE_TIMEOUT =~ ^[1-9][0-9]*$ ]] || fail 'Invalid phase timeout'
[[ -z $DEVICE || $DEVICE == auto || $DEVICE =~ ^[0-9]+$ ]] || fail 'Invalid --device (expected N or auto)'
[[ $SEAM_API_KEY_ENV =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || fail 'Invalid API key variable name'
[[ -f $TASK_DIR/definition.json && -f $TASK_DIR/workload.jsonl ]] || fail 'Task requires definition.json and workload.jsonl'
[[ -f $KERNELBENCH_ROOT/pyproject.toml ]] || fail 'KernelBench root must contain pyproject.toml'
[[ -f $POLICY_PATH ]] || fail "API policy not found: $POLICY_PATH"
[[ -x $PYTHON_BIN ]] || fail "Python not executable: $PYTHON_BIN"
[[ $PYTHON_BIN == /* ]] || PYTHON_BIN="$PWD/$PYTHON_BIN"
command -v node >/dev/null || fail 'Install Node.js >=22.19.0'
if [[ $WORKFLOW == kernelbench ]]; then
  command -v bwrap >/dev/null || fail 'Install bubblewrap to isolate workflow bash tools'
fi
[[ -f $PI_DIR/dist/operator.js ]] || fail "Build Pi in $PI_DIR first: npm ci --ignore-scripts && npm run build"

TASK_NAME="$(basename "$TASK_DIR")"
LEVEL=unknown
if [[ $TASK_DIR =~ /(level[1-4])/ ]]; then LEVEL="${BASH_REMATCH[1]}"; fi
RUN_ID="${RUN_ID:-${TASK_NAME,,}-$(date '+%Y%m%d-%H%M%S')}"
[[ $RUN_ID =~ ^[a-zA-Z0-9_-]{1,100}$ ]] || fail 'Invalid run ID'
OUTPUT_DIR="${OUTPUT_DIR:-${SEAM_OPERATOR_OUTPUT_ROOT:-/opt/data/npu_kernelbench_runs/pi}/$TASK_NAME/$(date '+%Y%m%d_%H%M%S')}"
mkdir -p -- "$OUTPUT_DIR"
OUTPUT_DIR="$(realpath -e -- "$OUTPUT_DIR")"
WORKSPACE="$OUTPUT_DIR/workspace"
[[ ! -e $OUTPUT_DIR/run-root/$RUN_ID && ! -L $WORKSPACE ]] || fail 'Choose a fresh output directory'
mkdir -- "$WORKSPACE" || fail 'Refusing to overwrite an existing workspace'
if [[ $WORKFLOW == controlled ]]; then
  for name in definition.json workload.jsonl config.json; do
    [[ ! -L $TASK_DIR/$name ]] || fail "Linked task input: $name"
    if [[ -f $TASK_DIR/$name ]]; then cp -- "$TASK_DIR/$name" "$WORKSPACE/"; fi
  done
else
  cp -a -- "$TASK_DIR/." "$WORKSPACE/"
  # Only SEAM may publish the solution for this run.
  rm -f -- "$WORKSPACE/solution.json"
fi
AGENT_TMP="$(mktemp -d "${SEAM_AGENT_TMPDIR:-${TMPDIR:-/tmp}}/seam-XXXXXXXX")"
export TMPDIR="$AGENT_TMP" TMP="$AGENT_TMP" TEMP="$AGENT_TMP" SEAM_OPERATOR_SHORT_TMP_ROOT="$AGENT_TMP/seam-kb"
export SEAM_PYTHON="$PYTHON_BIN"
export SEAM_PROVIDER SEAM_MODEL SEAM_BASE_URL SEAM_API_KEY_ENV
if [[ -n $DEVICE ]]; then
  export SEAM_ASCEND_DEVICE="$DEVICE"
  if [[ $DEVICE != auto ]]; then export ASCEND_RT_VISIBLE_DEVICES="$DEVICE"; fi
fi
export NO_PROXY="${NO_PROXY:+$NO_PROXY,}${no_proxy:+$no_proxy,}127.0.0.1,localhost,::1"; export no_proxy="$NO_PROXY"
if [[ -z ${!SEAM_API_KEY_ENV:-} && $SEAM_BASE_URL =~ ^https?://(localhost|127\.0\.0\.1)(:|/|$) ]]; then export "$SEAM_API_KEY_ENV=EMPTY"; fi
printf 'Runtime: Pi\nOperator: %s (%s)\nModel: %s/%s\nWorkspace: %s\nState: %s/run-root/%s/state.json\n' \
  "$TASK_NAME" "$LEVEL" "$SEAM_PROVIDER" "$SEAM_MODEL" "$WORKSPACE" "$OUTPUT_DIR" "$RUN_ID"
node "$PI_DIR/dist/operator.js" "$RUN_ID" "$WORKSPACE" "$OUTPUT_DIR" "$KERNELBENCH_ROOT" \
  "$TARGET_SOC" "$LEVEL" "$POLICY_PATH" "$PYTHON_BIN" "$PHASE_TIMEOUT" "$WORKFLOW" &
child=$!
trap 'kill -TERM "$child" 2>/dev/null || true; wait "$child" || true; exit 130' INT TERM
if wait "$child"; then
  rm -rf -- "$AGENT_TMP"
else
  rc=$?
  echo "Temporary files kept for diagnosis: $AGENT_TMP" >&2
  exit "$rc"
fi
