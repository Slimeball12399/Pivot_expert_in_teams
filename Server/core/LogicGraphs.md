# State Machine
## Session

```mermaid
stateDiagram-v2
    direction LR
    [*] --> NOT_STARTED : create
    NOT_STARTED --> LIVE : start / set started_at
    NOT_STARTED --> CANCELLED : cancel
    LIVE --> FINISHED : finish, or no reconnect within 10 min / set ended_at, close connections
    LIVE --> ABORTED : abort (by hand) / set ended_at
    FINISHED --> DELETED : delete / discard its talks (out of progress, the rows stay)
    FINISHED --> [*]
    DELETED --> [*]
    CANCELLED --> [*]
    ABORTED --> [*]
    note right of LIVE : The trainer browser connects to the live process. A talk needs that connection.
```

## Talk

```mermaid
stateDiagram-v2
    direction LR
    [*] --> RECORDING : start_talk [session LIVE, trainer connected] / set started_at, start recording
    RECORDING --> PAUSED : pause, or connection lost / recording memory emptied
    PAUSED --> RECORDING : resume [connected] / talk clock starts again
    RECORDING --> PROCESSING : finish / set duration, keep the recordings on disk, queue the job
    PAUSED --> PROCESSING : finish / set duration, keep the recordings on disk, queue the job
    RECORDING --> FAILED : finish with no audio at all, or no reconnect within 10 min
    PAUSED --> FAILED : finish with no audio at all, or no reconnect within 10 min
    PROCESSING --> COMPLETED : job done / audio stored, full voice result saved
    PROCESSING --> FAILED : job failed on its last attempt (3 in all)
    FAILED --> PROCESSING : retry [audio exists] (to do)
    COMPLETED --> DISCARDED : discard
    FAILED --> DISCARDED : discard
    COMPLETED --> [*]
    DISCARDED --> [*]
```

Discarding needs the talk to have its result: a recording or paused talk is refused (End talk first, the live process is still recording it), and so is one still processing (wait for it), so a discarded talk keeps its score. It stays in the session's talk list crossed out, with its number and scores, but no longer counts in the session (the talk count, and later the session score); its audio is deleted.

## Flow

Session and talk state machines merged. Solid arrows are trainer actions, dotted arrows are the system (live process, analysis worker). Double-bordered boxes are sub-flows, described in their own sections below.

```mermaid
flowchart LR
    A([Trainer creates session]) --> S1[Session NOT_STARTED]
    S1 -->|cancel| SC([Session CANCELLED])
    S1 -->|start| S2[Session LIVE]

    S2 --> C[[Establish connection]]
    C -.->|no reconnect within 10 min: open talk FAILED| SF([Session FINISHED])

    C -->|connected: start or resume talk| T1[[Talk RECORDING with live feedback]]
    T1 -->|pause| T2[Talk PAUSED]
    T2 -->|resume| T1
    T1 -.->|connection lost: talk PAUSED| C

    T1 -->|finish| P[[Process talk]]
    T2 -->|finish| P
    P -.->|done| T4([Talk COMPLETED])
    P -.->|failed| T5[Talk FAILED]
    T5 -->|retry, to do| P
    T5 -->|discard| TD([Talk DISCARDED])
    T4 -->|discard| TD

    P -->|trainer continues| N{Another talk?}
    N -- yes --> C
    N -- no --> E[finish session]
    E --> SF
```

