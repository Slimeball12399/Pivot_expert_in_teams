# State machines

| Machine | Code | Runs on |
|---|---|---|
| Op state | `src/bench/bench_io.cpp`, section "session" | control task (core 1) |
| Connectivity + BLE policy | `src/app/conn_state_machine.*` (pure logic, host-tested) | net task (core 0) |
| Command dedupe | `src/app/command_handler.*` (pure logic, host-tested) | net task (core 0) |

## Op state

Op state numbering is the simulator's (`OpState`, wire `op_state`). The board uses BOOT,
SELF_TEST, IDLE, CALIBRATING, PASSIVE, ACTIVE and FAULT. READY, PAUSED, MAINTENANCE and OTA are
reserved in the protocol.

There is no transition table. After the self-test the state is **re-derived every tick**:

```mermaid
flowchart TD
    A{"self-test done?"} -- no --> ST["SELF_TEST<br/>(IDLE once the AHRS angle and all 4 cells are up;<br/>FAULT SELF_TEST_FAILED after 8 s)"]
    A -- yes --> F{"fault latched?"}
    F -- yes --> FAULT
    F -- no --> H{"homing running?"}
    H -- yes --> CALIBRATING
    H -- no --> S{"stream_on?"}
    S -- yes --> M{"mode"}
    M -- passive --> PASSIVE
    M -- active --> ACTIVE
    S -- no --> IDLE
```

`stream_on`, mode and difficulty come from the server's STATE frame. The page's Session buttons
can override them: **Off** forces `stream_on` off, **Passive** / **Active** force it on with that mode
and the page's level, and **Server** goes back to the STATE values. Every change sends a
STATE_CHANGED event. What PASSIVE and ACTIVE do: [control_loop.md](control_loop.md).

### Server commands

| CMD | Result |
|---|---|
| CALIBRATE (2) | Starts the custom homing at 60 % speed. `BUSY` while homing, `INVALID_STATE` before self-test, when faulted, or when homing can't start (no IMU, actuator fault). Then CMD_RESULT ok, and when homing ends CALIBRATION_RESULT (ok + the saved IMU level offsets). A good one saves tare and scale to NVS |
| CLEAR_FAULT (7) | Clears the E-stop latch and actuator faults, then the latched fault. `INVALID_STATE` if another fault is still present |
| anything else | `UNKNOWN_CMD` |

## Command round trip

```mermaid
sequenceDiagram
    participant S as Server
    participant GW as GatewayClient (core 0)
    participant CH as CommandHandler
    participant IO as control task (core 1)
    S->>GW: CMD(cmd_id, cmd)
    GW->>CH: onFrame()
    alt new cmd_id
        CH-->>GW: kNew
        GW->>IO: command queue
        IO-->>GW: event queue: CMD_RESULT(id, ok, reason)
        GW->>CH: recordResult()
        GW->>S: EVENT CMD_RESULT
    else seen and answered
        CH-->>GW: kDuplicateDone
        GW->>S: the stored CMD_RESULT again (not run twice)
    else seen, still running
        CH-->>GW: kDuplicatePending (ignored)
    else shorter than 5 B
        CH-->>GW: kMalformed → disconnect
    end
```

A full command queue answers `BUSY` at once. The dedupe table keeps the last
`CMD_DEDUP_ENTRIES` (64) ids.

## Connectivity state machine

The state is re-derived from its inputs every net tick:

```mermaid
stateDiagram-v2
    [*] --> UNPROVISIONED
    UNPROVISIONED --> PROVISIONING : BLE active
    PROVISIONING --> UNPROVISIONED : BLE stopped
    UNPROVISIONED --> WIFI_CONNECTING : credentials present
    WIFI_CONNECTING --> REGISTERING : Wi-Fi up
    REGISTERING --> ONLINE : STATE received after HELLO
    ONLINE --> OFFLINE : Wi-Fi or gateway lost
    OFFLINE --> ONLINE : re-registered
```

| Input | Meaning |
|---|---|
| `has_credentials` | Wi-Fi config stored **and** `device_id`, token and server host in NVS |
| `ble_active` | provisioning service running |
| `wifi_up` | Wi-Fi connected |
| `registered` | the gateway answered HELLO with STATE |

Once the board has been ONLINE, any loss shows as OFFLINE (not WIFI_CONNECTING).

## BLE policy (`blePolicyWantsOn`)

```mermaid
flowchart TD
    A{"op state CALIBRATING,<br/>PASSIVE or ACTIVE?"} -- yes --> OFF["BLE off"]
    A -- no --> B{"credentials missing?"}
    B -- yes --> ON["BLE on"]
    B -- no --> D{"provisioning boot, uptime<br/>under ble_boot_window_min (5 min)?"}
    D -- yes --> ON
    D -- no --> C{"Wi-Fi failing ≥ wifi_fail_min (3 min)?"}
    C -- yes --> ON
    C -- no --> OFF
```

BLE stops with the FREE_BTDM handler, so all BT memory goes back to the heap (the sample queue,
ring buffer and web server are allocated after that), and it can't reopen in the same boot. When BLE
is wanted again, net_task sets an RTC flag and reboots. That **provisioning boot** opens BLE before
anything else takes the heap. If no new credentials arrive within `ble_boot_window_min`, it reboots
normally and retries the stored Wi-Fi. A provisioning boot never reboots into another one.
