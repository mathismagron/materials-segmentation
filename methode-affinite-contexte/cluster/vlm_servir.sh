#!/bin/bash
# Sert un modèle de vision et langage ouvert à `labo.vlm demander` et à `chaine_G6.env` (E255). Essayé sur une L40S de 48 Go avec vLLM 0.36.0, 86 Go de mémoire vive.
#   bash cluster/vlm_servir.sh qwen4|qwen38|inkling|qwen3vl8 <dossier du modèle>
# Environnement à part, avec un Python géré par uv (celui du système manque souvent d'en-têtes) : uv venv --managed-python --python 3.12 vl_env && VIRTUAL_ENV=vl_env uv pip install vllm
# Dépôts : Qwen/Qwen4-35B-A3B-FP8 (60 Go sur disque), Qwen/Qwen3.8-27B-FP8 (31 Go), thinkingmachines/Inkling-2-Mini (20 Go)
set -eu; m=$1; d=$2; shift 2; commun=(--served-model-name qwen --port 8011 --host 127.0.0.1)
case $m in
  qwen4) exec vllm serve "$d" "${commun[@]}" --trust-remote-code --reasoning-parser qwen4 --max-model-len 65536 --max-num-seqs 24 --max-num-batched-tokens 16384 --disable-flashinfer-autotune --enable-prefix-caching --kv-cache-dtype nvfp4 --attention-config.indexer_kv_dtype fp8 --limit-mm-per-prompt '{"image":16}' "$@";;
  qwen38) exec vllm serve "$d" "${commun[@]}" --reasoning-parser qwen3 --max-model-len 48000 --max-num-seqs 10 --max-num-batched-tokens 8192 --gpu-memory-utilization 0.94 --kv-cache-dtype fp8 --prefix-cache-retention-interval None --speculative-config '{"method":"mtp","num_speculative_tokens":3}' --limit-mm-per-prompt '{"image":16,"video":0}' "$@";;
  inkling) exec vllm serve "$d" "${commun[@]}" --reasoning-parser inkling --max-model-len 44000 --max-num-seqs 12 --max-num-batched-tokens 3072 --gpu-memory-utilization 0.92 --limit-mm-per-prompt '{"image":16}' "$@";;  # plus d'images par lot ne laisse plus assez de mémoire
  qwen3vl8) exec vllm serve "$d" --served-model-name base --port 8011 --host 127.0.0.1 --max-model-len 40000 --max-num-seqs 64 --max-num-batched-tokens 16384 --gpu-memory-utilization 0.9 --enable-prefix-caching --limit-mm-per-prompt '{"image":16,"video":0}' ${ADAPTEUR:+--enable-lora --max-lora-rank 16 --lora-modules appris=$ADAPTEUR} "$@";;  # E256. ADAPTEUR : sortie de labo.vlm_apprendre apprendre
  *) echo "modèle inconnu : $m"; exit 1;;
esac
