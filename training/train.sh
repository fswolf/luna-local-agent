#!/usr/bin/env bash
# Train one of her patches overnight, by hand (docs/patches.md).
#
#   training/train.sh gesture        or  habit
#   training/train.sh style [name]  a writing style, from the text in agent/dataset/style/[name]/
#   training/train.sh corpus <name> keep training the model on any text in agent/dataset/corpus/<name>/
#                                   (code, docs, books: docs/corpus.md; CORPUS_* in train.env)
#   training/train.sh gesture --check   only check everything's in place (style [name] --check too)
#   training/train.sh gesture --dry-run a few steps on a small model (DRY_BASE): does it all work?
#
# 1. exports the approved examples (python3 -m training.export)
# 2. builds the trainer container once (training/Containerfile: Unsloth, ROCm)
# 3. trains on the GPU (training/train.py) - Luna and llama-server off
# 4. turns the result into a GGUF patch in server/llama/patches/, with a .json
#    beside it saying which model it's for
# Then restart server/llama/start.sh: it loads the patches made for the model it
# starts, and leaves the rest out. Settings: training/train.env.
set -euo pipefail
cd "$(dirname "$(realpath "$0" 2>/dev/null || echo "$0")")/.." || exit 1
ROOT="$PWD"

KIND="${1:-}"
STYLE=""
CHECK=""
DRY=""
shift || true
if { [ "$KIND" = style ] || [ "$KIND" = corpus ]; } && [ -n "${1:-}" ] && [ "${1#--}" = "$1" ]; then STYLE="$1"; shift; fi
for arg in "$@"; do
    case "$arg" in
        --check) CHECK=1 ;;
        --dry-run) DRY=1 ;;
        *) echo "unknown: $arg" >&2; KIND=bad ;;
    esac
done
case "$KIND" in
    gesture|habit|style) ;;
    corpus) [ -n "$STYLE" ] || { echo "training/train.sh corpus <name>: the folder in agent/dataset/corpus/ to learn from" >&2; exit 2; } ;;
    *) echo "usage: training/train.sh gesture|habit [--check|--dry-run]   or   training/train.sh style [name] [--check|--dry-run]   or   training/train.sh corpus <name> [--check|--dry-run]" >&2; exit 2 ;;
esac
# it goes into the patch's file name, and start.sh splits its PATCHES list on spaces
if [ -n "$STYLE" ] && ! [[ "$STYLE" =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$ ]]; then
    echo "$KIND name: a folder in agent/dataset/$KIND/, letters, numbers, - and _ (novels, my-code)" >&2; exit 2
fi
TAG="$KIND${STYLE:+-$STYLE}"        # style-novels: the export's files and the patch's name

# shellcheck disable=SC1091
source training/train.env
# settings added since a train.env was copied somewhere: their defaults, so an
# older train.env (with your BASE in it) keeps working as it is
METHOD="${METHOD:-auto}" BETA="${BETA:-0.1}"
DRY_BASE="${DRY_BASE:-Qwen/Qwen2.5-0.5B-Instruct}" DRY_STEPS="${DRY_STEPS:-4}"
CORPUS_MODE="${CORPUS_MODE:-lora}" CORPUS_RANK="${CORPUS_RANK:-128}" CORPUS_EPOCHS="${CORPUS_EPOCHS:-1}"
CORPUS_LR="${CORPUS_LR:-5e-5}" CORPUS_BLOCK="${CORPUS_BLOCK:-4096}" CORPUS_EMBED="${CORPUS_EMBED:-0}"
CORPUS_OUTTYPE="${CORPUS_OUTTYPE:-q8_0}"
MODE=lora
if [ "$KIND" = corpus ]; then
    # a corpus has settings of its own: bigger, longer blocks, a lower learning rate (docs/corpus.md)
    MODE="$CORPUS_MODE" RANK="$CORPUS_RANK" EPOCHS="$CORPUS_EPOCHS" LR="$CORPUS_LR" MAX_LEN="$CORPUS_BLOCK"
    case "$MODE" in lora|merge|full) ;; *) echo "CORPUS_MODE in training/train.env: lora, merge or full (not $MODE)" >&2; exit 2 ;; esac
