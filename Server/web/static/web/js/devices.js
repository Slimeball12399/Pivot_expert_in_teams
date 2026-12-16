// Devices page: the cards' two buttons, Calibrate and Clear fault. A click
// POSTs to the button's data-url (JSON, with the page's CSRF token) and shows
// what the server says as a toast: data-done on success, else the error's
// text (a board in a session, offline, busy, no answer). The button is off
// while the request goes on. A calibration is only started here: it goes on
// as the person tilts the board, and "Calibrated" on the card changes on the
// next load of the page.
(function () {
    var grid = document.querySelector("[data-devices]");
    if (!grid) {
        return;
    }

    grid.addEventListener("click", function (event) {
        var button = event.target.closest("[data-board-command]");
        if (!button || button.disabled) {
            return;
        }
        button.disabled = true;
        fetch(button.dataset.url, {
            method: "POST",
            credentials: "same-origin",
            headers: {"X-CSRFToken": grid.dataset.csrfToken, "Accept": "application/json"},
        }).then(function (response) {
            return response.json().then(function (data) {
                return {ok: response.ok, data: data};
            }, function () {
                return {ok: false, data: {}};
            });
        }).then(function (result) {
            if (result.ok) {
                window.showToast(button.dataset.done, "success");
                return;
            }
            var errors = result.data.errors && result.data.errors.__all__;
            window.showToast(errors ? errors[0] : "Something went wrong. Try again.", "error");
        }).catch(function () {
            window.showToast("The server can't be reached. Try again.", "error");
        }).then(function () {
            button.disabled = false;
        });
    });
})();
