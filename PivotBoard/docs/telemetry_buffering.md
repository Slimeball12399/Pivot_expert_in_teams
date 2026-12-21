# Telemetry path and buffering (release build)

## The path of one sample

```mermaid
flowchart LR
    A["control task<br/>wire::Sample (28 B), 100 Hz"] -->|"postSample, timeout 0"| Q[["sample queue<br/>200 deep"]]
    A -. "queue full" .-> X["dropped<br/>QUEUE_DROPPED on the next"]
    Q -->|"net task, every 10 ms"| ST{"STATE stream_on?"}
    ST -- no --> D["discarded"]
    ST -- yes --> P["codec::packSample"]
    P --> R["SampleRing::push<br/>(oldest overwritten when full)"]
    P --> U["udp_live::add<br/>5 samples per packet"]
    U -->|"registered"| UDP(("UDP LIVE<br/>20 packets/s"))
    R -->|"every batch_interval_ms<br/>(STATE, default 2000)"| B["sendBatches<br/>everything after last_sent"]
    B --> TCP(("TCP BATCH<br/>≤ 500 samples per frame"))
    TCP --> ACK["ACK(boot_id, seq)"] -->|"ring.ack(seq)"| R
```

UDP LIVE is the live view: lossy, at most 5 samples (50 ms) old. The ring and BATCH/ACK make the
stored record: reliable, with no gaps unless the ring overflows. Packet layouts are in
[protocol.md](protocol.md).

## Ring buffer (`src/telemetry/ring_buffer.*`)

- **Capacity:** `RING_BUFFER_SAMPLES` = 1000 samples × 28 B = 28 KB = **10 s** at 100 Hz. The
  limit is heap: the board has no PSRAM, and TLS needs about 40 KB per connection.
- **Storage:** 4 heap blocks of 250 samples, allocated once, after BLE provisioning has released
  its memory (`allocBuffers`), together with the sample queue and the web server. Never freed.
  Until then there is no gateway client and no telemetry.
- **Order:** packed samples in seq order. `peekAfter` binary-searches the first seq after
  `last_sent` and returns contiguous spans, so a BATCH is written straight from the ring.

| Event | Effect |
|---|---|
| New sample (stream_on) | `push`. If full, the oldest (always unacked) is dropped and the next sample carries `QUEUE_DROPPED` |
| BATCH timer | send everything after `last_sent` in frames of at most 500; `last_sent` = last seq sent |
| ACK(boot, seq) | if `boot` is this boot and seq is newer: `last_acked = seq`, the ring frees ≤ seq |
| (Re)registered (STATE received) | `last_sent = last_acked`, so everything unacked goes out again, first batch at once |
| stream_on = 0 | samples are discarded: nothing recorded, no UDP |

## Outage and recovery

```mermaid
sequenceDiagram
    participant C as control task
    participant R as SampleRing
    participant G as GatewayClient
    participant S as Server
    G->>S: BATCH seq 0..199
    S->>G: ACK 199
    Note over G,S: link lost (write error or 15 s without a server byte)
    loop up to 10 s
        C->>R: push 200 … 1199 (stream_on is kept)
    end
    Note over G,S: reconnect, backoff 0.5 s doubling to 5 s
    G->>S: NONCE / HELLO (same boot_id)
    S->>G: STATE
    Note over G: last_sent = last_acked = 199
    G->>S: BATCH 200..699, 700..1199
    S->>G: ACK 699, ACK 1199
```

An outage longer than 10 s overwrites the oldest samples, and the server stores a gap. The ring is
in RAM, so a reboot loses it (a new `boot_id` starts at seq 0).

## Events

Events (STATE_CHANGED, CMD_RESULT, CALIBRATION_RESULT, FAULT) go from the control task through the
event queue (16 deep) and are written as EVENT frames **only while registered**. Offline they're
dropped, as in the simulator: there is no event buffer or event ACK. A resent CMD is answered again
from the dedupe table.
