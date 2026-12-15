// Confirm dialog (web/components/confirm_dialog.html), one per page.
//
// Any button with data-confirm-url opens it, also one drawn after the page
// loaded (the talk rows: one listener on the document), with its data-confirm-title,
// -body and -label (default "Delete"). The red button sends
// data-confirm-method (default DELETE) to data-confirm-url with the CSRF
// token in the X-CSRFToken header. A 2xx answer reloads the page (the view's
// toast shows then), or goes to the button's data-confirm-redirect if it has
// one (deleting the session a page is about); an error shows in the dialog,
// which stays open. Closes
// with Escape, Cancel, the cross or a click on the backdrop.
// A page can give a button a body for the request: button.confirmBody, a
// function called on confirm that returns the body (e.g. FormData) or null,
// or a promise of one; the dialog waits for it, then sends. The live screen's
// Finish session uses it to send the talk's recording (live.js).
// Optimistic: a button with button.confirmStart() has it called on confirm and
// the dialog closes at once, so the page can show the result straight away
// while the request goes on; success still reloads, and a failure goes to
// button.confirmFailed(message) instead of the (closed) dialog.
// A button with button.confirmDone() has it called on success instead of the
// reload, and the dialog closes: discarding a talk redraws the talk list, so
// the live screen keeps its connection.
document.addEventListener("DOMContentLoaded", function () {
    var dialog = document.getElementById("confirm-dialog");
    if (!dialog) {
        return;
    }
    var form = dialog.querySelector("form");
    var title = document.getElementById("confirm-dialog-title");
    var body = document.getElementById("confirm-dialog-body");
    var error = document.getElementById("confirm-dialog-error");
    var confirm = document.getElementById("confirm-dialog-confirm");
    var token = form.querySelector("[name=csrfmiddlewaretoken]").value;
    var request = null;  // {url, method} of the button that opened it

    function showError(message) {
        error.textContent = message;
        error.hidden = false;
    }

    document.addEventListener("click", function (event) {
        var button = event.target.closest("[data-confirm-url]");
        if (!button) {
            return;
        }
        request = {
            url: button.dataset.confirmUrl,
            method: button.dataset.confirmMethod || "DELETE",
            button: button,
        };
        title.textContent = button.dataset.confirmTitle || "Are you sure?";
        body.textContent = button.dataset.confirmBody || "";
        confirm.textContent = button.dataset.confirmLabel || "Delete";
        error.hidden = true;
        dialog.showModal();
        // Cancel first: the safe choice gets the focus.
        document.getElementById("confirm-dialog-cancel").focus();
    });

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        error.hidden = true;
        confirm.disabled = true;
        // Kept here: closing the dialog forgets request.
        var button = request.button;
        var url = request.url;
        var method = request.method;
        var optimistic = typeof button.confirmStart === "function";

        function failed(message) {
            if (optimistic) {
                button.confirmFailed(message);
            } else {
                showError(message);
                confirm.disabled = false;
            }
        }

        Promise.resolve(button.confirmBody ? button.confirmBody() : null)
            .then(function (requestBody) {
                if (optimistic) {
                    button.confirmStart();
                    dialog.close();
                }
                return fetch(url, {
                    method: method,
                    headers: {"X-CSRFToken": token, "Accept": "application/json"},
                    body: requestBody || undefined,
                });
            })
            .then(function (response) {
                if (response.ok) {
                    if (typeof button.confirmDone === "function") {
                        dialog.close();
                        button.confirmDone();
                    } else if (button.dataset.confirmRedirect) {
                        window.location.href = button.dataset.confirmRedirect;
                    } else {
                        window.location.reload();
                    }
                    return;
                }
                return response.json().catch(function () {
                    return {};
                }).then(function (data) {
                    var errors = data.errors || {};
                    failed((errors.__all__ || ["That didn't work. Reload the page and try again."])[0]);
                });
            })
            .catch(function () {
                failed("That didn't work. Check your connection and try again.");
            });
    });

    dialog.querySelectorAll("[data-dialog-close], #confirm-dialog-cancel").forEach(function (button) {
        button.addEventListener("click", function () {
            dialog.close();
        });
    });

    // A click on the dialog element itself is a click on the backdrop.
    dialog.addEventListener("click", function (event) {
        if (event.target === dialog) {
            dialog.close();
        }
    });

    dialog.addEventListener("close", function () {
        confirm.disabled = false;
        request = null;
    });
});
