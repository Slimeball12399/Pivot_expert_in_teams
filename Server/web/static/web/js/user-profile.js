// A speaker's page: the chevron next to Start training shows
// or hides the speaker's details under the profile row.
document.addEventListener("DOMContentLoaded", function () {
    var toggle = document.getElementById("user-profile-toggle");
    var details = document.getElementById("user-profile-details");
    if (!toggle || !details) {
        return;
    }
    toggle.addEventListener("click", function () {
        var open = details.hidden;
        details.hidden = !open;
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
        toggle.setAttribute("aria-label", open ? "Hide details" : "Show details");
    });
});
