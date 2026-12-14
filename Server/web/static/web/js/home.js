// Home page: the Devices row. Its cards come from the boards JSON (the row's
// data-boards-url), fetched when the page loads and every REFRESH_MS, so a
// board going online, into a session or offline shows within 10 s. Each
// fetch redraws the cards (a copy of the device card <template> per board,
// by number) before Start new coaching. A failed fetch keeps the cards as
// they are; the next one tries again. While the tab is hidden nothing is
// fetched; coming back fetches straight away.
//
// Per status: online, a green badge with the Wi-Fi and last calibration;
// in session, a blue badge with the trainer and a running clock (a
// [data-session-elapsed] span); offline,
// a grey badge with the Wi-Fi and when it was last online. Dates in UTC.
document.addEventListener("DOMContentLoaded", function () {
    var row = document.querySelector("[data-home-devices]");
    var template = document.getElementById("device-card-template");
    if (!row || !template) {
        return;
    }
    var coaching = row.querySelector(".home-coaching");
    var REFRESH_MS = 10000;
    // Each status's badge: its text and tone (badge.css; null: a grey dot).
    var STATUSES = {
        online: ["Online", "success"],
        in_session: ["In session", "info"],
        offline: ["Offline", null],
    };

    function show(boards) {
        row.querySelectorAll("[data-device-card]").forEach(function (card) {
            card.remove();
        });
        boards.forEach(function (board) {
            var card = template.content.firstElementChild.cloneNode(true);
            var status = STATUSES[board.status] || STATUSES.offline;
            card.classList.add("device-card-" + board.status);
            card.querySelector("[data-device-name]").textContent = board.name;
            card.querySelector("[data-device-studio]").textContent = board.studio;
            var badge = card.querySelector("[data-device-badge]");
            badge.textContent = status[0];
            if (status[1]) {
                badge.classList.add("badge-" + status[1]);
            }
            var meta = card.querySelector("[data-device-meta]");
            if (board.status === "in_session" && board.live_session) {
                if (board.live_session.trainer) {
                    meta.append("With " + board.live_session.trainer + " · ");
                }
                if (board.live_session.started_at) {
                    var clock = document.createElement("span");
                    clock.dataset.sessionElapsed = "";
                    clock.dataset.elapsedPlain = "";
                    clock.dataset.startedAt = board.live_session.started_at;
                    meta.append(clock);
                } else {
                    meta.append("Just started");
                }
            } else {
                var info;
                if (board.status === "offline") {
                    // As Django's timesince: minutes, then hours, then days.
                    var minutes = board.last_online_at
                        ? Math.max(0, Math.floor((Date.now() - Date.parse(board.last_online_at)) / 60000)) : null;
                    var ago = minutes === null ? null
                        : minutes < 60 ? minutes + (minutes === 1 ? " minute" : " minutes")
                        : minutes < 1440 ? Math.floor(minutes / 60) + (minutes < 120 ? " hour" : " hours")
                        : Math.floor(minutes / 1440) + (minutes < 2880 ? " day" : " days");
                    info = ago === null ? "never online" : "last online " + ago + " ago";
                } else {
                    info = board.calibrated_at
                        ? "calibrated " + new Date(board.calibrated_at).toLocaleDateString(
                            "en-GB", {day: "numeric", month: "short", timeZone: "UTC"})
                        : "not calibrated yet";
                }
                meta.textContent = [board.wifi, info].filter(Boolean).join(" · ");
            }
            row.insertBefore(card, coaching);
        });
    }

    function load() {
        fetch(row.dataset.boardsUrl, {headers: {Accept: "application/json"}})
            .then(function (response) {
                if (!response.ok) {
                    throw new Error("boards " + response.status);
                }
                return response.json();
            })
            .then(function (data) {
                show(data.boards);
            })
            .catch(function () {
                // Kept as they are; the next fetch tries again.
            });
    }

    load();
    setInterval(function () {
        if (!document.hidden) {
            load();
        }
    }, REFRESH_MS);
    document.addEventListener("visibilitychange", function () {
        if (!document.hidden) {
            load();
        }
    });
});
