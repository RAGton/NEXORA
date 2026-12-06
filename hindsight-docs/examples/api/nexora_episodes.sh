#!/bin/bash
# Episode recall API examples (curl)
# Run: bash examples/api/nexora_episodes.sh

set -e

HINDSIGHT_URL="${HINDSIGHT_API_URL:-http://localhost:8888}"

# =============================================================================
# Setup (not shown in docs)
# =============================================================================
# Seed an incident: the facts share a subject and happened close in time, which
# is what makes them one episode.
curl -s -X POST "$HINDSIGHT_URL/v1/default/banks/my-bank/memories" \
  -H "Content-Type: application/json" \
  -d '{"items": [{"content": "The Proxmox backup job failed with a checksum error. We inspected the Proxmox logs and found the backup disk was full. We moved the backup target to a second NAS and turned on ZFS snapshots."}]}' \
  > /dev/null

# =============================================================================
# Doc Examples
# =============================================================================

# [docs:nexora-episodes-basic]
curl -s -X POST "$HINDSIGHT_URL/v1/default/banks/my-bank/aura/recall/episodes" \
  -H "Content-Type: application/json" \
  -d '{"query": "What was the problem with the Proxmox backups and how did we solve it?"}'
# [/docs:nexora-episodes-basic]

# [docs:nexora-episodes-options]
curl -s -X POST "$HINDSIGHT_URL/v1/default/banks/my-bank/aura/recall/episodes" \
  -H "Content-Type: application/json" \
  -d '{"query": "What was the problem with the Proxmox backups and how did we solve it?", "limit": 3, "max_events_per_episode": 10, "trace": true}'
# [/docs:nexora-episodes-options]

# =============================================================================
# Checks (not shown in docs): the calls above must have worked, not just answered
# =============================================================================
curl -sf -X POST "$HINDSIGHT_URL/v1/default/banks/my-bank/aura/recall/episodes" \
  -H "Content-Type: application/json" \
  -d '{"query": "What was the problem with the Proxmox backups and how did we solve it?"}' \
  | grep -q '"episodes"'

# =============================================================================
# Cleanup (not shown in docs)
# =============================================================================
curl -s -X DELETE "$HINDSIGHT_URL/v1/default/banks/my-bank" > /dev/null

echo "nexora_episodes.sh: All examples passed"
