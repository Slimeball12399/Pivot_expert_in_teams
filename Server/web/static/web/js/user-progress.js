// A speaker's page: the progress graph, its range and the detailed tables.
// The page carries the first progress data (<script id="progress-data">:
// {"progress", "graph"}), drawn as soon as the page loads. Changing the range
// asks the server for the new data (data-progress-url, JSON) and redraws the
// graph and the tables, without a reload:
// - a period (4 weeks ... All time): that period back from today
// - From or To: a range of its own; no period is chosen any more
// - Per week or session: the same range again, per the new choice
// The answer's start and end go back into From and To (per week they are
// widened to whole weeks). An error shows under the controls.
// Loaded after the progress chart's script, so the chart exists.
document.addEventListener("DOMContentLoaded", function () {
    var form = document.getElementById("progress-controls");
    var chart = document.getElementById("progress-chart");
    var dataElement = document.getElementById("progress-data");
    if (!form || !chart || !dataElement) {
        return;
    }
    var start = document.getElementById("progress-start");
    var end = document.getElementById("progress-end");
    var error = document.getElementById("progress-error");
    var rowTemplate = document.getElementById("measure-row-template");
    var request = null;  // AbortController of the request in flight

    // A measured value: fewer decimals the bigger it is; a dash for none.
    function number(value) {
        if (value === null || value === undefined) {
            return "–";
        }
        var size = Math.abs(value);
        return value.toFixed(size >= 100 ? 0 : size >= 10 ? 1 : 2);
    }

    // "8 Dec" from "2026-12-08" or an ISO time; UTC, as everywhere.
    function day(text) {
        return new Date(text).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
    }

    function show(data) {
        var progress = data.progress;
        chart.progress.setConfig(data.graph);
        start.value = progress.start;
        end.value = progress.end;

        // Which points the tables compare.
        var compare = "";
        if (progress.first) {
            var first = progress.per === "week" ? "week of " + day(progress.first.start) : "session on " + day(progress.first.date);
            var latest = progress.per === "week" ? "week of " + day(progress.latest.start) : "session on " + day(progress.latest.date);
            compare = "Start: " + first + " · Now: " + latest;
        }
        document.querySelectorAll("[data-progress-compare]").forEach(function (line) {
            line.textContent = compare;
            line.hidden = !compare;
        });

        // The tables: everything after the header row is redrawn.
        document.querySelectorAll("[data-measure-table]").forEach(function (table) {
            while (table.children.length > 1) {
                table.lastElementChild.remove();
            }
            if (!progress.first) {
                var empty = document.createElement("p");
                empty.className = "session-table-empty";
                empty.textContent = "No talks in this range.";
                table.append(empty);
                return;
            }
            progress.measures[table.dataset.measureTable].forEach(function (measure) {
                var row = rowTemplate.content.firstElementChild.cloneNode(true);
                row.querySelector("[data-field=label]").textContent = measure.label;
                row.querySelectorAll("[data-field=unit]").forEach(function (unit) {
                    unit.textContent = measure.unit;
                });
                row.querySelector("[data-field=first]").textContent = number(measure.first);
                row.querySelector("[data-field=latest]").textContent = number(measure.latest);
                var change = row.querySelector("[data-field=change]");
                change.textContent = measure.change === null ? "–"
                    : (measure.change > 0 ? "+" : measure.change < 0 ? "−" : "") + number(Math.abs(measure.change));
                // Green when the measure got meaningfully better, red when worse (its score, not the raw value).
                if (measure.improved === true) {
                    change.classList.add("score-up");
                } else if (measure.improved === false) {
                    change.classList.add("score-down");
                }
                table.append(row);
            });
        });
    }

    function load(params) {
        if (request) {
            request.abort();
        }
        request = new AbortController();
        error.hidden = true;
        fetch(form.dataset.progressUrl + "?" + new URLSearchParams(params), {
            headers: { "Accept": "application/json" },
            signal: request.signal
        }).then(function (response) {
            return response.json().then(function (data) {
                if (!response.ok) {
                    var messages = Object.values(data.errors || {}).flat();
                    throw new Error(messages[0] || "The range couldn't be loaded.");
                }
                show(data);
            });
        }).catch(function (problem) {
            if (problem.name === "AbortError") {
                return;
            }
            error.textContent = problem.message || "The range couldn't be loaded.";
            error.hidden = false;
        });
    }

    // The range as it stands: the chosen period, or From and To.
    function params() {
        var per = form.elements.per.value;
        var period = form.querySelector("[name=period]:checked");
        if (period) {
            return { per: per, period: period.value };
        }
        var range = { per: per };
        if (start.value) {
            range.start = start.value;
        }
        if (end.value) {
            range.end = end.value;
        }
        return range;
    }

    form.addEventListener("change", function (event) {
        if (event.target === start || event.target === end) {
            form.querySelectorAll("[name=period]").forEach(function (option) {
                option.checked = false;
            });
        }
        load(params());
    });

    form.addEventListener("submit", function (event) {
        event.preventDefault();
    });

    show(JSON.parse(dataElement.textContent));
});
