// Toasts (web/components/toasts.html): each closes with its cross, and by
// itself after a few seconds unless the mouse is over it.
//
// Scripts make the same toasts with
//   var toast = window.showToast("The board is back.", "success")
//   var toast = window.showToast("Waiting for the board.", "error", {sticky: true, dismissible: false})
//   toast.close()
// level: a level with a template in toasts.html ("error", "warning",
// "success"). A sticky toast doesn't go by itself: it stays until its cross
// or close(). dismissible false: no cross either, only close() takes it away.
(function () {
    var LIFETIME_MS = 6000;

    // A toast's cross and its timer (none when sticky); returns its close().
    function setUp(toast, sticky) {
        var timer = null;

        function start() {
            if (!sticky) {
                timer = setTimeout(close, LIFETIME_MS);
            }
        }

        function close() {
            clearTimeout(timer);
            var stack = toast.parentElement;
            toast.remove();
            if (stack && !stack.children.length) {
                stack.remove();
            }
        }

        var cross = toast.querySelector("[data-toast-close]");
        if (cross) {
            cross.addEventListener("click", close);
        }
        toast.addEventListener("mouseenter", function () { clearTimeout(timer); });
        toast.addEventListener("mouseleave", start);
        start();
        return close;
    }

    window.showToast = function (text, level, options) {
        var template = document.querySelector('[data-toast-template="' + level + '"]');
        var toast = template.content.firstElementChild.cloneNode(true);
        toast.querySelector(".toast-text").textContent = text;
        if (options && options.dismissible === false) {
            toast.querySelector("[data-toast-close]").remove();
        }
        var stack = document.querySelector(".toast-stack");
        if (!stack) {
            stack = document.createElement("div");
            stack.className = "toast-stack";
            stack.setAttribute("role", "status");
            stack.setAttribute("aria-live", "polite");
            document.body.append(stack);
        }
        stack.append(toast);
        return {close: setUp(toast, Boolean(options && options.sticky))};
    };

    document.addEventListener("DOMContentLoaded", function () {
        document.querySelectorAll(".toast-stack [data-toast]").forEach(function (toast) {
            setUp(toast, false);
        });
    });
})();
