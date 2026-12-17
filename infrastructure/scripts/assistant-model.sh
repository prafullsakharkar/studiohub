#!/usr/bin/env bash
#
# Copies one model from an Ollama store on this server into the assistant's volume. Nothing is downloaded: the
# assistant's model server has no way out, so this is how it gets its model (docs/assistant/INSTALL.md).
#
#   infrastructure/scripts/assistant-model.sh /usr/share/ollama/.ollama/models [MODEL] [VOLUME]
#
# The store is only read. Every file is checked against the digest it is named by. It can be run again.
set -euo pipefail
from="${1:?the folder Ollama keeps its models in, such as /usr/share/ollama/.ollama/models}"
model="${2:-qwen3.8:27b}"
volume="${3:-vfx-platform_assistant_models}"
cd "$(dirname "$0")/../compose"
image="$(sed -n 's/^ *image: \(ollama\/ollama.*\)$/\1/p' compose.prod.yml)"

# The labels make the volume Compose's own; without them it warns about a volume it did not create.
docker volume create --label com.docker.compose.project="${volume%%_*}" \
    --label com.docker.compose.volume="${volume#*_}" "$volume" > /dev/null

docker run --rm --network none --entrypoint bash -e MODEL="$model" \
    --mount "type=bind,source=$from,target=/from,readonly" -v "$volume:/models" "$image" -euo pipefail -c '
    library=manifests/registry.ollama.ai/library
    MODEL="${MODEL,,}" name="${MODEL%:*}" tag="${MODEL##*:}"
    # Ollama takes Qwen3.8:27B and qwen3.8:27b for the same model; the folder has the spelling it was pulled under, the copy has small letters.
    manifest="$(find "/from/$library" -type f -ipath "*/library/$name/$tag" | head -1)"
    [ -n "$manifest" ] || { echo "there is no $MODEL in this store" >&2; exit 1; }
    mkdir -p /models/blobs "/models/$library/$name"
    for digest in $(grep -o "sha256:[0-9a-f]\{64\}" "$manifest" | sort -u); do
        file="sha256-${digest#sha256:}"
        if ! echo "${digest#sha256:}  /models/blobs/$file" | sha256sum --check --status 2>/dev/null; then
            cp "/from/blobs/$file" "/models/blobs/$file"
            echo "${digest#sha256:}  /models/blobs/$file" | sha256sum --check --quiet
        fi
    done
    cp "$manifest" "/models/$library/$name/$tag"
    chmod -R a+rX /models
    echo "copied $MODEL: $(du -sh /models | cut -f1) in the volume"
'
