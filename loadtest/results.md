# Load test results (showcase, local machine)

Machine: 20 logical CPUs, Windows 11, Docker Desktop. Collector: 1 container, 1 uvicorn worker, local SQLite queue.

| Test | Result |
|---|---|
| k6, 300 req/s for 60 s, 5 events per request | 18,001 requests, 90,005 events, 0 errors |
| Latency | p50 2.4 ms, p95 19.0 ms, p99 46.4 ms, max 113 ms |
| Events in the lake after the worker ran | 90,005, all unique |
| Local worker drain, 60,000 events x 3 subscriptions | 16.4 s, 3,665 events/s |

Command: `docker run --rm -v $PWD/loadtest:/lt grafana/k6 run -e BASE=http://host.docker.internal:8080 -e RATE=300 /lt/k6.js`
