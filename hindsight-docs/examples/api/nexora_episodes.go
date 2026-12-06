package main

import (
	"context"
	"fmt"
	"net/http"
	"os"

	hindsight "github.com/vectorize-io/hindsight/hindsight-clients/go"
)

func main() {
	apiURL := os.Getenv("HINDSIGHT_API_URL")
	if apiURL == "" {
		apiURL = "http://localhost:8888"
	}

	cfg := hindsight.NewConfiguration()
	cfg.Servers = hindsight.ServerConfigurations{{URL: apiURL}}
	client := hindsight.NewAPIClient(cfg)
	ctx := context.Background()

	// =============================================================================
	// Setup (not shown in docs)
	// =============================================================================
	client.MemoryAPI.RetainMemories(ctx, "my-bank").
		RetainRequest(hindsight.RetainRequest{
			Items: []hindsight.MemoryItem{{Content: hindsight.TextContent(
				"The Proxmox backup job failed with a checksum error. " +
					"We inspected the Proxmox logs and found the backup disk was full. " +
					"We moved the backup target to a second NAS and turned on ZFS snapshots.",
			)}},
		}).Execute()

	// =============================================================================
	// Doc Examples
	// =============================================================================

	// [docs:nexora-episodes-basic]
	response, _, _ := client.MemoryAPI.AuraRecallEpisodes(ctx, "my-bank").
		AuraEpisodeRecallRequest(hindsight.AuraEpisodeRecallRequest{
			Query: "What was the problem with the Proxmox backups and how did we solve it?",
		}).Execute()

	for _, episode := range response.GetEpisodes() {
		fmt.Println(episode.GetTitle(), episode.GetStartedAt(), "->", episode.GetEndedAt())
		for _, event := range episode.GetEvents() {
			fmt.Printf("  %s  %s  [%s]\n", event.GetOccurredStart(), event.GetText(), event.GetMemoryId())
		}
	}

	// response.Episodes is a slice of AuraEpisodeResponse, each with:
	// - EpisodeId:        the episode's id
	// - BankId:           the bank the episode belongs to
	// - Title:            the title recorded with the episode
	// - Goal:             the session goal the episode was grouped under
	// - Summary:          the summary stored with the episode (accumulated from
	//                     its facts — not an LLM-written narrative)
	// - StartedAt:        ISO datetime the episode's span starts at
	// - EndedAt:          ISO datetime the episode's span ends at
	// - Entities:         the subjects the episode's events mention
	// - Events:           the events, oldest first, each with a MemoryId, the
	//                     fact's text, its timestamps and its provenance
	// - Decisions:        the subset of events classified as decisions
	// - Outcomes:         the subset of events classified as state changes
	// - Provenance:       the episode's provenance summary
	// - Confidence:       the mean provenance confidence of its events
	// - RetrievalScore:   how well it matched the query
	// - MatchedMemoryIds: the facts the query matched directly
	// - EventCount:       how many events the episode carries in this response
	// - EventsTruncated:  whether MaxEventsPerEpisode cut the episode short
	// [/docs:nexora-episodes-basic]

	// [docs:nexora-episodes-options]
	limit := int32(3)
	maxEvents := int32(10)
	trace := true
	detailed, _, _ := client.MemoryAPI.AuraRecallEpisodes(ctx, "my-bank").
		AuraEpisodeRecallRequest(hindsight.AuraEpisodeRecallRequest{
			Query:               "What was the problem with the Proxmox backups and how did we solve it?",
			Limit:               &limit,
			MaxEventsPerEpisode: &maxEvents,
			Trace:               &trace,
		}).Execute()

	fmt.Println(detailed.GetCandidateCount(), "episodes were candidates")
	fmt.Println(detailed.GetTotalEvents(), "events came back")
	// [/docs:nexora-episodes-options]

	// =============================================================================
	// Cleanup (not shown in docs)
	// =============================================================================
	req, _ := http.NewRequest("DELETE", fmt.Sprintf("%s/v1/default/banks/my-bank", apiURL), nil)
	http.DefaultClient.Do(req)

	fmt.Println("nexora_episodes.go: All examples passed")
}
