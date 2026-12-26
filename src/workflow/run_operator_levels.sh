#!/usr/bin/env bash
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
RUN_OPERATOR="$SCRIPT_DIR/run_operator.sh"
COUNT=5
TARGET_SOC=""
POLICY_PATH="$REPO_ROOT/docs/operator_constraints.example.json"
OUTPUT_ROOT=""
TASK_ROOT=""
LEVELS=""
WORKFLOW=kernelbench
PYTHON_BIN="${SEAM_PYTHON:-$(command -v python3)}"
operator_options=()

usage() {
    cat <<'USAGE'
Usage:
  bash src/workflow/run_operator_levels.sh <KERNELBENCH_ROOT> \
    --target-soc SOC [options]

Options:
  --task-root DIR             KernelBench task root (default: ROOT/data/kernel_generator)
  --levels LIST               Comma-separated levels, e.g. level1,level2 (default: all)
  --count N                   Tasks per level (default: 5)
  --output-root DIR           Batch output/report directory
  --workflow kernelbench|controlled   Workflow to launch (default: kernelbench)
  --controlled-budget PATH    Controlled limits for each separate task
  --controlled-kb PATH        Controlled SDK knowledge index
  --python PATH               Python for the evaluation environment
  --operator-constraints PATH JSON API policy
  --provider NAME             Pi provider name
  --model NAME                Model ID
  --base-url URL              OpenAI-compatible API
  --api-key-env NAME          Environment variable containing the API key
  --phase-timeout SECONDS     Default phase budget
  --device N|auto             Pin a card or lease one from SEAM_NPU_POOL for evaluation
  --help                      Show this help
USAGE
}