fi
if [ -n "$DRY" ]; then
    BASE="$DRY_BASE"                # hers isn't needed to see it all works
    FOR_MODEL="${FOR_MODEL:-dry-run}"
fi

fail() { echo "$*" >&2; exit 1; }
# with --check, a missing piece is listed and the check goes on
problems=()
lack() { if [ -n "$CHECK" ]; then problems+=("$*"); else fail "$*"; fi; }

# Luna's own Python (the export reads her settings), as start.sh finds it
PY=python3
for py in "$(python3 -c 'import json;print(json.load(open("install.json")).get("venv_python",""))' 2>/dev/null)" \
          "${VIRTUAL_ENV:-}/bin/python" ~/luna-ai-venv/bin/python ~/ai-voice-venv/bin/python ./ai-voice-venv/bin/python ./venv/bin/python ./.venv/bin/python; do
    if [ -n "$py" ] && [ -x "$py" ]; then PY="$py"; break; fi
done

# --- what it's for ---------------------------------------------------------
[ -n "$BASE" ] || lack "Set BASE in training/train.env: the safetensors version of the model Luna runs (a Hugging Face id or a folder)."
if [ -z "$FOR_MODEL" ]; then
    FOR_MODEL="$(cat server/llama/patches/.current_model 2>/dev/null || true)"
    [ -n "$FOR_MODEL" ] || lack "Don't know which GGUF this is for: start server/llama/start.sh once (it notes the model), or set FOR_MODEL."
fi
if [ "$MODE" = lora ]; then
    echo "patch: $TAG, for $FOR_MODEL"
else
    echo "corpus $STYLE: a new model ($MODE), from $FOR_MODEL"
fi
echo "  trained on: $BASE"
if [ "$MODE" = full ]; then
    echo "  full training: every weight, about 16 bytes of GPU memory a parameter (a 9B is about 150 GB)."
    echo "  On one card that only fits a small model; for a big one, run this on rented GPUs."
fi

# --- the GPU has to be free -------------------------------------------------
# server/llama/start.sh's ports (from its settings) and LM Studio's: anything still
# holding a model takes VRAM the training needs.
ports="$( (cat server/llama/server.env server/llama/server.local.env 2>/dev/null || true) | sed -n 's/^\(PORT\|EMBED_PORT\|RERANK_PORT\)=\([0-9]*\).*/\2/p' | sort -u)"
busy=()
for port in ${ports:-8080 8081 8082}; do
    if curl -fsS --max-time 1 "http://127.0.0.1:$port/health" >/dev/null 2>&1; then busy+=(":$port"); fi