Processing runs in the background, so the trainer can start the next talk without waiting for the analysis; the live screen hears when it is done (talk_updated) and reloads the talk's row and graphs. If the connection drops during a talk, the live process pauses the talk itself and the flow goes back to establishing the connection; once reconnected the trainer resumes; if the trainer doesn't reconnect within 10 minutes the live process finishes the session and the talk fails. Finish session shows the session finished on the screen right away while its request (the talk's upload) goes on behind it.

### Establish connection

Split in two: UDP for the board telemetry and WebRTC for the trainer and speaker devices. "Connected" means both are up.

#### UDP (board telemetry)

Setting a board up, the board connection (TCP + UDP) and how the gateway works with the rest of `live`: see [live/board_comms/BoardComms.md](../live/board_comms/BoardComms.md).

#### WebRTC

UML sequence diagram. Solid arrows are requests, dashed arrows are replies, open arrowheads are asynchronous messages (streams). Django only does signaling over HTTP and checks who may connect; the live process (its own process, run_live) holds the connections, and media goes directly between the browser and it (through coturn on the VPS).

```mermaid
sequenceDiagram
    actor T as Trainer (browser)
    participant API as Server (Django)
    participant RTC as Live process
    actor U as Speaker (mobile / browser)

    T->>API: start session
    API->>API: check trainer, set session LIVE

    Note over T,RTC: Trainer connection (audio in), set up by the live screen
    T->>API: GET connect
    API->>API: check the trainer's live session
    API->>RTC: offer (session, user, kind)
    RTC-->>API: offer (SDP)
    API-->>T: offer (SDP) and ICE servers (TURN login)
    T->>API: POST answer (SDP)
    API->>RTC: answer
    T-)RTC: audio stream
    T-)RTC: start, pause, resume talk (data channel)
    RTC-)T: replies, voice windows, talk_updated

    Note over API,U: Speaker connection (output only), to do
    U->>API: join (session id)
    API->>API: check user is the session's speaker
    API->>RTC: offer for the speaker
    RTC-->>API: offer (SDP)
    API-->>U: offer, shown as join popup
    U->>API: answer (SDP) = accept
    API->>RTC: speaker answer
    RTC-)U: live feedback

    opt Connection lost
        RTC->>RTC: pause the open talk, start the 10 min timer
        alt Reconnected before timeout
            T->>API: GET connect (new offer), POST answer
            RTC->>RTC: timer cancelled, trainer resumes the talk
        else Timeout
            RTC->>RTC: finish the session (open talk FAILED), close its connections
        end
    end
```

### Talk with live feedback

Runs in the live process while a talk is recorded. Each talk has its own clock, from when it started or last resumed; nothing runs while no talk records.

```mermaid
flowchart LR
    A([Audio frame, about every 20 ms]) --> W[Write to the PCM file and the 30 s memory]
    W --> M{New 5 s mark on the talk's clock?}
    M -- no --> A
    M -- yes --> K{At least 10 s, no analysis running?}
    K -- no --> A
    K -- yes --> X[Analyse what is in memory, in a thread]
    X --> S[Score with the ranges file, save PartialVoiceResult]
    S --> B([Voice window to the trainer: graph point and cards])
```

The windows come at 10, 15, 20, 25 and 30 s of the clock, then every 5 s over the last 30 s. A pause empties the memory and stops the clock; resuming starts it again, so the next window comes 10 s after the resume. The graphs break their line at each pause. A window that fails is skipped; the next mark brings the next one.

### Process talk

Runs after the whole talk is recorded. The live partial results are handled in Talk with live feedback, not here. End talk only keeps the recordings on disk and queues the job; the job stores one in MinIO and analyses it, so End talk never waits on MinIO.

```mermaid
flowchart LR
    subgraph Browser[Trainer browser]
        A([End talk or Finish session]) --> B[Stop MediaRecorder, send its file]
    end
    subgraph Server[Server, End talk]
        R[Live process closes the PCM, or the file left on disk] --> K[Keep the browser file next to the PCM on disk]
        K --> E{Any recording? An empty PCM is none}
        E -- no --> TF([Talk FAILED])
        E -- yes --> T[Talk PROCESSING]
        T --> Q[After the commit: queue the job]
    end
    subgraph Worker[Job worker]
        D{Browser file intact?} -- yes --> F1[Store the browser file in MinIO]
        D -- no --> P{PCM with audio?}
        P -- yes --> F2[Store the PCM as WAV in MinIO]
        P -- no --> F3[Store the browser file in MinIO anyway]
        F1 --> L[Delete the files on disk]
        F2 --> L
        F3 --> L
        L --> G[Fetch the audio, convert to a 16 kHz WAV]
        G --> H[Run the extractor, with a timeout]
        H --> I[Score with the ranges file, save FullVoiceResult]
        I --> J([Talk COMPLETED])
        F1 -.->|MinIO down, attempts left: wait, try again| D
        H -.->|failed, attempts left: wait, try again| G
        H -.->|failed on the last attempt| X[Talk FAILED]
        W[Worker died mid-task] -.->|lease runs out: back to the queue| D
    end
    subgraph Live[Live process]
        U[Check every 5 s while a talk waits] --> V([talk_updated to the trainer's screen])
    end

    B --> R
    Q --> D
    J -.-> U
    X -.-> U
```

End talk keeps the browser's file as `recordings/<talk id>.browser.<extension>` next to the live process's `recordings/<talk id>.pcm`, in the folder the web, live and worker processes share (`FILES_DIR`). The job uses the browser's own recording when it is intact (decodes all the way and is at most 5 s shorter than the talk), else the PCM (only one the live process confirmed it closed), else the browser's file anyway; an empty PCM counts as none, and no recording at all fails the talk at End talk already. The files on disk are deleted only once the audio is in MinIO, so a MinIO outage only delays the talk. A retry starts again from the first step not done: a stored recording isn't stored twice. Discarding a talk deletes its files on disk too.

Jobs run with Django's Tasks framework and the django-ox backend (python manage.py ox_worker): a failed job is tried again, 3 attempts in all, waiting 30 s and doubling up to 10 minutes; the talk is FAILED only after the last one, its files kept on disk if they weren't stored. A worker that dies mid-task loses its lease (15 minutes) and the task goes back to the queue, counting as an attempt. Every speaker is scored with the men's bands for now.

To do: retrying a FAILED talk by hand (it has to go back to PROCESSING first, else the job finds nothing to do), and backfilling live windows the live process missed from the stored audio.
