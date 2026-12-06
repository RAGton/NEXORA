#!/usr/bin/env python3
"""
Episode recall API examples for Hindsight.
Run: python examples/api/nexora_episodes.py
"""
import os

from hindsight_client import Hindsight

HINDSIGHT_URL = os.getenv("HINDSIGHT_API_URL", "http://localhost:8888")

# =============================================================================
# Setup (not shown in docs)
# =============================================================================
client = Hindsight(base_url=HINDSIGHT_URL)

# Seed an incident: the facts share a subject and happened close in time, which
# is what makes them one episode.
client.retain(
    bank_id="my-bank",
    content=(
        "The Proxmox backup job failed with a checksum error. "
        "We inspected the Proxmox logs and found the backup disk was full. "
        "We moved the backup target to a second NAS and turned on ZFS snapshots."
    ),
)

# =============================================================================
# Doc Examples
# =============================================================================

# [docs:nexora-episodes-basic]
response = client.recall_episodes(
    bank_id="my-bank",
    query="What was the problem with the Proxmox backups and how did we solve it?",
)

for episode in response.episodes:
    print(episode.title, episode.started_at, "->", episode.ended_at)
    for event in episode.events:
        print(f"  {event.occurred_start}  {event.text}  [{event.memory_id}]")

# response.episodes is a list of episode objects, each with:
# - episode_id:        the episode's id
# - bank_id:           the bank the episode belongs to
# - title:             the title recorded with the episode
# - goal:              the session goal the episode was grouped under
# - summary:           the summary stored with the episode (accumulated from its
#                      facts — not an LLM-written narrative)
# - started_at:        ISO datetime the episode's span starts at
# - ended_at:          ISO datetime the episode's span ends at
# - entities:          the subjects the episode's events mention
# - events:            the events, oldest first, each with a memory_id, the
#                      fact's text, its timestamps and its provenance
# - decisions:         the subset of events classified as decisions
# - outcomes:          the subset of events classified as state changes
# - provenance:        the episode's provenance summary
# - confidence:        the mean provenance confidence of its events
# - retrieval_score:   how well it matched the query
# - matched_memory_ids: the facts the query matched directly
# - event_count:       how many events the episode carries in this response
# - events_truncated:  whether max_events_per_episode cut the episode short
# [/docs:nexora-episodes-basic]


# [docs:nexora-episodes-options]
response = client.recall_episodes(
    bank_id="my-bank",
    query="What was the problem with the Proxmox backups and how did we solve it?",
    limit=3,
    max_events_per_episode=10,
    trace=True,
)

print(response.candidate_count, "episodes were candidates")
print(response.total_events, "events came back")
# [/docs:nexora-episodes-options]