done
if (curl -fsS --max-time 1 http://localhost:1234/api/v0/models 2>/dev/null || true) | grep -q '"state": *"loaded"'; then
    busy+=("LM Studio")
fi
if [ "${#busy[@]}" -gt 0 ] && [ -z "${FORCE:-}" ]; then
    lack "Still holding the GPU: ${busy[*]}. Stop server/llama/start.sh (and Luna, LM Studio) first, or FORCE=1 to try anyway."
fi
[ -e /dev/kfd ] || lack "No /dev/kfd: the ROCm driver isn't there (an AMD card on Linux is needed for this)."

# --- the container engine ---------------------------------------------------
if [ -z "$ENGINE" ]; then
    if command -v podman >/dev/null; then ENGINE=podman
    elif command -v docker >/dev/null; then ENGINE=docker
    else lack "Needs podman or docker to run the trainer in."; ENGINE=none; fi
fi
# the GPU's device files belong to the video and render groups; SELinux
# (Fedora) would otherwise refuse the container them. Your repo's own
# labels are left alone (no :z relabelling).
# By number, not name: docker looks a name up inside the container, which has
# no "render" group ("unable to find group render"), while the device files
# belong to this machine's numbers.
groups_arg=(--security-opt label=disable)
for g in video render; do
    # a machine without the group: nothing to add (with pipefail, getent's
    # "not found" or a bare && ended the script there, silently)
    gid="$(getent group "$g" 2>/dev/null | cut -d: -f3 || true)"
    if [ -n "$gid" ]; then groups_arg+=(--group-add "$gid"); fi
done
[ "$ENGINE" = podman ] && groups_arg=(--group-add keep-groups --security-opt label=disable)
# docker runs as root unless told: the patch and the run folder would end up
# root's. Podman (rootless) is you already.
# That user has no name inside the container, and anything asking for it
# (PyTorch picking its cache folder: "getpwuid(): uid not found: 1000") falls
# over, so it's given a name and a cache up front; Python reads USER first.
[ "$ENGINE" = docker ] && groups_arg+=(--user "$(id -u):$(id -g)" -e HOME=/tmp
                                        -e USER="$(id -un)" -e LOGNAME="$(id -un)"
                                        -e TORCHINDUCTOR_CACHE_DIR=/tmp/torchinductor)

# the base: a folder is mounted in, an id is downloaded into the HF cache
base_mount=() base_in="$BASE"
if [ -d "$BASE" ]; then
    base_mount=(-v "$(realpath "$BASE"):/base:ro")
    base_in=/base
fi
mkdir -p "$HOME/.cache/huggingface" server/llama/patches
# server/llama is often a link to the model server's folder (~/luna/llama), and a
# link pointing outside /work leads nowhere in the container: mount its real
# folder at /llama instead.
LLAMA="$(realpath server/llama)"

# --- the examples -----------------------------------------------------------
if [ "$KIND" = style ]; then
    "$PY" -m training.export style ${STYLE:+"$STYLE"} || lack "No text to learn a style from: put .txt files in agent/dataset/style/${STYLE:+$STYLE/}"
elif [ "$KIND" = corpus ]; then
    "$PY" -m training.export corpus "$STYLE" || lack "Nothing to learn from: put text, code or .epub files in agent/dataset/corpus/$STYLE/"
else
    "$PY" -m training.export "$KIND" || lack "No approved $KIND examples to train on yet."
fi
TRAIN="agent/dataset/export/$TAG-train.jsonl"
TEST="agent/dataset/export/$TAG-test.jsonl"
N="$(grep -c . "$TRAIN" 2>/dev/null || true)"
# how it learns: KTO when there are thumbs down to learn from (lines labelled false)
BAD="$(grep -c '"label": false' "$TRAIN" 2>/dev/null || true)"
case "$METHOD" in
    auto) if [ "$KIND" != style ] && [ "$KIND" != corpus ] && [ "${BAD:-0}" -gt 0 ] && [ "$((N - BAD))" -gt 0 ]; then METHOD=kto; else METHOD=sft; fi ;;
    kto) { [ "$KIND" = style ] || [ "$KIND" = corpus ]; } && lack "METHOD=kto: $KIND learns text, not good and bad replies - use sft." ;;
    sft) ;;
    *) lack "METHOD in training/train.env: auto, kto or sft (not $METHOD)." ;;
esac

