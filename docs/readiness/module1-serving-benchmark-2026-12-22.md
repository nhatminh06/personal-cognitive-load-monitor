# Local serving benchmark — 2026-12-22

This is a bounded engineering measurement of the existing FastAPI to KServe
loopback path. It used the explicitly synthetic engineering fixture
`cognitive-load-engineering/engineering-2b`; it is not an approved model,
production authentication result, Kubernetes result, or cloud performance
claim.

## Workload and environment

- Python 3.13.16 on Linux x86_64; host reports 12 logical CPUs.
- FastAPI forwarded requests to a local KServe ModelServer and synthetic
  RandomForest fixture.
- 10 warmup requests followed by 100 sequential HTTP requests with the same
  four-feature payload; all returned HTTP 200.
- Each server process had affinity to two CPUs, a 30-second CPU-time limit and
  a 2 GiB address-space limit.
- Readiness duration is process start to the existing health/model endpoint
  responding below HTTP 500; it is not a separate model-load metric.

## Measurements

| Metric | Observed |
| --- | ---: |
| KServe ModelServer readiness | 1.51 s |
| FastAPI readiness | 1.17 s |
| Sequential request p50 | 7.27 ms |
| Sequential request p95 | 9.47 ms |
| Sequential request p99 | 19.05 ms |
| Minimum / maximum | 6.60 / 21.37 ms |
| Throughput over measured request loop | 129.96 requests/s |
| Failed requests | 0 / 100 |
| Sampled combined RSS of the two server PIDs | 594,198,528 bytes |
| Sampled combined CPU time during warmup and request loop | 0.84 s |

## Raw evidence and limits

The 100 per-request timings and JSON summary are preserved locally at
`build/module1-serving-bench-bounded-20261222/latency-ms.csv` and
`summary.json`. The CSV SHA-256 is
`2d52c7955ed006aee9b19d1bc63b6990ce6f13bf73466339010d72084563befc`; the
JSON summary SHA-256 is
`1179e2a44310f37ac4148967714c7db5fdfaaedf5b088da2c193f025f4bee92b`.

This single sequential sample does not establish concurrent throughput,
statistical confidence, production-model latency, Kubernetes overhead, or
cloud performance. RSS was sampled for the two server PIDs at 25 ms intervals;
it is not a cgroup-wide memory peak. No disk workload, model promotion, or
deployment rollback was measured. Dependency outage recovery is recorded
separately in the local lifecycle evidence.
