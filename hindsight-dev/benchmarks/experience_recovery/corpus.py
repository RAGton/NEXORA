"""The corpus: incidents, the things an episode is supposed to recover.

An incident is a sequence of facts that shared an entity and happened close
together — the thing a user means when they ask "what happened with X, and how
did we fix it?". Each incident here is authored, not generated, so the ground
truth is exact: which facts belong to it, and in what order they happened.

The incidents deliberately share vocabulary with each other ("restarted the
service", "the disk was full", "we rolled it back"), so that a retrieval that
matches on surface words alone cannot win. The entity is what tells them apart,
which is the same signal the episode grouping uses.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Incident:
    """One episode: a subject, its events in time, and the question about it."""

    key: str
    entity: str
    events: tuple[tuple[str, str], ...]
    """The events, in order: the fact text and when it happened."""

    query: str
    """The question a user would ask about this incident."""

    @property
    def texts(self) -> tuple[str, ...]:
        """The event texts, in order."""
        return tuple(text for text, _ in self.events)

    @property
    def start(self) -> str:
        """When the incident started."""
        return self.events[0][1]

    @property
    def end(self) -> str:
        """When the incident ended."""
        return self.events[-1][1]


INCIDENTS: tuple[Incident, ...] = (
    Incident(
        key="proxmox-backup",
        entity="Proxmox",
        events=(
            ("The Proxmox backup job failed with a checksum error.", "2026-03-02T09:00:00Z"),
            ("We inspected the Proxmox logs and found the backup disk was full.", "2026-03-02T09:20:00Z"),
            ("We decided to move the Proxmox backups to a larger volume.", "2026-03-02T09:45:00Z"),
            ("We moved the backup target to a second NAS and turned on ZFS snapshots.", "2026-03-02T10:10:00Z"),
        ),
        query="What was the problem with the Proxmox backups and how did we solve it?",
    ),
    Incident(
        key="postgres-replication",
        entity="PostgreSQL",
        events=(
            ("The PostgreSQL standby stopped applying WAL from the primary.", "2026-03-03T11:00:00Z"),
            ("We checked the PostgreSQL replication slots and one was inactive.", "2026-03-03T11:25:00Z"),
            ("We decided to rebuild the PostgreSQL standby from a fresh base backup.", "2026-03-03T11:50:00Z"),
            ("The replica came back online and the queue drained.", "2026-03-03T12:30:00Z"),
        ),
        query="Why did the PostgreSQL replication break and what did we do about it?",
    ),
    Incident(
        key="kafka-lag",
        entity="Kafka",
        events=(
            ("The Kafka consumer group fell behind with growing lag.", "2026-03-04T08:00:00Z"),
            ("We scaled the Kafka consumers and the lag kept growing.", "2026-03-04T08:30:00Z"),
            ("We found a slow downstream sink blocking the Kafka partition.", "2026-03-04T09:15:00Z"),
            ("We batched the writes and the queue drained.", "2026-03-04T09:50:00Z"),
        ),
        query="What caused the Kafka consumer lag and how did we bring it down?",
    ),
    Incident(
        key="redis-eviction",
        entity="Redis",
        events=(
            ("The Redis cache started evicting keys under load.", "2026-03-05T14:00:00Z"),
            ("We found the Redis instance was running without enough memory.", "2026-03-05T14:20:00Z"),
            ("We decided to raise the Redis memory limit and add a larger node.", "2026-03-05T14:45:00Z"),
            ("The eviction rate fell back to zero.", "2026-03-05T15:20:00Z"),
        ),
        query="Why was Redis evicting keys and what did we change?",
    ),
    Incident(
        key="nginx-cert",
        entity="Nginx",
        events=(
            ("The Nginx load balancer started rejecting requests with a 502.", "2026-03-06T16:00:00Z"),
            ("We checked the Nginx error log and the upstream certificate had expired.", "2026-03-06T16:15:00Z"),
            ("We renewed the certificate and reloaded Nginx.", "2026-03-06T16:40:00Z"),
            ("The error rate fell back to zero.", "2026-03-06T17:00:00Z"),
        ),
        query="What made Nginx return 502s and how did we fix it?",
    ),
    Incident(
        key="docker-disk",
        entity="Docker",
        events=(
            ("Docker builds started failing with no space left on device.", "2026-03-07T10:00:00Z"),
            ("We found the Docker image cache had grown past the disk budget.", "2026-03-07T10:25:00Z"),
            ("We pruned the Docker images and moved the build cache to another volume.", "2026-03-07T10:55:00Z"),
            ("The pipelines finished on time again.", "2026-03-07T11:30:00Z"),
        ),
        query="Why did the Docker builds run out of space and how did we recover?",
    ),
    Incident(
        key="grafana-alert",
        entity="Grafana",
        events=(
            ("Grafana alerts fired every night for the same service.", "2026-03-08T19:00:00Z"),
            ("We found the Grafana dashboard was aggregating over the wrong window.", "2026-03-08T19:20:00Z"),
            ("We decided to fix the Grafana query and silence the noisy alert.", "2026-03-08T19:50:00Z"),
            ("The notifications stopped arriving.", "2026-03-08T20:30:00Z"),
        ),
        query="Why were the Grafana alerts noisy and what did we change?",
    ),
    Incident(
        key="s3-cost",
        entity="S3",
        events=(
            ("The monthly S3 bill jumped by a third without more data.", "2026-03-09T12:00:00Z"),
            ("We found old S3 log buckets were still receiving writes.", "2026-03-09T12:30:00Z"),
            ("We decided to expire the S3 log objects and archive the cold tier.", "2026-03-09T13:00:00Z"),
            ("The invoice went back to its usual size.", "2026-03-09T14:00:00Z"),
        ),
        query="Why did the S3 bill grow and what did we do to bring it down?",
    ),
    Incident(
        key="ci-flaky",
        entity="GitHub Actions",
        events=(
            ("The GitHub Actions pipeline failed intermittently on the same test.", "2026-03-10T07:00:00Z"),
            ("We found the test shared a database with another job.", "2026-03-10T07:30:00Z"),
            ("We decided to give the GitHub Actions job its own database.", "2026-03-10T08:00:00Z"),
            ("The runs went green and stayed green.", "2026-03-10T09:00:00Z"),
        ),
        query="What made the GitHub Actions pipeline flaky and how was it fixed?",
    ),
    Incident(
        key="elasticsearch-shard",
        entity="Elasticsearch",
        events=(
            ("Elasticsearch search latency climbed after the index grew.", "2026-03-11T15:00:00Z"),
            ("We found one Elasticsearch shard was much larger than the others.", "2026-03-11T15:25:00Z"),
            ("We decided to split the oversized Elasticsearch shard.", "2026-03-11T15:50:00Z"),
            ("The queries came back inside the latency budget.", "2026-03-11T16:40:00Z"),
        ),
        query="Why did Elasticsearch get slow and what did we do about it?",
    ),
    Incident(
        key="rabbitmq-backlog",
        entity="RabbitMQ",
        events=(
            ("The RabbitMQ queue stopped being consumed.", "2026-03-12T08:00:00Z"),
            ("We found a RabbitMQ consumer had been killed by the deploy.", "2026-03-12T08:25:00Z"),
            ("We decided to make the consumer restart itself when it dies.", "2026-03-12T08:55:00Z"),
            ("The backlog drained without anyone watching it.", "2026-03-12T09:40:00Z"),
        ),
        query="Why did the RabbitMQ queue stop moving and how did we fix it?",
    ),
    Incident(
        key="mongo-replica",
        entity="MongoDB",
        events=(
            ("MongoDB writes started failing on the primary.", "2026-03-13T13:00:00Z"),
            ("We found the MongoDB primary had stepped down during the maintenance window.", "2026-03-13T13:30:00Z"),
            ("We decided to require an explicit primary handover before maintenance.", "2026-03-13T14:00:00Z"),
            ("The writes went through again.", "2026-03-13T14:50:00Z"),
        ),
        query="What made the MongoDB writes fail and what did we change?",
    ),
    Incident(
        key="vault-cert",
        entity="Vault",
        events=(
            ("The Vault client started failing to refresh its token.", "2026-03-14T17:00:00Z"),
            ("We found the Vault certificate the client trusted had expired.", "2026-03-14T17:20:00Z"),
            ("We decided to pin the certificate and alert before it expires.", "2026-03-14T17:50:00Z"),
            ("The refreshes started succeeding again.", "2026-03-14T18:40:00Z"),
        ),
        query="Why did the Vault client stop refreshing its token and how did we fix it?",
    ),
    Incident(
        key="prometheus-scrape",
        entity="Prometheus",
        events=(
            ("Prometheus stopped scraping half of the targets.", "2026-03-15T10:00:00Z"),
            ("We found the Prometheus scrape pool had been rescheduled onto one node.", "2026-03-15T10:25:00Z"),
            ("We decided to spread the scrape pools over every node again.", "2026-03-15T11:00:00Z"),
            ("The dashboards filled back in.", "2026-03-15T12:00:00Z"),
        ),
        query="Why did Prometheus stop scraping and what did we do?",
    ),
    Incident(
        key="traefik-route",
        entity="Traefik",
        events=(
            ("Requests to the internal service started returning 404.", "2026-03-16T12:00:00Z"),
            ("We found a Traefik label had been dropped from the ingress.", "2026-03-16T12:30:00Z"),
            ("We decided to guard the routing labels with a policy check.", "2026-03-16T13:00:00Z"),
            ("The internal service answered again.", "2026-03-16T13:45:00Z"),
        ),
        query="Why were the internal requests returning 404 and what did we do about it?",
    ),
    Incident(
        key="airflow-dag",
        entity="Airflow",
        events=(
            ("The Airflow DAG stopped running on its schedule.", "2026-03-17T06:00:00Z"),
            ("We found the Airflow scheduler was out of memory.", "2026-03-17T06:30:00Z"),
            ("We decided to split the DAG and give the scheduler more memory.", "2026-03-17T07:00:00Z"),
            ("The runs happened on time again.", "2026-03-17T08:00:00Z"),
        ),
        query="Why did the Airflow DAG stop running and how did we fix it?",
    ),
    Incident(
        key="terraform-lock",
        entity="Terraform",
        events=(
            ("The Terraform apply failed on a lock held by an old run.", "2026-03-18T09:00:00Z"),
            ("We found a Terraform run had been killed without releasing its lock.", "2026-03-18T09:20:00Z"),
            ("We decided to have the pipeline release stale locks automatically.", "2026-03-18T09:50:00Z"),
            ("The next apply went through.", "2026-03-18T10:40:00Z"),
        ),
        query="Why did the Terraform apply fail on a lock and how did we handle it?",
    ),
    Incident(
        key="istio-mtls",
        entity="Istio",
        events=(
            ("Requests between the services started failing with a TLS error.", "2026-03-19T15:00:00Z"),
            ("We found the Istio sidecar was enforcing mutual TLS against an old root.", "2026-03-19T15:30:00Z"),
            ("We decided to roll the root certificate to both clusters at once.", "2026-03-19T16:00:00Z"),
            ("The service-to-service calls worked again.", "2026-03-19T17:00:00Z"),
        ),
        query="What made the service calls fail with a TLS error and how did we fix it?",
    ),
    Incident(
        key="grafana-dashboard",
        entity="Grafana",
        events=(
            ("The Grafana dashboard showed an empty graph.", "2026-03-20T11:00:00Z"),
            ("We found the Grafana datasource had been pointed at the wrong cluster.", "2026-03-20T11:25:00Z"),
            ("We decided to pin the datasource per environment.", "2026-03-20T11:55:00Z"),
            ("The graph came back.", "2026-03-20T12:45:00Z"),
        ),
        query="Why was the Grafana dashboard empty and what did we change?",
    ),
    Incident(
        key="k8s-cert-manager",
        entity="cert-manager",
        events=(
            ("The cert-manager certificates stopped renewing.", "2026-03-21T02:00:00Z"),
            ("We found the cert-manager controller was throttling its own requests.", "2026-03-21T02:30:00Z"),
            ("We decided to raise the rate limit and spread the renewals.", "2026-03-21T03:00:00Z"),
            ("The certificates were renewed before they expired.", "2026-03-21T04:00:00Z"),
        ),
        query="Why did the cert-manager certificates stop renewing and what did we do?",
    ),
    Incident(
        key="node-disk-pressure",
        entity="Kubernetes",
        events=(
            ("Pods on one Kubernetes node were evicted repeatedly.", "2026-03-22T07:00:00Z"),
            ("We found the Kubernetes node was under disk pressure from local images.", "2026-03-22T07:30:00Z"),
            ("We decided to cap the image cache and add a disk-pressure alarm.", "2026-03-22T08:00:00Z"),
            ("The evictions stopped.", "2026-03-22T09:00:00Z"),
        ),
        query="Why were the pods on the Kubernetes node being evicted and what did we do?",
    ),
    Incident(
        key="stripe-webhook",
        entity="Stripe",
        events=(
            ("The Stripe webhooks stopped arriving at the API.", "2026-03-23T18:00:00Z"),
            ("We found the Stripe endpoint had been rotated to a new certificate.", "2026-03-23T18:25:00Z"),
            ("We decided to pin the new certificate ahead of the rotation.", "2026-03-23T18:55:00Z"),
            ("The payments were processed again.", "2026-03-23T19:50:00Z"),
        ),
        query="Why did the Stripe webhooks stop arriving and how did we fix it?",
    ),
    Incident(
        key="hudi-compaction",
        entity="Apache Hudi",
        events=(
            ("The Apache Hudi compaction jobs started failing.", "2026-03-24T05:00:00Z"),
            ("We found the Apache Hudi timeline was corrupted by an interrupted write.", "2026-03-24T05:40:00Z"),
            ("We decided to roll the timeline back to the last clean checkpoint.", "2026-03-24T06:20:00Z"),
            ("The jobs completed on the new timeline.", "2026-03-24T07:30:00Z"),
        ),
        query="Why did the Apache Hudi compaction fail and what did we do about it?",
    ),
    Incident(
        key="memcached-thrash",
        entity="Memcached",
        events=(
            ("The Memcached hit rate collapsed after the release.", "2026-03-25T13:00:00Z"),
            ("We found the Memcached keys had been namespaced twice over.", "2026-03-25T13:30:00Z"),
            ("We decided to fix the key prefix and warm the cache.", "2026-03-25T14:00:00Z"),
            ("The hit rate came back.", "2026-03-25T15:00:00Z"),
        ),
        query="Why did the Memcached hit rate collapse and what did we change?",
    ),
    Incident(
        key="sonarqube-quality",
        entity="SonarQube",
        events=(
            ("The SonarQube analysis started failing on every pull request.", "2026-03-26T09:00:00Z"),
            ("We found the SonarQube scanner ran out of memory on the largest module.", "2026-03-26T09:35:00Z"),
            ("We decided to exclude the generated sources and raise the scanner memory.", "2026-03-26T10:10:00Z"),
            ("The analyses went green again.", "2026-03-26T11:15:00Z"),
        ),
        query="Why did the SonarQube analysis fail on every pull request and how did we fix it?",
    ),
    Incident(
        key="nginx-timeout",
        entity="Nginx",
        events=(
            ("The Nginx upstream calls started timing out.", "2026-03-27T14:00:00Z"),
            (
                "We found the Nginx keepalive connections were being closed by the load balancer.",
                "2026-03-27T14:35:00Z",
            ),
            ("We decided to shorten the keepalive window to match the balancer.", "2026-03-27T15:05:00Z"),
            ("The timeouts stopped.", "2026-03-27T16:00:00Z"),
        ),
        query="Why did the Nginx upstream calls time out and what did we change?",
    ),
    Incident(
        key="spark-skew",
        entity="Spark",
        events=(
            ("The Spark job was running three times longer than usual.", "2026-03-28T04:00:00Z"),
            ("We found the Spark join had a badly skewed key.", "2026-03-28T04:50:00Z"),
            ("We decided to salt the key and broadcast the small side.", "2026-03-28T05:30:00Z"),
            ("The job finished on time.", "2026-03-28T06:40:00Z"),
        ),
        query="Why did the Spark job take so long and what did we do about it?",
    ),
    Incident(
        key="saml-sso",
        entity="SAML",
        events=(
            ("The SAML login started failing for half the company.", "2026-03-29T08:00:00Z"),
            ("We found the SAML certificate had rolled over on the identity provider.", "2026-03-29T08:30:00Z"),
            ("We decided to make the rollover an alert rather than a surprise.", "2026-03-29T09:00:00Z"),
            ("People could log in again.", "2026-03-29T10:00:00Z"),
        ),
        query="Why did the SAML login fail for half the company and how did we fix it?",
    ),
    Incident(
        key="openapi-contract",
        entity="OpenAPI",
        events=(
            ("The generated client stopped compiling after a contract change.", "2026-03-30T16:00:00Z"),
            ("We found the OpenAPI schema had made a field required without notice.", "2026-03-30T16:25:00Z"),
            ("We decided to diff the schema in CI before it reaches the clients.", "2026-03-30T17:00:00Z"),
            ("The next contract change went out without breaking the build.", "2026-03-30T18:00:00Z"),
        ),
        query="Why did the generated client break after a contract change and what did we do?",
    ),
)


def incident_of_texts(texts: Iterable[str]) -> Incident | None:
    """The incident the given fact texts belong to, if any.

    An episode is identified by the facts it recovered, not by its subject: two
    incidents can share an entity, and only the facts say which one it was.
    """
    for incident in INCIDENTS:
        if any(text in incident.texts for text in texts):
            return incident
    return None