if [[ $# -eq 1 && ( "$1" == "-h" || "$1" == "--help" ) ]]; then usage; exit 0; fi
if [[ $# -lt 1 ]]; then usage >&2; exit 2; fi
KERNELBENCH_ROOT="$1"; shift
while [[ $# -gt 0 ]]; do
    case "$1" in
        --task-root) [[ $# -ge 2 ]] || { echo "--task-root requires a path" >&2; exit 2; }; TASK_ROOT="$2"; shift 2 ;;
        --levels) [[ $# -ge 2 ]] || { echo "--levels requires a list" >&2; exit 2; }; LEVELS="$2"; shift 2 ;;
        --count) [[ $# -ge 2 && "$2" =~ ^[1-9][0-9]*$ ]] || { echo "--count requires a positive integer" >&2; exit 2; }; COUNT="$2"; shift 2 ;;
        --output-root) [[ $# -ge 2 ]] || { echo "--output-root requires a path" >&2; exit 2; }; OUTPUT_ROOT="$2"; shift 2 ;;
        --target-soc) [[ $# -ge 2 ]] || { echo "--target-soc requires a value" >&2; exit 2; }; TARGET_SOC="$2"; shift 2 ;;
        --operator-constraints) [[ $# -ge 2 ]] || { echo "--operator-constraints requires a path" >&2; exit 2; }; POLICY_PATH="$2"; shift 2 ;;
        --workflow) [[ ${2:-} == kernelbench || ${2:-} == controlled ]] || { echo 'Invalid --workflow' >&2; exit 2; }; WORKFLOW=$2; shift 2 ;;
        --python|--controlled-budget|--controlled-kb|--provider|--model|--base-url|--api-key-env|--phase-timeout|--max-iter|--device)
            [[ -n ${2:-} ]] || { echo "$1 requires a value" >&2; exit 2; }
            if [[ $1 == --python ]]; then PYTHON_BIN=$2; fi
            operator_options+=("$1" "$2"); shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

[[ -n "$TARGET_SOC" ]] || { echo "--target-soc is required" >&2; exit 2; }
if [[ $WORKFLOW == controlled && ! -x "$PYTHON_BIN" ]]; then echo "Python not executable: $PYTHON_BIN" >&2; exit 2; fi
KERNELBENCH_ROOT="$(cd "$KERNELBENCH_ROOT" 2>/dev/null && pwd -P)" || { echo "KernelBench root not found" >&2; exit 2; }
[[ -f "$KERNELBENCH_ROOT/pyproject.toml" ]] || { echo "KernelBench root must contain pyproject.toml" >&2; exit 2; }
if [[ -z "$TASK_ROOT" ]]; then TASK_ROOT="$KERNELBENCH_ROOT/data/kernel_generator"; fi
TASK_ROOT="$(cd "$TASK_ROOT" 2>/dev/null && pwd -P)" || { echo "Task root not found" >&2; exit 2; }
[[ -f "$POLICY_PATH" ]] || { echo "API policy not found: $POLICY_PATH" >&2; exit 2; }
if [[ -z "$OUTPUT_ROOT" ]]; then OUTPUT_ROOT="$REPO_ROOT/operator_runs/batch_$(date '+%Y%m%d_%H%M%S')"; fi
mkdir -p "$OUTPUT_ROOT" || exit 2
OUTPUT_ROOT="$(cd "$OUTPUT_ROOT" && pwd -P)" || exit 2

level_dirs=()
if [[ -n "$LEVELS" ]]; then
    IFS=',' read -r -a requested_levels <<< "$LEVELS"
    for level in "${requested_levels[@]}"; do
        [[ "$level" == level* ]] || level="level$level"
        level_dir="$TASK_ROOT/$level"
        [[ -d "$level_dir" ]] || { echo "Level not found: $level_dir" >&2; exit 2; }
        level_dirs+=("$level_dir")
    done
else
    while IFS= read -r level_dir; do level_dirs+=("$level_dir"); done < <(find "$TASK_ROOT" -mindepth 1 -maxdepth 1 -type d -name 'level*' | sort)
fi
((${#level_dirs[@]} > 0)) || { echo "No level directories found under $TASK_ROOT" >&2; exit 2; }

report="$OUTPUT_ROOT/operator_batch_report.md"
if [[ $WORKFLOW == controlled ]]; then
    manifest="$OUTPUT_ROOT/operator_batch.jsonl"
    if [[ -e $report ]] || ! (set -C; : > "$manifest"); then
        echo "Choose a new batch output directory. Existing results are preserved." >&2
        exit 2
    fi
fi
{
    echo "# SEAM 算子批量迁移报告"
    echo
    echo "- KernelBench: \`$KERNELBENCH_ROOT\`"
    echo "- Task root: \`$TASK_ROOT\`"
    echo "- Target SoC: \`$TARGET_SOC\`"
    echo "- 每个 level: 前 $COUNT 个 task"
    echo "- Agent: Pi"
    echo
    if [[ $WORKFLOW == controlled ]]; then
        echo "| 题目 | 终态 | 原因 | 实报输出 / 预算扣费 / 缺用量请求数 | 编译次数 | 快测 | 全测 | 复验 | 日志 |"
        echo "|---|---|---|---:|---:|---|---|---|---|"
    else
        echo "| Level | Operator | Exit code | Log |"
        echo "|---|---|---:|---|"
    fi
} > "$report"

failed=0
total=0
for level_dir in "${level_dirs[@]}"; do
    while IFS= read -r task; do
        [[ -n "$task" ]] || continue
        operator="$(basename "$task")"
        task_output="$OUTPUT_ROOT/$(basename "$level_dir")/$operator"
        mkdir -p "$task_output" || exit 2
        run_options=()
        if [[ $WORKFLOW == controlled ]]; then
            task_output=$(mktemp -d "$task_output/trial-XXXXXXXX") || exit 2
            run_options=(--workflow controlled --run-id "${task_output##*/}")
            date -u +%s.%N > "$task_output/started" || exit 2
        fi
        total=$((total+1))
        log="$task_output/launcher.log"
        args=("$task" "$KERNELBENCH_ROOT" --target-soc "$TARGET_SOC" --operator-output-dir "$task_output" --operator-constraints "$POLICY_PATH" "${run_options[@]}" "${operator_options[@]}")
        echo "Running $(basename "$level_dir")/$operator"
        if bash "$RUN_OPERATOR" "${args[@]}" >"$log" 2>&1; then code=0; else code=$?; fi
        if [[ $WORKFLOW == controlled ]]; then
            date -u +%s.%N > "$task_output/ended" || exit 2
            printf "%s\n" "$code" > "$task_output/exitcode" || exit 2
            if "$PYTHON_BIN" "$SCRIPT_DIR/operator_batch.py" "$manifest" "$task_output" "$code" >> "$report"; then
                :
            else
                status=$?
                [[ $status == 1 ]] || exit 2
                failed=$((failed+1))
            fi
            if [[ $code == 130 || $code == 143 ]]; then exit "$code"; fi
            continue
        fi
        [[ "$code" -eq 0 ]] || failed=$((failed + 1))
        printf '| `%s` | `%s` | `%s` | `%s` |\n' "$(basename "$level_dir")" "$operator" "$code" "${log#$OUTPUT_ROOT/}" >> "$report"
    done < <(find "$level_dir" -mindepth 2 -maxdepth 2 -type f -name definition.json -print | sed 's#/definition.json$##' | sort | head -n "$COUNT")
done

{
    echo
    if [[ $WORKFLOW == controlled ]]; then
        echo "总计 $total 题，通过 $((total-failed)) 题，未交付 $failed 题。按题明细见 [JSONL](operator_batch.jsonl)。"
    else
        echo "- Total failed launchers: $failed"
    fi
    echo "- Detailed logs and KernelBench outputs are under: \`$OUTPUT_ROOT\`"
} >> "$report"
echo "Report: $report"
((total > 0)) || { echo "No task definitions found" >&2; exit 2; }
((failed == 0))
