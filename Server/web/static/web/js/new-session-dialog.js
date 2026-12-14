// New session dialog.
//
// Opens with a button id="new-session-open"; closes with Escape, Cancel, the
// cross or a click on the backdrop. Closing resets it.
// User search: from 2 characters it asks the server (data-speakers-url,
// web:invite_suggestions with own=1) for the trainer's own users whose name or email
// contains what you typed, 200ms after the last keystroke, and cancels a
// request that is no longer needed. Arrow keys move through the list, Enter
// or a click picks one, Escape closes the list. A picked user replaces the
// search field until Change; the checkbox then names their phone.
// Now / Later: Later shows the date and time and the button says Save; Now
// shows the Board dropdown instead and the button says Start. The picker is
// in local time; the form sends scheduled_at as UTC (toISOString).
// Board: each time Now shows, the free online boards are asked for
// (data-boards-url, web:boards?status=online) and picked like the user: a
// field with a list under it, arrow keys and Enter or a click to pick, the
// picked one in its place until Change. Up to SEARCH_FROM - 1 (4): the list
// opens on a click with all of them. More: it opens as you type, asking
// web:boards with ?q= (part of the name or studio). None: "No free online boards" and Start stays off. A board is
// required to start; the chosen one is in the hidden board_id.
// Start / Save post the form to web:sessions. On success Start then starts the
// new session: it posts the board to live_url from the answer
// (web:session_live) and opens the live screen. If that fails (the board went
// offline or was taken meanwhile) the error shows under Board, the list
// reloads, and the dialog goes on as that session's Start, so trying again
// doesn't make a second one. Save reloads the page (with the toast). Errors
// show under their field and the dialog stays open.
// Edit mode: a button with data-edit-session (the session's URL) opens the
// same dialog as "Edit session" with the row's user (fixed, no Change), phone
// choice and time filled in. Save sends the form as a PATCH to that URL (with
// the CSRF token in X-CSRFToken); "Now" there removes the schedule and, with
// data-live-url, Start then starts it on the board. With data-start (the
// Start buttons of a session that hasn't started) it opens as "Start session"
// with Now chosen. Closing puts it back to a new session.
// Fixed user: with data-speaker-id (and -first-name, -last-name, -email) on
// the dialog itself, as on a speaker's page, the open button picks that user
// (no Change) each time it opens.
document.addEventListener("DOMContentLoaded", function () {
    var dialog = document.getElementById("new-session-dialog");
    if (!dialog) {
        return;
    }
    var opener = document.getElementById("new-session-open");
    var title = document.getElementById("new-session-title");
    var titleText = title.textContent;
    var intro = document.getElementById("new-session-intro");
    var introText = intro.textContent;
    var token = dialog.querySelector("[name=csrfmiddlewaretoken]").value;
    var editUrl = null;  // the session's URL while editing, else null
    var liveUrl = null;  // its web:session_live while editing, where Start posts the board
    var form = dialog.querySelector("form");
    var search = document.getElementById("new-session-search");
    var input = document.getElementById("new-session-speaker");
    var list = document.getElementById("new-session-suggestions");
    var hint = document.getElementById("new-session-speaker-hint");
    var speakerField = document.getElementById("new-session-speaker-field");
    var speakerError = document.getElementById("new-session-speaker-error");
    var speakerId = document.getElementById("new-session-speaker-id");
    var picked = document.getElementById("new-session-picked");
    var change = document.getElementById("new-session-change");
    var phone = document.getElementById("new-session-phone");
    var phoneLabel = phone.closest("label").querySelector(".checkbox-label");
    var phoneLabelText = phoneLabel.textContent;
    var timeField = document.getElementById("new-session-time-field");
    var time = document.getElementById("new-session-time");
    var timeError = document.getElementById("new-session-time-error");
    var scheduledAt = document.getElementById("new-session-scheduled-at");
    var generalError = document.getElementById("new-session-error");
    var submit = document.getElementById("new-session-submit");
    var speakersUrl = dialog.dataset.speakersUrl;
    var boardField = document.getElementById("new-session-board-field");
    var boardHint = document.getElementById("new-session-board-hint");
    var boardError = document.getElementById("new-session-board-error");
    var boardsUrl = dialog.dataset.boardsUrl;
    var boardsRequest = null;  // AbortController of the boards request in flight
    var boardSearch = document.getElementById("new-session-board-search");
    var boardQuery = document.getElementById("new-session-board-query");
    var boardList = document.getElementById("new-session-board-suggestions");
    var boardId = document.getElementById("new-session-board-id");
    var boardPicked = document.getElementById("new-session-board-picked");
    var boardChange = document.getElementById("new-session-board-change");
    var boards = [];  // the free online boards, as loaded
    var searchBoards = false;  // SEARCH_FROM or more: the list opens as you type
    var SEARCH_FROM = 5;  // this many online boards or more: the search instead of the dropdown
    var boardMatches = [];  // the boards in the search's list, in order
    var boardActive = -1;
    var boardTimer = null;
    var boardPending = null;  // AbortController of the board search in flight
    var noBoards = false;  // Now with no board to choose: Start stays off
    var MIN_LENGTH = 2;
    var DELAY_MS = 200;
    var matches = [];  // the speakers in the list, in order
    var active = -1;
    var timer = null;
    var pending = null;  // AbortController of the request in flight

    function options() {
        return list.querySelectorAll("[role=option]");
    }

    function cancelRequest() {
        clearTimeout(timer);
        if (pending) {
            pending.abort();
            pending = null;
        }
    }

    function closeList() {
        cancelRequest();
        list.hidden = true;
        list.replaceChildren();
        matches = [];
        input.setAttribute("aria-expanded", "false");
        input.removeAttribute("aria-activedescendant");
        active = -1;
    }

    function setActive(index) {
        var items = options();
        items.forEach(function (item, i) {
            item.setAttribute("aria-selected", String(i === index));
        });
        active = index;
        if (index >= 0) {
            input.setAttribute("aria-activedescendant", items[index].id);
            items[index].scrollIntoView({block: "nearest"});
        } else {
            input.removeAttribute("aria-activedescendant");
        }
    }

    function initials(speaker) {
        return ((speaker.first_name || "").charAt(0) + (speaker.last_name || "").charAt(0)).toUpperCase();
    }

    function pick(speaker) {
        closeList();
        clearErrors();
        speakerId.value = speaker.id;
        document.getElementById("new-session-picked-initials").textContent = initials(speaker);
        document.getElementById("new-session-picked-name").textContent =
            speaker.first_name + " " + speaker.last_name;
        document.getElementById("new-session-picked-email").textContent = speaker.email;
        phoneLabel.textContent = "Stream to " + speaker.first_name + "'s phone";
        search.hidden = true;
        hint.hidden = true;
        picked.hidden = false;
        change.focus();
    }

    function unpick() {
        speakerId.value = "";
        input.value = "";
        phoneLabel.textContent = phoneLabelText;
        picked.hidden = true;
        search.hidden = false;
        hint.hidden = false;
    }

    // Ask the server for the trainer's users, a moment after the last keystroke.
    function suggest() {
        var query = input.value.trim();
        cancelRequest();
        if (query.length < MIN_LENGTH) {
            closeList();
            return;
        }
        timer = setTimeout(function () {
            pending = new AbortController();
            fetch(speakersUrl + "?" + new URLSearchParams({q: query, own: "1"}), {
                headers: {"Accept": "application/json"},
                signal: pending.signal,
            })
                .then(function (response) {
                    if (!response.ok) {
                        throw new Error("Speaker search failed: " + response.status);
                    }
                    return response.json();
                })
                .then(function (data) {
                    pending = null;
                    render(data.suggestions);
                })
                .catch(function (error) {
                    if (error.name !== "AbortError") {
                        console.warn(error);
                    }
                });
        }, DELAY_MS);
    }

    function render(speakers) {
        list.replaceChildren();
        matches = speakers;
        active = -1;
        if (speakers.length === 0) {
            var empty = document.createElement("li");
            empty.className = "combobox-empty";
            empty.textContent = "None of your users match.";
            list.append(empty);
        }
        speakers.forEach(function (speaker, i) {
            var item = document.createElement("li");
            item.id = "new-session-suggestion-" + i;
            item.className = "combobox-option";
            item.setAttribute("role", "option");
            item.setAttribute("aria-selected", "false");

            var badge = document.createElement("span");
            badge.className = "avatar session-speaker-initials";
            badge.setAttribute("aria-hidden", "true");
            badge.textContent = initials(speaker);
            var text = document.createElement("span");
            text.className = "session-speaker-text";
            var name = document.createElement("strong");
            name.textContent = speaker.first_name + " " + speaker.last_name;
            var email = document.createElement("span");
            email.className = "text-meta session-speaker-email";
            email.textContent = speaker.email;
            text.append(name, email);
            item.append(badge, text);
            // mousedown, not click, so the input keeps focus.
            item.addEventListener("mousedown", function (event) {
                event.preventDefault();
                pick(speaker);
            });
            list.append(item);
        });
        list.hidden = false;
        input.setAttribute("aria-expanded", "true");
    }

    // The board picker, like the user one: a field with a list under it.
    // Up to SEARCH_FROM - 1 boards: the list opens on a click with all of them;
    // more: it opens as you type, from the server (?q=, part of the name or
    // studio). A picked board shows instead of the field until Change.
    function closeBoardList() {
        clearTimeout(boardTimer);
        if (boardPending) {
            boardPending.abort();
            boardPending = null;
        }
        boardList.hidden = true;
        boardList.replaceChildren();
        boardMatches = [];
        boardActive = -1;
        boardQuery.setAttribute("aria-expanded", "false");
        boardQuery.removeAttribute("aria-activedescendant");
    }

    function setBoardActive(index) {
        var items = boardList.querySelectorAll("[role=option]");
        items.forEach(function (item, i) {
            item.setAttribute("aria-selected", String(i === index));
        });
        boardActive = index;
        if (index >= 0) {
            boardQuery.setAttribute("aria-activedescendant", items[index].id);
            items[index].scrollIntoView({block: "nearest"});
        } else {
            boardQuery.removeAttribute("aria-activedescendant");
        }
    }

    // `focus`: to Change afterwards (a pick by hand; not when the only board is picked for you).
    function pickBoard(item, focus) {
        closeBoardList();
        boardId.value = item.id;
        document.getElementById("new-session-board-picked-name").textContent = item.name;
        document.getElementById("new-session-board-picked-studio").textContent = item.studio;
        boardSearch.hidden = true;
        boardHint.hidden = true;
        boardPicked.hidden = false;
        boardError.hidden = true;
        boardField.classList.remove("input-field-error");
        if (focus) {
            boardChange.focus();
        }
    }

    // Back to the field, empty, with the hint of the way it searches.
    function unpickBoard() {
        closeBoardList();
        boardId.value = "";
        boardQuery.value = "";
        boardPicked.hidden = true;
        boardSearch.hidden = false;
        if (searchBoards) {
            showError(boardHint, "Type part of a board's name or studio.");
        } else {
            boardHint.hidden = true;
        }
    }

    // Few boards: all of them, filtered by what was typed. Many: from the
    // server, a moment after the last keystroke; nothing until something is typed.
    function suggestBoards() {
        var query = boardQuery.value.trim().toLowerCase();
        closeBoardList();
        if (!searchBoards) {
            renderBoards(boards.filter(function (item) {
                return !query || (item.name + " " + item.studio).toLowerCase().indexOf(query) !== -1;
            }));
            return;
        }
        if (!query) {
            return;
        }
        boardTimer = setTimeout(function () {
            boardPending = new AbortController();
            fetch(boardsUrl + "?" + new URLSearchParams({status: "online", q: query}), {
                headers: {"Accept": "application/json"},
                signal: boardPending.signal,
            })
                .then(function (response) {
                    if (!response.ok) {
                        throw new Error("Board search failed: " + response.status);
                    }
                    return response.json();
                })
                .then(function (data) {
                    boardPending = null;
                    renderBoards(data.boards);
                })
                .catch(function (error) {
                    if (error.name !== "AbortError") {
                        console.warn(error);
                    }
                });
        }, DELAY_MS);
    }

    // The list, each board as the picked one shows: its icon, name and studio.
    function renderBoards(items) {
        boardList.replaceChildren();
        boardMatches = items;
        boardActive = -1;
        if (items.length === 0) {
            var empty = document.createElement("li");
            empty.className = "combobox-empty";
            empty.textContent = "No online board matches.";
            boardList.append(empty);
        }
        items.forEach(function (item, i) {
            var option = document.createElement("li");
            option.id = "new-session-board-suggestion-" + i;
            option.className = "combobox-option";
            option.setAttribute("role", "option");
            option.setAttribute("aria-selected", "false");
            var icon = document.getElementById("new-session-board-icon").cloneNode(true);
            icon.removeAttribute("id");
            var text = document.createElement("span");
            text.className = "session-speaker-text";
            var name = document.createElement("strong");
            name.textContent = item.name;
            var studio = document.createElement("span");
            studio.className = "session-speaker-email";
            studio.textContent = item.studio;
            text.append(name, studio);
            option.append(icon, text);
            // mousedown, not click, so the field keeps focus.
            option.addEventListener("mousedown", function (event) {
                event.preventDefault();
                pickBoard(item, true);
            });
            boardList.append(option);
        });
        boardList.hidden = false;
        boardQuery.setAttribute("aria-expanded", "true");
        // The field is near the bottom of the dialog: if the list would stick
        // out under it (and make the dialog scroll), it opens upwards instead.
        boardList.classList.remove("combobox-list-up");
        var room = dialog.getBoundingClientRect().bottom - boardSearch.getBoundingClientRect().bottom;
        if (boardList.offsetHeight + 8 > room) {
            boardList.classList.add("combobox-list-up");
        }
    }

    // The free online boards (only those can be started on). One: picked
    // already. None, or the request fails: the hint says so and Start stays off.
    function loadBoards() {
        if (boardsRequest) {
            boardsRequest.abort();
        }
        boardsRequest = new AbortController();
        boards = [];
        searchBoards = false;
        unpickBoard();
        boardQuery.disabled = true;
        boardQuery.placeholder = "Loading boards…";
        noBoards = true;
        submit.disabled = true;
        fetch(boardsUrl + "?" + new URLSearchParams({status: "online"}), {
            headers: {"Accept": "application/json"},
            signal: boardsRequest.signal,
        })
            .then(function (response) {
                if (!response.ok) {
                    throw new Error("boards " + response.status);
                }
                return response.json();
            })
            .then(function (data) {
                boardsRequest = null;
                if (!data.boards.length) {
                    boardQuery.placeholder = "No board";
                    showError(boardHint, "No free online boards. Turn a board on, or wait until its session ends.");
                    return;
                }
                boards = data.boards;
                searchBoards = boards.length >= SEARCH_FROM;
                // Few: a dropdown (the chevron, no typing); many: a search.
                boardSearch.classList.toggle("session-search-dropdown", !searchBoards);
                boardQuery.readOnly = !searchBoards;
                boardQuery.placeholder = searchBoards ? "Search online boards" : "Choose a board";
                boardQuery.disabled = false;
                noBoards = false;
                submit.disabled = false;
                unpickBoard();
                if (boards.length === 1) {
                    pickBoard(boards[0], false);
                }
            })
            .catch(function (error) {
                if (error.name === "AbortError") {
                    return;
                }
                boardsRequest = null;
                boardQuery.placeholder = "No board";
                showError(boardHint, "Couldn't load the boards. Close the dialog and try again.");
            });
    }

    // Now: the board, Start. Later: the time, Save. The boards load each time
    // Now shows in an open dialog.
    function updateStart() {
        var later = form.elements.start.value === "later";
        timeField.hidden = !later;
        boardField.hidden = later;
        submit.textContent = later ? "Save" : "Start";
        if (later) {
            if (boardsRequest) {
                boardsRequest.abort();
                boardsRequest = null;
            }
            noBoards = false;
            submit.disabled = false;
        } else if (dialog.open) {
            loadBoards();
        }
        if (later) {
            // The earliest choice is now, in local time ("YYYY-MM-DDTHH:MM").
            var now = new Date();
            now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
            time.min = now.toISOString().slice(0, 16);
        }
    }

    function showError(element, message) {
        element.textContent = message;
        element.hidden = false;
    }

    function clearErrors() {
        [speakerError, timeError, boardError, generalError].forEach(function (element) {
            element.hidden = true;
            element.textContent = "";
        });
        speakerField.classList.remove("input-field-error");
        timeField.classList.remove("input-field-error");
        boardField.classList.remove("input-field-error");
    }

    // Errors from the server under their field: {field: [messages]}.
    function showErrors(errors, fallback) {
        Object.keys(errors).forEach(function (name) {
            if (name === "speaker_id") {
                speakerField.classList.add("input-field-error");
                showError(speakerError, errors[name][0]);
            } else if (name === "scheduled_at") {
                timeField.classList.add("input-field-error");
                showError(timeError, errors[name][0]);
            } else if (name === "board_id") {
                boardField.classList.add("input-field-error");
                showError(boardError, errors[name][0]);
            } else {
                showError(generalError, errors[name][0]);
            }
        });
        if (!Object.keys(errors).length) {
            showError(generalError, fallback);
        }
    }

    // Starts the session on the chosen board (POST web:session_live), then
    // opens its live screen. The board taken or gone meanwhile: its error
    // under Board and the list again.
    function startSession() {
        var body = new FormData();
        body.append("board_id", boardId.value);
        fetch(liveUrl, {
            method: "POST",
            body: body,
            headers: {"Accept": "application/json", "X-CSRFToken": token},
        })
            .then(function (response) {
                return response.json().then(function (data) {
                    return {ok: response.ok, data: data};
                });
            })
            .then(function (result) {
                if (result.ok) {
                    window.location.href = result.data.live_url;
                    return;
                }
                var errors = result.data.errors || {};
                showErrors(errors, "Couldn't start the session.");
                submit.disabled = false;
                if (errors.board_id) {
                    loadBoards();
                }
            })
            .catch(function () {
                showError(generalError, "Couldn't start the session. Check your connection and try again.");
                submit.disabled = false;
            });
    }

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        closeList();
        clearErrors();
        // A datetime-local value has no time zone: the browser reads it as
        // local time, toISOString() turns it into UTC.
        scheduledAt.value = form.elements.start.value === "later" && time.value
            ? new Date(time.value).toISOString() : "";
        var now = form.elements.start.value === "now";
        if (now && noBoards) {
            return;
        }
        if (now && !boardId.value) {
            boardField.classList.add("input-field-error");
            showError(boardError, "Choose a board to start the session on.");
            return;
        }
        submit.disabled = true;
        // New: POST the form (with its CSRF token). Edit: the same fields as a
        // PATCH body; Django only reads the token from the header then.
        fetch(editUrl || form.action, editUrl ? {
            method: "PATCH",
            body: new URLSearchParams(new FormData(form)),
            headers: {"Accept": "application/json", "X-CSRFToken": token},
        } : {
            method: "POST",
            body: new FormData(form),
            headers: {"Accept": "application/json"},
        })
            .then(function (response) {
                return response.json().then(function (data) {
                    return {ok: response.ok, data: data};
                });
            })
            .then(function (result) {
                if (result.ok) {
                    if (now && !editUrl) {
                        // Created: from here on the dialog is this session's
                        // Start, so trying again doesn't create a second one.
                        editUrl = result.data.url;
                        liveUrl = result.data.live_url;
                        change.hidden = true;
                        title.textContent = "Start session";
                    }
                    if (now && liveUrl) {
                        startSession();
                    } else {
                        window.location.reload();
                    }
                    return;
                }
                showErrors(result.data.errors || {}, "Couldn't save the session.");
                submit.disabled = false;
            })
            .catch(function () {
                showError(generalError, "Couldn't save the session. Check your connection and try again.");
                submit.disabled = false;
            });
    });

    form.querySelectorAll("input[name=start]").forEach(function (radio) {
        radio.addEventListener("change", function () {
            timeError.hidden = true;
            timeField.classList.remove("input-field-error");
            updateStart();
        });
    });

    change.addEventListener("click", function () {
        unpick();
        input.focus();
    });

    dialog.querySelectorAll("[data-dialog-close], #new-session-cancel").forEach(function (button) {
        button.addEventListener("click", function () {
            dialog.close();
        });
    });

    if (opener) {
        opener.addEventListener("click", function () {
            var data = dialog.dataset;
            if (data.speakerId) {
                pick({id: data.speakerId, first_name: data.firstName, last_name: data.lastName, email: data.email});
                change.hidden = true;
            }
            dialog.showModal();
            updateStart();
            (data.speakerId ? phone : input).focus();
        });
    }

    document.querySelectorAll("[data-edit-session]").forEach(function (button) {
        button.addEventListener("click", function () {
            var data = button.dataset;
            editUrl = data.editSession;
            liveUrl = data.liveUrl || null;
            title.textContent = "start" in data ? "Start session" : "Edit session";
            intro.textContent = "Change where the feedback shows and when the session starts.";
            pick({id: "", first_name: data.firstName, last_name: data.lastName, email: data.email});
            change.hidden = true;  // the user can't be changed
            phone.checked = data.display === "BOTH";
            // A Start button: Now, whatever the schedule was.
            form.elements.start.value = data.scheduledAt && !("start" in data) ? "later" : "now";
            if (data.scheduledAt) {
                // UTC from the server, shown in local time ("YYYY-MM-DDTHH:MM").
                var local = new Date(data.scheduledAt);
                local.setMinutes(local.getMinutes() - local.getTimezoneOffset());
                time.value = local.toISOString().slice(0, 16);
            }
            dialog.showModal();
            updateStart();
            phone.focus();
        });
    });

    // A click on the dialog element itself is a click on the backdrop.
    dialog.addEventListener("click", function (event) {
        if (event.target === dialog) {
            dialog.close();
        }
    });

    dialog.addEventListener("close", function () {
        closeList();
        clearErrors();
        unpick();
        form.reset();
        // Back to a new session.
        editUrl = null;
        liveUrl = null;
        if (boardsRequest) {
            boardsRequest.abort();
            boardsRequest = null;
        }
        noBoards = false;
        boardHint.hidden = true;
        boards = [];
        searchBoards = false;
        unpickBoard();
        title.textContent = titleText;
        intro.textContent = introText;
        change.hidden = false;
        updateStart();
        submit.disabled = false;
    });

    // The board picker. Few boards, a dropdown: a click opens or closes the
    // list, and so do Arrow down, Enter or Space. Many, a search: it opens as you type.
    boardQuery.addEventListener("click", function () {
        if (!searchBoards && boards.length) {
            if (boardList.hidden) {
                suggestBoards();
            } else {
                closeBoardList();
            }
        }
    });
    boardQuery.addEventListener("input", suggestBoards);
    boardQuery.addEventListener("blur", closeBoardList);
    boardQuery.addEventListener("keydown", function (event) {
        if (!searchBoards && boards.length && boardList.hidden
            && (event.key === "ArrowDown" || event.key === "Enter" || event.key === " ")) {
            event.preventDefault();
            suggestBoards();
            return;
        }
        var count = boardMatches.length;
        if (event.key === "ArrowDown" && count) {
            event.preventDefault();
            setBoardActive((boardActive + 1) % count);
        } else if (event.key === "ArrowUp" && count) {
            event.preventDefault();
            setBoardActive(boardActive <= 0 ? count - 1 : boardActive - 1);
        } else if (event.key === "Enter") {
            // Enter picks; it never submits from the search field.
            event.preventDefault();
            if (boardActive >= 0) {
                pickBoard(boardMatches[boardActive], true);
            }
        } else if (event.key === "Escape" && !boardList.hidden) {
            // Close only the list; a second Escape closes the dialog.
            event.preventDefault();
            closeBoardList();
        }
    });

    boardChange.addEventListener("click", function () {
        unpickBoard();
        boardQuery.focus();
    });

    input.addEventListener("input", suggest);
    input.addEventListener("blur", closeList);

    input.addEventListener("keydown", function (event) {
        var count = options().length;
        if (event.key === "ArrowDown" && count) {
            event.preventDefault();
            setActive((active + 1) % count);
        } else if (event.key === "ArrowUp" && count) {
            event.preventDefault();
            setActive(active <= 0 ? count - 1 : active - 1);
        } else if (event.key === "Enter") {
            // Enter picks; it never submits from the search field.
            event.preventDefault();
            if (active >= 0) {
                pick(matches[active]);
            }
        } else if (event.key === "Escape" && !list.hidden) {
            // Close only the list; a second Escape closes the dialog.
            event.preventDefault();
            closeList();
        }
    });
});
