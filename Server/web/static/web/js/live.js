// Live screen: the trainer's WebRTC connection to the live
// process, set up by itself when the page opens.
//
// 1. The microphone, once, with the browser's voice processing off (echo
//    cancellation, noise suppression and gain control would change the
//    voice that gets measured). Blocked: it says so and stops.
// 2. GET data-connect-url (web:session_connect): the live process's offer
//    (an audio transceiver it only receives on, and a "control" data
//    channel) with the ICE servers to use.
// 3. A peer connection with those, the offer in, the mic's track on the
//    offer's audio transceiver, the answer made. The live process doesn't
//    take ICE candidates one by one (no trickle ICE), so the answer is only
//    sent once the browser has gathered them all (or after GATHER_MS).
// 4. POST the answer to the same URL. The connection then comes up by
//    itself; the "control" channel arrives as a datachannel event.
//
// The screen: the loading screen ([data-live-loading], its status line saying
// connecting, reconnecting or a stop) until the connection is up the first
// time; then the session content ([data-live-content]), fetched
// fresh with content.session.refresh(), and the loading screen only shows
// again, as a slim bar above it, while the connection is down.
//
// The content has two views, as the session's JSON says: while a talk is
// recording or paused, the talk view under the talk
// header ("Talk n", Recording or Paused, its clock); else
// the session view under the session header. After
// every change (a talk started, paused, resumed or ended) the JSON is
// fetched again (refresh), and the screen follows it.
//
// The buttons: Start talk (the session header's and the talks card's),
// Pause / Resume send start_talk, pause_talk, resume_talk on the "control"
// channel; End talk is POST the talk's finish_url (web:talk_finish). Finish
// session is the confirm dialog's. A refusal (a talk is
// already going, the connection isn't up) shows in [data-live-message].
// Commands go as {"id": n, "type": ...}; the reply has the same id.
// The board's two dropdowns (mode, difficulty) send set_mode and
// set_difficulty with a "value" the moment they change; the reply's "board"
// says what the board has now, and a refusal puts the dropdown back. They are
// in the session header, so gone while a talk goes on.
//
// The browser's own recording of each talk: a MediaRecorder on the mic,
// started when the live process says the talk started, paused and resumed
// with it (and paused when the connection drops, as the server pauses the
// talk then), so the file leaves the pauses out, like the server's PCM. One
// recorder per talk: it gives one continuous file when stopped. End talk
// stops it and sends the file with the request ("audio", multipart); so does
// Finish session while a talk goes on (through the confirm dialog's
// confirmBody). The server then stores it in place of its own recording. A
// talk that was going on when the page loaded has no recorder (a reload loses
// it): it ends without a file, and the server uses its own recording.
//
// The live voice feedback: every few seconds the live process analyses the
// last window of the talk's audio and sends {"type": "voice", "talk_id",
// "start_at", "end_at", "t", "voice_score", "pace", "pitch", "speaking_rate",
// "f0_range"} on the channel. Each one
// adds a point to the talk view's voice graph (pace solid, pitch variation
// dashed, at t seconds into the talk), updates the two cards and the
// "Updated ... ago" line, which counts from end_at (when that window was
// recorded) every second. A new talk starts the graph over.
//
// The live stability feedback: every 5 s of a recording talk (0-5, 5-10, ...,
// each window on its own) the live process measures the board's samples and
// sends {"type": "stability", "talk_id", "end_at", "stability_score", "level",
// "measures": {"time_at_centre", "sway_speed", "sway_deviation": each
// {"value", "level"}}, "session_average", "session_best"}. Each one updates
// the "Stability now" card: the score, its level in words (STABILITY_WORDS),
// the session's average and best window, the three tiles (each tinted by its
// own level, so a tile can be bad while the score is good; time centred and
// sway deviation are the talk's average so far, sway speed the last window) and its own
// "Updated ... ago" line, from end_at like the voice one.
//
// The board, live: the live process also opens a "board" data channel
// (unordered, never resent) and sends each board LIVE packet's newest sample
// on it, about 20 a second: {"t", "roll", "pitch", "cop_x", "cop_y"}
// Each one moves the
// board level in both headers ([data-board-level], next to the mic level: a
// dot for cop_x and one for cop_y, -COP_MAX to +COP_MAX mm; grey when no
// sample came for a second), so you can see the board answers, and the dart
// charts (roll left to right, pitch back to front): the talk view's and the
// practice popup's, which Practice balance in the session header opens
// between talks. The board level is in the session header only, so it is
// gone while a talk goes on.
//
// The board's connection: when the session's board drops (its TCP connection
// closes, or it goes silent) the live process pauses the talk and sends
// {"type": "board_status", "state": "offline"}; the screen reloads the
// session (the talk shows paused) and a red toast stays at the bottom
// (showToast, sticky, without a cross) until "online" comes. Then a toast says the
// board is back, and the trainer resumes with Resume. While it is away Resume
// and Start talk are disabled (holdButtons; the live process would refuse them). The state also comes when the channel
// opens, so a reload during a drop shows it.
//
// The screen's own connection dropping is shown the same way, with its own
// words so the two can be told apart: a red toast without a cross while it
// reconnects ("The connection to the server dropped"), Resume and Start talk
// disabled, and a green toast once it is back (setState).
//
// A talk that was ended gets its final result later (the worker's analysis);
// when it is there the live process sends {"type": "talk_updated", "talk_id",
// "status"} and the screen reloads the session (refresh()): the talk's row,
// its eye and the graphs.
//
// Finish session is optimistic: on confirm the screen shows it finished at
// once (the clocks stop, the session view, the header says Finished, no
// actions, no reconnecting when the server closes the connection) while the
// request, with the talk's upload, goes on behind it. Success reloads the page
// (the finished session); a failure shows its error and the real state again.
//
// The microphone level in both headers ([data-mic-level]): three bars that
// jump with the mic's volume, read from the mic stream (the same audio the
// live process gets) with a Web Audio analyser. Grey and flat while the audio
// isn't reaching the server: not connected, the talk paused, or finishing.
//
// The status line says where it is: connecting, connected, reconnecting, or
// a stop. A connection that fails or
// drops, or a step that fails, starts over from 2 after a wait that grows
// from 1 s to 30 s (the live process pauses a recording talk meanwhile). It
// doesn't start over when the session isn't live (409 not_live) or the mic
// is blocked. Leaving the page closes it.
//
// The screen's state is screen.live, for what comes next (the talk buttons,
// the live feedback): sessionId, connection (the RTCPeerConnection), channel
// (the "control" data channel, null until it opens) and state ("connecting",
// "connected", "reconnecting", "stopped"). Nothing is kept in storage: the
// session is in the address, and a connection can't outlive a reload anyway.
document.addEventListener("DOMContentLoaded", function () {
    var screen = document.querySelector("[data-live-screen]");
    if (!screen) {
        return;
    }
    var live = screen.live = {
        sessionId: screen.dataset.sessionId,
        connection: null,
        channel: null,
        state: null,
    };
    var loading = screen.querySelector("[data-live-loading]");
    var content = screen.querySelector("[data-live-content]");
    var message = screen.querySelector("[data-live-message]");
    // The board settings are in the session header, outside the screen.
    var modeSelect = document.querySelector("[data-board-mode]");
    var difficultySelect = document.querySelector("[data-board-difficulty]");
    var boardToast = null;  // the "board disconnected" toast while the board is away
    var connectionToast = null;  // the "connection dropped" toast while the screen reconnects
    var status = screen.querySelector("[data-live-connection-status]");
    var statusText = status.querySelector("[data-live-connection-text]");
    var connectUrl = screen.dataset.connectUrl;
    var sessionContent = content.querySelector("[data-session-content]");
    var views = content.querySelectorAll("[data-live-view]");
    var sessionHeader = document.querySelector(".session-header:not([data-talk-header])");
    var talkHeader = document.querySelector("[data-talk-header]");
    var talkName = talkHeader.querySelector("[data-talk-name]");
    var talkStatus = talkHeader.querySelector("[data-talk-status]");
    var talkClock = talkHeader.querySelector("[data-talk-clock]");
    var pauseButton = document.getElementById("talk-pause");
    // Start talk: the session header's and the talks card's.
    var startButtons = document.querySelectorAll("#session-start-talk, #talks-start-talk");
    var endButton = document.getElementById("talk-end");
    var openTalk = null;  // the talk going on, from the session's JSON, or null
    var voice = {talkId: null, pace: [], pitch: [], endAt: null};  // the live voice graph's data
    var voiceChart = document.getElementById("live-voice-chart");
    var paceCard = document.getElementById("live-pace");
    var pitchCard = document.getElementById("live-pitch");
    var voiceUpdated = document.getElementById("live-voice-updated");
    var stabilityEndAt = null;  // when the last stability window ended (ms), for its "Updated" line
    var stabilityUpdated = document.getElementById("live-stability-updated");
    // The stability card's status for each level: good green, medium a yellow
    // dot, bad red (.live-status).
    var STABILITY_WORDS = {good: "In target range", medium: "Nearly there", bad: "Out of range"};
    // The card's tiles: the measure, its value's element, its decimals.
    var STABILITY_TILES = [["time_at_centre", "live-time-centred", 0],
                           ["sway_speed", "live-sway-speed", 1],
                           ["sway_deviation", "live-sway-deviation", 1]];
    var recorder = null;  // {talkId, media (the MediaRecorder), chunks} while a talk records here
    var kept = null;      // {talkId, blob}: a stopped recording whose request failed, sent again
    var clockTimer = null;
    var csrfToken = screen.dataset.csrfToken;
    var GATHER_MS = 5000;
    var FIRST_RETRY_MS = 1000;
    var MAX_RETRY_MS = 30000;
    var retryMs = FIRST_RETRY_MS;
    var retryTimer = null;
    var stream = null;  // the mic, kept across reconnects
    var attempt = 0;    // which connect() is current; an older one stops where it is
    var nextCommand = 1;
    var waiting = {};   // command id -> its callback, until the reply comes
    var finishing = false;  // Finish session confirmed, its request still going
    var micLevels = document.querySelectorAll("[data-mic-level]");
    var micAudio = null;    // the Web Audio context the mic level is read with
    var ending = false;     // End talk clicked, its request still going: the talk clock stays stopped
    var sessionStatus = sessionHeader.querySelector(".session-header-status");
    var sessionActions = sessionHeader.querySelector(".session-header-actions");
    var boardLevels = document.querySelectorAll("[data-board-level]");
    var boardQuiet = null;  // greys the board level when no sample came for a second
    var COP_MAX = 50;  // mm at each end of the board level's tracks
    // The dart charts the board's tilt goes to: the talk view's and the practice popup's.
    var tiltCharts = ["live-balance-polar", "practice-polar"]
        .map(function (id) { return document.getElementById(id); })
        .filter(Boolean);
    var practiceDialog = document.getElementById("practice-dialog");
    var practiceButton = document.getElementById("session-practice");

    // Practice balance: the popup with the board live; closes with Escape,
    // the cross or a click on the backdrop.
    if (practiceDialog && practiceButton) {
        practiceButton.addEventListener("click", function () {
            practiceDialog.showModal();
        });
        practiceDialog.querySelector("[data-dialog-close]").addEventListener("click", function () {
            practiceDialog.close();
        });
        practiceDialog.addEventListener("click", function (event) {
            if (event.target === practiceDialog) {
                practiceDialog.close();
            }
        });
    }

    function setState(state, text) {
        live.state = state;
        status.dataset.state = state;
        statusText.textContent = text;
        loading.hidden = state === "connected";
        // The screen's connection dropped: a red toast until it is back, then a
        // green one. Stopped (no more tries) has its own message instead.
        if (state === "reconnecting" && !connectionToast) {
            connectionToast = window.showToast(
                "The connection to the server dropped, so the talk is paused. Reconnecting\u2026",
                "error", {sticky: true, dismissible: false});
        } else if ((state === "connected" || state === "stopped") && connectionToast) {
            connectionToast.close();
            connectionToast = null;
            if (state === "connected") {
                window.showToast("Connected to the server again. Resume the talk when you're ready.", "success");
            }
        }
        holdButtons();
        // The first time it is up: the session, fresh.
        if (state === "connected" && content.hidden) {
            content.hidden = false;
            screen.dataset.hasContent = "";
            refresh();
        }
    }

    // The session's JSON again (the session content draws the session view), then
    // the view and header for it.
    function refresh() {
        return sessionContent.session.refresh().then(show).catch(function (error) {
            console.warn(error);
            showMessage("Couldn't load the session. Reload the page.");
        });
    }

    // The talk view and header while a talk goes on, else the session's.
    function show(data) {
        openTalk = data.talks.find(function (talk) {
            return talk.status === "RECORDING" || talk.status === "PAUSED";
        }) || null;
        // "Start talk N": the next talk's number (discarded talks are in data.talks: they keep their numbers).
        var label = "Start talk " + (data.talks.length + 1);
        startButtons.forEach(function (button) {
            // The text after the icon; the icon stays.
            button.lastChild.textContent = " " + label + " ";
        });
        // Another talk than the voice graph's: it starts empty, not with the last talk's data.
        if (openTalk && openTalk.id !== voice.talkId) {
            resetVoice(openTalk.id);
        }
        views.forEach(function (view) {
            view.hidden = view.dataset.liveView !== (openTalk ? "talk" : "session");
        });
        sessionHeader.hidden = Boolean(openTalk);
        talkHeader.hidden = !openTalk;
        clearInterval(clockTimer);
        if (!openTalk || ending) {
            return;
        }
        var paused = openTalk.status === "PAUSED";
        talkName.textContent = "Talk " + openTalk.number;
        talkStatus.textContent = paused ? "Paused" : "Recording";
        talkStatus.classList.toggle("session-header-status-paused", paused);
        talkStatus.classList.toggle("session-header-status-recording", !paused);
        pauseButton.querySelector("[data-talk-pause-label=pause]").hidden = paused;
        pauseButton.querySelector("[data-talk-pause-label=resume]").hidden = !paused;
        holdButtons();
        tick();
        if (!paused) {
            clockTimer = setInterval(tick, 1000);
        }
    }

    // The talk's clock: the time recorded, without its pauses (one going on
    // included), "m:ss" or "h:mm:ss".
    function tick() {
        var now = Date.now();
        var seconds = (now - Date.parse(openTalk.started_at)) / 1000 - openTalk.paused_seconds
            - (openTalk.paused_at ? (now - Date.parse(openTalk.paused_at)) / 1000 : 0);
        seconds = Math.max(0, Math.floor(seconds));
        var hours = Math.floor(seconds / 3600);
        var minutes = Math.floor(seconds % 3600 / 60);
        talkClock.textContent = (hours ? hours + ":" + String(minutes).padStart(2, "0") : minutes)
            + ":" + String(seconds % 60).padStart(2, "0");
    }

    function showMessage(text) {
        message.textContent = text;
        message.hidden = !text;
    }

    // Sends a command on the channel (fields: more keys of the message, like
    // the value of a setting); reply(data) gets the live process's
    // answer. False when the channel isn't open (nothing sent).
    function send(type, reply, fields) {
        if (!live.channel || live.channel.readyState !== "open") {
            showMessage("Not connected yet. Wait for the connection, then try again.");
            return false;
        }
        var id = nextCommand++;
        waiting[id] = reply;
        live.channel.send(JSON.stringify(Object.assign({id: id, type: type}, fields)));
        return true;
    }

    // Stops for good: nothing more to try until the page is reloaded.
    function stop(text) {
        clearTimeout(retryTimer);
        closePeer();
        setState("stopped", text);
    }

    function closePeer() {
        if (live.connection) {
            live.connection.close();
        }
        live.connection = null;
        live.channel = null;
        // Commands still waiting won't get their reply on this channel.
        Object.keys(waiting).forEach(function (id) {
            var reply = waiting[id];
            delete waiting[id];
            reply({type: "error", detail: "The connection dropped. Try again once it's back."});
        });
    }

    function retry() {
        // Finishing: the server closed the connection on purpose; no reconnect.
        if (finishing) {
            closePeer();
            return;
        }
        // The server pauses the talk on a drop: the recording pauses with it,
        // and the live voice lines break there.
        if (recorder && recorder.media.state === "recording") {
            recorder.media.pause();
        }
        breakVoiceLine();
        closePeer();
        setState("reconnecting", "Reconnecting…");
        clearTimeout(retryTimer);
        retryTimer = setTimeout(connect, retryMs);
        retryMs = Math.min(retryMs * 2, MAX_RETRY_MS);
    }

    // The answer from Django as JSON; an error answer throws with its status and code.
    function request(options) {
        return fetch(connectUrl, Object.assign({credentials: "same-origin"}, options)).then(function (response) {
            if (response.status === 204) {
                return null;
            }
            return response.json().catch(function () {
                return {};
            }).then(function (data) {
                if (!response.ok) {
                    var error = new Error((data.errors && data.errors.__all__ && data.errors.__all__[0])
                        || "Connect failed: " + response.status);
                    error.status = response.status;
                    error.code = data.code;
                    throw error;
                }
                return data;
            });
        });
    }

    // Resolves once every ICE candidate is in the local description, or after GATHER_MS.
    function gathered(peer) {
        return new Promise(function (resolve) {
            if (peer.iceGatheringState === "complete") {
                resolve();
                return;
            }
            var timer = setTimeout(resolve, GATHER_MS);
            peer.addEventListener("icegatheringstatechange", function () {
                if (peer.iceGatheringState === "complete") {
                    clearTimeout(timer);
                    resolve();
                }
            });
        });
    }

    function connect() {
        var mine = ++attempt;
        var peer = null;
        if (live.state !== "reconnecting") {
            setState("connecting", "Connecting…");
        }
        request({headers: {"Accept": "application/json"}})
            .then(function (offer) {
                if (mine !== attempt) {
                    return null;
                }
                peer = new RTCPeerConnection({
                    iceServers: offer.ice_servers,
                    iceTransportPolicy: offer.ice_transport_policy,
                });
                live.connection = peer;

                peer.addEventListener("connectionstatechange", function () {
                    if (live.connection !== peer) {
                        return;  // replaced or closed already
                    }
                    if (peer.connectionState === "connected") {
                        retryMs = FIRST_RETRY_MS;
                        setState("connected", "Connected");
                    } else if (peer.connectionState === "failed" || peer.connectionState === "disconnected") {
                        retry();
                    }
                });
                peer.addEventListener("datachannel", function (event) {
                    if (live.connection === peer && event.channel.label === "board") {
                        event.channel.addEventListener("message", function (message) {
                            var data;
                            try {
                                data = JSON.parse(message.data);
                            } catch (error) {
                                return;
                            }
                            if (live.connection === peer) {
                                showBoard(data);
                            }
                        });
                    }
                    if (live.connection === peer && event.channel.label === "control") {
                        live.channel = event.channel;
                        // What the board is in: the dropdowns show it once the channel is
                        // open (the peer is "connected" before the channel opens).
                        if (live.channel.readyState === "open") {
                            askBoard();
                        } else {
                            live.channel.addEventListener("open", askBoard);
                        }
                        live.channel.addEventListener("message", function (message) {
                            var data;
                            try {
                                data = JSON.parse(message.data);
                            } catch (error) {
                                return;
                            }
                            if (data.type === "voice") {
                                showVoice(data);
                                return;
                            }
                            if (data.type === "stability") {
                                showStability(data);
                                return;
                            }
                            if (data.type === "board_status") {
                                showBoardStatus(data.state);
                                return;
                            }
                            if (data.type === "talk_updated") {
                                // A talk's final result is in (or it failed): its row and graphs.
                                if (!finishing) {
                                    refresh();
                                }
                                return;
                            }
                            var reply = waiting[data.id];
                            delete waiting[data.id];
                            if (reply) {
                                reply(data);
                            }
                        });
                    }
                });

                return peer.setRemoteDescription({type: "offer", sdp: offer.sdp})
                    .then(function () {
                        // addTrack takes the offer's audio transceiver (it has no
                        // track yet), so the mic goes out on the one the live
                        // process receives on.
                        stream.getAudioTracks().forEach(function (track) {
                            peer.addTrack(track, stream);
                        });
                        return peer.createAnswer();
                    })
                    .then(function (answer) {
                        return peer.setLocalDescription(answer);
                    })
                    .then(function () {
                        return gathered(peer);
                    })
                    .then(function () {
                        if (mine !== attempt || live.connection !== peer) {
                            return null;
                        }
                        return request({
                            method: "POST",
                            headers: {"Accept": "application/json", "Content-Type": "application/json",
                                      "X-CSRFToken": csrfToken},
                            body: JSON.stringify({sdp: peer.localDescription.sdp}),
                        });
                    });
            })
            .catch(function (error) {
                if (mine !== attempt || finishing) {
                    return;
                }
                if (error.code === "not_live") {
                    stop("This session isn't live any more.");
                    return;
                }
                console.warn(error);
                retry();
            });
    }

    // A command from a button: the button waits for the reply, then the screen
    // follows the new state (or the refusal shows).
    // One live voice window: a point on each line, the cards, the time.
    // The live voice graph, the two cards and the time line back to how they
    // start, for the talk `talkId`.
    function resetVoice(talkId) {
        voice = {talkId: talkId, pace: [], pitch: [], endAt: null};
        if (voiceChart && voiceChart.timeline) {
            voiceChart.timeline.setData([], null, []);
        }
        [paceCard, pitchCard].forEach(function (card) {
            if (!card) {
                return;
            }
            card.style.setProperty("--score", 0);
            card.querySelector(".voice-measure-score").textContent = "0";
            card.querySelector(".voice-measure-raw").textContent = "\u2013";
            var status = card.querySelector(".live-status");
            status.textContent = "Waiting";
            status.classList.add("good");
            status.classList.remove("warn");
        });
        if (voiceUpdated) {
            voiceUpdated.textContent = "No voice data yet";
        }
    }

    // A pause (or a drop, which pauses the talk): both lines stop at their last
    // point and start again with the next window, instead of running across it.
    function breakVoiceLine() {
        [voice.pace, voice.pitch].forEach(function (line) {
            var last = line[line.length - 1];
            if (last && last[1] !== null) {
                line.push([last[0], null]);
            }
        });
        if (voiceChart && voiceChart.timeline) {
            voiceChart.timeline.setData(voice.pace, null, voice.pitch);
        }
    }

    // The board dropped ("offline": the live process paused the talk) or is
    // back ("online"). Offline: a red toast, without a cross, until it is back,
    // and the session fetched again so the talk shows paused. Back: that toast
    // goes and a short one says so; only after a drop (the state also comes on
    // every connect).
    function showBoardStatus(state) {
        if (state === "offline") {
            if (!boardToast) {
                boardToast = window.showToast(
                    "The board disconnected, so the talk is paused. Waiting for the board\u2026",
                    "error", {sticky: true, dismissible: false});
            }
            holdButtons();
            if (!finishing) {
                refresh();
            }
            return;
        }
        if (!boardToast) {
            return;
        }
        boardToast.close();
        boardToast = null;
        holdButtons();
        window.showToast("The board is connected again. Resume the talk when you're ready.", "success");
    }

    // While the board is away or the screen reconnects (their toasts are up):
    // Start talk off, and Resume off (the pause button, while the talk is
    // paused). Back: on again. Run after anything that turns the buttons on
    // (show, a command's reply, End talk) and when either state changes.
    function holdButtons() {
        var away = Boolean(boardToast || connectionToast);
        startButtons.forEach(function (button) {
            button.disabled = away;
        });
        if (openTalk && openTalk.status === "PAUSED" && !ending) {
            pauseButton.disabled = away;
        }
    }

    // One board sample (the "board" channel): the header's board level (each
    // dot 0 to 100% along its track for -COP_MAX to +COP_MAX mm, held at the
    // ends) and the dart charts.
    function showBoard(data) {
        boardLevels.forEach(function (level) {
            [["x", data.cop_x], ["y", data.cop_y]].forEach(function (axis) {
                var share = Math.max(-1, Math.min(1, axis[1] / COP_MAX));
                level.querySelector("[data-cop=" + axis[0] + "]").style.left = (50 + share * 50) + "%";
            });
            level.hidden = false;
            level.dataset.state = "on";
        });
        clearTimeout(boardQuiet);
        boardQuiet = setTimeout(function () {
            boardLevels.forEach(function (level) {
                level.dataset.state = "off";
            });
        }, 1000);
        tiltCharts.forEach(function (chart) {
            if (chart.polarChart) {
                chart.polarChart.addPoint(data.roll, data.pitch);
            }
        });
    }

    function showVoice(data) {
        if (voice.talkId !== data.talk_id) {
            resetVoice(data.talk_id);
        }
        if (data.pace !== null) {
            voice.pace.push([data.t, data.pace]);
        }
        if (data.pitch !== null) {
            voice.pitch.push([data.t, data.pitch]);
        }
        voice.endAt = Date.parse(data.end_at);
        if (voiceChart && voiceChart.timeline) {
            voiceChart.timeline.setData(voice.pace, null, voice.pitch);
        }
        updateCard(paceCard, data.pace, data.speaking_rate === null ? "\u2013" : data.speaking_rate.toFixed(1) + " syl/s",
                   ["Too slow", "On pace", "Too fast"]);
        updateCard(pitchCard, data.pitch, data.f0_range === null ? "\u2013" : Math.round(data.f0_range) + " Hz",
                   ["Flat", "Lively", "Too varied"]);
        updateTimes();
    }

    // One stability window: the "Stability now" card. A value the window
    // couldn't measure shows as a dash, its tile untinted.
    function showStability(data) {
        var score = data.stability_score;
        document.getElementById("live-stability-score").textContent = score === null ? "\u2013" : Math.round(score);
        var status = document.getElementById("live-stability-status");
        status.textContent = STABILITY_WORDS[data.level] || "Waiting";
        status.classList.toggle("good", data.level === "good");
        status.classList.toggle("warn", data.level === "medium");
        status.classList.toggle("bad", data.level === "bad");
        document.getElementById("live-stability-meta").textContent =
            "Session average " + (data.session_average === null ? "\u2013" : Math.round(data.session_average)) +
            " \u00b7 best " + (data.session_best === null ? "\u2013" : Math.round(data.session_best));
        STABILITY_TILES.forEach(function (tile) {
            var measure = data.measures[tile[0]];
            var value = document.getElementById(tile[1]);
            value.textContent = measure.value === null ? "\u2013" : measure.value.toFixed(tile[2]);
            ["good", "medium", "bad"].forEach(function (level) {
                value.parentElement.classList.toggle(level, measure.level === level);
            });
        });
        stabilityEndAt = Date.parse(data.end_at);
        updateTimes();
    }

    // A voice card: the score (-10 to +10) places its
    // dot (--score), with the raw value and a word for it: low, fine
    // (-5 to +5), high.
    function updateCard(card, score, raw, words) {
        if (!card || score === null) {
            return;
        }
        card.style.setProperty("--score", score);
        card.querySelector(".voice-measure-score").textContent = (score > 0 ? "+" : "") + score.toFixed(1);
        card.querySelector(".voice-measure-raw").textContent = raw;
        var status = card.querySelector(".live-status");
        var fine = Math.abs(score) <= 5;
        status.textContent = score < -5 ? words[0] : fine ? words[1] : words[2];
        status.classList.toggle("good", fine);
        status.classList.toggle("warn", !fine);
    }

    // The voice and stability cards' "Updated 3 s ago", each from when its
    // last window ended; untouched until its first window.
    function updateTimes() {
        [[voiceUpdated, voice.endAt], [stabilityUpdated, stabilityEndAt]].forEach(function (line) {
            if (!line[0] || line[1] === null) {
                return;
            }
            var seconds = Math.max(0, Math.round((Date.now() - line[1]) / 1000));
            line[0].textContent = "Updated " + seconds + " s ago";
        });
    }
    setInterval(updateTimes, 1000);

    // The talk's recording starts: a new recorder on the mic.
    function startRecording(talkId) {
        if (typeof MediaRecorder === "undefined" || !stream) {
            return;  // no recorder in this browser: the server's recording is used
        }
        var media = new MediaRecorder(stream);
        var chunks = [];
        media.addEventListener("dataavailable", function (event) {
            if (event.data.size) {
                chunks.push(event.data);
            }
        });
        // A chunk a second, so a long talk isn't one buffer at the end.
        media.start(1000);
        recorder = {talkId: talkId, media: media, chunks: chunks};
    }

    // The talk going on's recording, stopped: a promise of
    // {blob, name} (the file to send), or null with none recorded here.
    function stopRecording() {
        if (!openTalk) {
            return Promise.resolve(null);
        }
        if (kept && kept.talkId === openTalk.id) {
            return Promise.resolve(kept);
        }
        if (!recorder || recorder.talkId !== openTalk.id) {
            return Promise.resolve(null);
        }
        var stopping = recorder;
        recorder = null;
        return new Promise(function (resolve) {
            stopping.media.addEventListener("stop", function () {
                var type = stopping.media.mimeType || "audio/webm";
                var extension = type.indexOf("mp4") !== -1 ? "m4a" : type.indexOf("ogg") !== -1 ? "ogg" : "webm";
                kept = {talkId: stopping.talkId, blob: new Blob(stopping.chunks, {type: type}),
                        name: "talk." + extension};
                resolve(kept);
            }, {once: true});
            stopping.media.stop();
        });
    }

    // The request body with the recording in "audio", or null without one.
    function recordingBody() {
        return stopRecording().then(function (recording) {
            if (!recording) {
                return null;
            }
            var body = new FormData();
            body.append("audio", recording.blob, recording.name);
            return body;
        });
    }

    // ok(reply), when given, runs on the live process's ok, before the refresh.
    // fields: more keys for the message (start_talk takes the difficulty).
    function command(button, type, failed, ok, fields) {
        showMessage("");
        button.disabled = true;
        var sent = send(type, function (reply) {
            button.disabled = false;
            holdButtons();
            if (reply.type !== "ok") {
                showMessage(reply.detail || failed);
                return;
            }
            if (ok) {
                ok(reply);
            }
            refresh();
        }, fields);
        if (!sent) {
            button.disabled = false;
        }
    }

    startButtons.forEach(function (button) {
        button.addEventListener("click", function () {
            command(button, "start_talk", "Couldn't start the talk.", function (reply) {
                startRecording(reply.talk.id);
            });
        });
    });

    pauseButton.addEventListener("click", function () {
        if (openTalk && openTalk.status === "PAUSED") {
            command(pauseButton, "resume_talk", "Couldn't resume the talk.", function () {
                if (recorder && recorder.media.state === "paused") {
                    recorder.media.resume();
                }
            });
        } else {
            command(pauseButton, "pause_talk", "Couldn't pause the talk.", function () {
                if (recorder && recorder.media.state === "recording") {
                    recorder.media.pause();
                }
                breakVoiceLine();
            });
        }
    });

    // Asks the live process what the board is in (get_board) and shows it in the
    // dropdowns. Nothing is shown when the session has no board.
    function askBoard() {
        if (!live.channel || live.channel.readyState !== "open") {
            return;
        }
        send("get_board", function (reply) {
            if (reply.type === "ok") {
                boardSettings = reply.board;
                modeSelect.value = reply.board.mode;
                difficultySelect.value = String(reply.board.difficulty);
            }
        });
    }

    // The board's mode and difficulty: each is sent on the control channel the
    // moment it changes (set_mode, set_difficulty), and the board has it at once;
    // a refusal puts the dropdown back. They sit in the session header, which is
    // hidden while a talk goes on, so the difficulty can't change during one.
    var boardSettings = {mode: modeSelect.value, difficulty: Number(difficultySelect.value)};
    [[modeSelect, "set_mode", "mode", false], [difficultySelect, "set_difficulty", "difficulty", true]]
        .forEach(function (entry) {
            var select = entry[0], type = entry[1], key = entry[2], isNumber = entry[3];
            select.addEventListener("change", function () {
                showMessage("");
                select.disabled = true;
                var sent = send(type, function (reply) {
                    select.disabled = false;
                    if (reply.type === "ok") {
                        boardSettings[key] = reply.board[key];
                    } else {
                        showMessage(reply.detail || "Couldn't change the board.");
                        select.value = boardSettings[key];
                    }
                }, {value: isNumber ? Number(select.value) : select.value});
                if (!sent) {
                    select.disabled = false;
                    select.value = boardSettings[key];
                }
            });
        });

    // End talk: over HTTP, not the channel (the talk is finished in Django,
    // which then stops its recording in the live process).
    endButton.addEventListener("click", function () {
        if (!openTalk) {
            return;
        }
        showMessage("");
        endButton.disabled = true;
        pauseButton.disabled = true;
        // The talk's clock stops at once; the request (with the upload) goes on behind it.
        ending = true;
        clearInterval(clockTimer);
        talkStatus.textContent = "Ending\u2026";
        var url = openTalk.finish_url;
        recordingBody()
            .then(function (body) {
                return fetch(url, {
                    method: "POST",
                    headers: {"Accept": "application/json", "X-CSRFToken": csrfToken},
                    body: body || undefined,
                });
            })
            .then(function (response) {
                if (!response.ok) {
                    return response.json().catch(function () {
                        return {};
                    }).then(function (data) {
                        throw new Error((data.errors && data.errors.__all__ && data.errors.__all__[0])
                            || "Couldn't end the talk.");
                    });
                }
                kept = null;  // sent and stored
                return refresh();
            })
            .catch(function (error) {
                ending = false;
                showMessage(error.message);
                // The talk as it really is: its clock goes on.
                refresh();
            })
            .finally(function () {
                ending = false;
                endButton.disabled = false;
                pauseButton.disabled = false;
                holdButtons();
            });
    });

    // Finish session (either header): the confirm dialog sends the talk's
    // recording with it, if a talk is going on and recorded here.
    document.querySelectorAll("#session-finish, #talk-finish-session").forEach(function (button) {
        button.confirmBody = recordingBody;
        // Optimistic: finished on the screen right away.
        button.confirmStart = function () {
            finishing = true;
            clearInterval(clockTimer);
            clearTimeout(retryTimer);
            showMessage("");
            // The session header reads data-ended-at every second: the session's clock stops.
            var now = new Date().toISOString();
            document.querySelectorAll("[data-session-elapsed]").forEach(function (element) {
                element.dataset.endedAt = now;
            });
            views.forEach(function (view) {
                view.hidden = view.dataset.liveView !== "session";
            });
            sessionHeader.hidden = false;
            talkHeader.hidden = true;
            sessionStatus.textContent = "Finished";
            sessionStatus.classList.replace("session-header-status-live", "session-header-status-finished");
            sessionActions.hidden = true;
        };
        // The request failed: its error, and the screen as it really is.
        button.confirmFailed = function (text) {
            finishing = false;
            document.querySelectorAll("[data-session-elapsed]").forEach(function (element) {
                delete element.dataset.endedAt;
            });
            sessionStatus.textContent = "Live";
            sessionStatus.classList.replace("session-header-status-finished", "session-header-status-live");
            sessionActions.hidden = false;
            showMessage(text);
            refresh();
            if (!live.connection || live.connection.connectionState !== "connected") {
                retry();
            }
        };
    });

    // The mic level: its loudness (RMS) many times a second, on a log scale so
    // quiet speech shows too, as the height of the three bars, each a little
    // different so they jump rather than move together. Flat and grey ("off")
    // while the audio doesn't reach the server.
    function startMicLevel() {
        var AudioContextClass = window.AudioContext || window.webkitAudioContext;
        if (!AudioContextClass || !micLevels.length) {
            return;
        }
        micAudio = new AudioContextClass();
        var analyser = micAudio.createAnalyser();
        analyser.fftSize = 512;
        micAudio.createMediaStreamSource(stream).connect(analyser);
        var samples = new Float32Array(analyser.fftSize);
        // Browsers may start it suspended until the page is used: resume on the first click too.
        micAudio.resume().catch(function () {});
        document.addEventListener("click", function () {
            micAudio.resume().catch(function () {});
        }, {once: true});
        micLevels.forEach(function (element) {
            element.hidden = false;
        });

        function draw() {
            analyser.getFloatTimeDomainData(samples);
            var sum = 0;
            for (var i = 0; i < samples.length; i++) {
                sum += samples[i] * samples[i];
            }
            var rms = Math.sqrt(sum / samples.length);
            var on = live.state === "connected" && !finishing
                && !(openTalk && openTalk.status === "PAUSED");
            // -60 dB (silence) to -10 dB (loud speech) as 0 to 1.
            var level = Math.min(1, Math.max(0, (20 * Math.log10(rms + 1e-6) + 60) / 50));
            micLevels.forEach(function (element) {
                element.dataset.state = on ? "on" : "off";
                element.querySelectorAll(".mic-level-bar").forEach(function (bar, index) {
                    var height = on ? Math.max(0.15, level * [0.7, 1, 0.85][index] * (0.85 + Math.random() * 0.3)) : 0.15;
                    bar.style.setProperty("--level", Math.min(1, height));
                });
            });
            requestAnimationFrame(draw);
        }
        draw();
    }

    setState("connecting", "Connecting…");
    navigator.mediaDevices.getUserMedia({
        audio: {echoCancellation: false, noiseSuppression: false, autoGainControl: false},
        video: false,
    })
        .then(function (mic) {
            stream = mic;
            startMicLevel();
            connect();
        })
        .catch(function (error) {
            console.warn(error);
            stop("No microphone: allow it for this site and reload the page.");
        });

    window.addEventListener("pagehide", function () {
        clearTimeout(retryTimer);
        attempt += 1;
        closePeer();
        if (stream) {
            stream.getTracks().forEach(function (track) {
                track.stop();
            });
        }
        if (micAudio) {
            micAudio.close();
        }
    });
});
