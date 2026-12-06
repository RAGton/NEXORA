#!/usr/bin/env node
/**
 * Episode recall API examples for Hindsight (Node.js)
 * Run: node examples/api/nexora_episodes.mjs
 */
import { HindsightClient } from '@vectorize-io/hindsight-client';

const HINDSIGHT_URL = process.env.HINDSIGHT_API_URL || 'http://localhost:8888';

// =============================================================================
// Setup (not shown in docs)
// =============================================================================
const client = new HindsightClient({ baseUrl: HINDSIGHT_URL });

// Seed an incident: the facts share a subject and happened close in time, which
// is what makes them one episode.
await client.retain(
  'my-bank',
  'The Proxmox backup job failed with a checksum error. ' +
    'We inspected the Proxmox logs and found the backup disk was full. ' +
    'We moved the backup target to a second NAS and turned on ZFS snapshots.'
);

// =============================================================================
// Doc Examples
// =============================================================================

// [docs:nexora-episodes-basic]
const response = await client.recallEpisodes(
  'my-bank',
  'What was the problem with the Proxmox backups and how did we solve it?'
);

for (const episode of response.episodes) {
  console.log(episode.title, episode.started_at, '->', episode.ended_at);
  for (const event of episode.events) {
    console.log(`  ${event.occurred_start}  ${event.text}  [${event.memory_id}]`);
  }
}

// response.episodes is an array of episode objects, each with:
// - episode_id:        the episode's id
// - bank_id:           the bank the episode belongs to
// - title:             the title recorded with the episode
// - goal:              the session goal the episode was grouped under
// - summary:           the summary stored with the episode (accumulated from its
//                      facts — not an LLM-written narrative)
// - started_at:        ISO datetime the episode's span starts at
// - ended_at:          ISO datetime the episode's span ends at
// - entities:          the subjects the episode's events mention
// - events:            the events, oldest first, each with a memory_id, the
//                      fact's text, its timestamps and its provenance
// - decisions:         the subset of events classified as decisions
// - outcomes:          the subset of events classified as state changes
// - provenance:        the episode's provenance summary
// - confidence:        the mean provenance confidence of its events
// - retrieval_score:   how well it matched the query
// - matched_memory_ids: the facts the query matched directly
// - event_count:       how many events the episode carries in this response
// - events_truncated:  whether max_events_per_episode cut the episode short
// [/docs:nexora-episodes-basic]

// [docs:nexora-episodes-options]
const detailed = await client.recallEpisodes(
  'my-bank',
  'What was the problem with the Proxmox backups and how did we solve it?',
  {
    limit: 3,
    maxEventsPerEpisode: 10,
    trace: true,
  }
);

console.log(detailed.candidate_count, 'episodes were candidates');
console.log(detailed.total_events, 'events came back');
// [/docs:nexora-episodes-options]

// =============================================================================
// Cleanup (not shown in docs)
// =============================================================================
await fetch(`${HINDSIGHT_URL}/v1/default/banks/my-bank`, { method: 'DELETE' });

console.log('nexora_episodes.mjs: All examples passed');