if [ -n "$CHECK" ]; then
    if [ "$KIND" = corpus ]; then
        echo "check: $N sections to train on, $(grep -c . "$TEST" 2>/dev/null || echo 0) held back to score it"
    else
        echo "check: $N examples to train on ($BAD of them replies not to give), method $METHOD"
    fi
    echo "  engine $ENGINE, image $IMAGE: $($ENGINE image inspect "$IMAGE" >/dev/null 2>&1 && echo built || echo 'not built yet (the first run builds it)')"
    echo "  base: $([ -d "$BASE" ] && echo "folder $BASE" || echo "Hugging Face $BASE (downloaded on the first run)")"
    echo "  converter: $([ -f server/llama/llama.cpp/convert_lora_to_gguf.py ] && echo server/llama/llama.cpp || echo 'fetched on the first run')"
    if [ "$KIND" = corpus ]; then
        echo "  corpus: mode $MODE, $( [ "$MODE" = full ] || echo "rank $RANK, ")$EPOCHS passes, learning rate $LR, blocks of $MAX_LEN tokens$( [ "$CORPUS_EMBED" = 1 ] && echo ', embeddings too')"
        [ "$MODE" = lora ] || echo "  makes a model: a GGUF ($CORPUS_OUTTYPE) in $( [ -d server/llama/models ] && echo server/llama/models || echo "the run's folder")"
    fi
    if [ "${#problems[@]}" -gt 0 ]; then
        printf 'not ready:\n'; printf '  %s\n' "${problems[@]}"; exit 1
    fi
    echo "ready."
    exit 0
fi

# --- build the trainer once -------------------------------------------------
if ! $ENGINE image inspect "$IMAGE" >/dev/null 2>&1; then
    echo "building the trainer image ($IMAGE, PyTorch $ROCM) - once, takes a while..."
    $ENGINE build --build-arg "ROCM=$ROCM" -t "$IMAGE" -f training/Containerfile training
fi

