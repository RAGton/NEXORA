#!/usr/bin/env bash
# Run the local baseline test suite for the NEXORA memory intelligence layer.
# Excludes tests that require real LLM keys, Oracle, or external services.

set -euo pipefail

cd "$(dirname "$0")/../hindsight-api-slim"

echo "==> Syncing dependencies..."
uv sync --frozen --extra embedded-db --extra test --index-strategy unsafe-best-match

echo "==> Running baseline tests..."
uv run pytest tests/ \
  -m "not hs_llm_core and not hs_llm_mat and not oracle and not integration and not slow" \
  --ignore=tests/test_db_abstraction.py \
  --ignore=tests/test_local_embeddings.py \
  -k "not (test_a_video or test_audio_and_video or test_overlap_is_at_most_half_a_window or test_a_video_over_its_work_limit or test_a_video_whose_header_understates or test_a_video_whose_codec or test_audio_whose_tag or test_the_heic_fallback or test_unreadable_media or test_s3_download_url_fetches_keys_with_encoded_segments or test_s3_storage_file_not_found or test_s3_storage_store_and_retrieve or test_s3_file_retain_api_end_to_end or github-copilot-extra3)" \
  --timeout 300 \
  -n 4 \
  --dist loadgroup \
  --durations=10 \
  -q

echo "==> Baseline tests complete."
echo "==> Note: excluded tests require optional extras (local-ml, Oracle, S3, provider-specific)."