slug() { echo "$1" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9\n' '-' | sed 's/--*/-/g; s/^-//; s/-$//' | cut -c1-40; }
NAME="$TAG-$(slug "$FOR_MODEL")-$(date +%Y-%m-%d)-n$N"
[ "$MODE" = lora ] || NAME="$TAG-$MODE-$(slug "$FOR_MODEL")-$(date +%Y-%m-%d)"
[ -e "server/llama/patches/$NAME.gguf" ] && NAME="$NAME-$(date +%H%M)"      # a second run the same day keeps the first
[ -n "$DRY" ] && NAME="dry-$TAG-$(date +%Y-%m-%d-%H%M%S)"                   # never mistaken for a patch
RUN="agent/dataset/runs/$NAME"
mkdir -p "$RUN"

tty_arg=()
[ -t 0 ] && tty_arg=(-it)          # left to run overnight (nohup), there's no terminal
# PyTorch's compiler (Unsloth compiles each layer for speed) got the attention
# step's memory layout wrong on ROCm: "AssertionError: expected size 4==4, stride
# 1038336==256 ... _scaled_dot_product_flash_attention_backward", on the first
# step. Off by default: slower, and right. COMPILE=1 in train.env to try it.
COMPILE="${COMPILE:-0}"
compile_arg=()
[ "$COMPILE" = 1 ] || compile_arg=(-e TORCHDYNAMO_DISABLE=1 -e UNSLOTH_COMPILE_DISABLE=1)

run() {
    $ENGINE run --rm "${tty_arg[@]}" --device /dev/kfd --device /dev/dri "${groups_arg[@]}" \
        --security-opt seccomp=unconfined --ipc=host \
        -v "$ROOT:/work" -v "$LLAMA:/llama" -v "$HOME/.cache/huggingface:/hf" -e HF_HOME=/hf "${base_mount[@]}" \
        -w "/work/$RUN" "${compile_arg[@]}" \
        ${HSA_OVERRIDE_GFX_VERSION:+-e HSA_OVERRIDE_GFX_VERSION="$HSA_OVERRIDE_GFX_VERSION"} \
        "$IMAGE" "$@"
}

# --- train ------------------------------------------------------------------
# A finished run with no GGUF yet (the conversion failed): convert it again
# without training it again. Same day, same examples, same name.
done_file="$RUN/adapter_model.safetensors"
[ "$MODE" = lora ] || done_file="$RUN/merged/config.json"          # a merge that failed partway trains again
if [ -f "$RUN/luna-patch.json" ] && [ -f "$done_file" ]; then
    echo "$RUN is already trained: converting it again"
else
    if [ "$KIND" = corpus ]; then
        echo "training $NAME on $N sections ($MODE, $EPOCHS passes)..."
    else
        echo "training $NAME on $N examples (rank $RANK, $EPOCHS passes, $METHOD)..."
    fi
    corpus_args=()
    [ "$KIND" = corpus ] && corpus_args=(--test "/work/$TEST" --mode "$MODE" --embed "$CORPUS_EMBED")
    run python3 /work/training/train.py --kind "$KIND" --base "$base_in" --train "/work/$TRAIN" \
        --out "/work/$RUN" --rank "$RANK" --epochs "$EPOCHS" --lr "$LR" --max-len "$MAX_LEN" --load-4bit "$LOAD_4BIT" \
        --method "$METHOD" --beta "$BETA" ${DRY:+--max-steps "$DRY_STEPS"} "${corpus_args[@]}"
fi

if [ -n "$DRY" ]; then
    echo
    echo "Dry run done: $DRY_STEPS steps of $METHOD on $DRY_BASE worked (in $RUN). Nothing was converted or"
    echo "put in server/llama/patches. The real run: training/train.sh $TAG"
    exit 0
fi

# --- into a GGUF patch ------------------------------------------------------
# llama.cpp's own converter: the copy server/llama/install.sh built from, or a
# fresh one fetched into agent/dataset/ just for this.
CONV=/llama/llama.cpp
if [ ! -f server/llama/llama.cpp/convert_lora_to_gguf.py ]; then
    CONV=/work/agent/dataset/llama.cpp
    [ -f agent/dataset/llama.cpp/convert_lora_to_gguf.py ] || git clone --depth 1 https://github.com/ggml-org/llama.cpp agent/dataset/llama.cpp
fi
if [ "$MODE" != lora ]; then
    # a model of its own: the whole thing into one GGUF, beside the models start.sh picks from
    OUT_DIR=/work/$RUN
    [ -d server/llama/models ] && OUT_DIR=/llama/models
    run env PYTHONPATH="$CONV/gguf-py" python3 "$CONV/convert_hf_to_gguf.py" \
        --outtype "$CORPUS_OUTTYPE" --outfile "$OUT_DIR/$NAME.gguf" "/work/$RUN/merged"
    shown="$( [ "$OUT_DIR" = /llama/models ] && echo server/llama/models || echo "$RUN")/$NAME.gguf"
    echo
    echo "Done: $shown"
    echo "It's a model of its own now. To run it, set MODEL= in server/llama/server.env to that file"
    echo "and restart server/llama/start.sh. Patches made for $FOR_MODEL won't load with it (start.sh"
    echo "says so): train them again with FOR_MODEL=$NAME, on the merged folder ($RUN/merged) as BASE."
    echo "How well it learned: \"before\" and \"after\" in $RUN/luna-patch.json (perplexity, lower is better)."
    exit 0
fi
base_arg=(--base "$base_in")
[ -d "$BASE" ] || base_arg=(--base-model-id "$BASE")
run env PYTHONPATH="$CONV/gguf-py" python3 "$CONV/convert_lora_to_gguf.py" \
    "${base_arg[@]}" --outtype f16 --outfile "/llama/patches/$NAME.gguf" "/work/$RUN"

"$PY" - "$RUN/luna-patch.json" "server/llama/patches/$NAME.json" "$FOR_MODEL" <<'PY'
import json, sys
meta = json.load(open(sys.argv[1]))
meta["for"] = sys.argv[3]
json.dump(meta, open(sys.argv[2], "w"), indent=1)
PY

echo
echo "Done: server/llama/patches/$NAME.gguf"
echo "Restart server/llama/start.sh to load it (PATCHES in server/llama/server.env), then try it:"
echo "  /patches             what's loaded"
echo "  /patches $TAG 0.5   half strength while you compare; 0 turns it off"
if [ "$KIND" = corpus ]; then
    echo "How well it learned: \"before\" and \"after\" in $RUN/luna-patch.json (perplexity on the held-back"
    echo "text, lower is better). A corpus adapter is knowledge, usually run at full strength."
fi
