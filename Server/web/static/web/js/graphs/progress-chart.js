// Progress chart: a speaker's speech and stability scores over a range, one
// point per week or per session, drawn with ECharts. All the points of the range show at once; when the labels
// don't all fit, ECharts leaves some out.
// A null score is a gap: the line stops there and starts again at the next
// point (a week without talks). Stability is dashed, as everywhere.
// Each [data-progress-chart] div names the JSON script holding its config, or
// names none: then it starts empty and gets its config with setConfig.
//   div.progress.setConfig(config)   another range: redrawn from scratch
// Colours come from the CSS variables. They are read again and the chart
// redrawn whenever the theme switches (data-theme on <html>).
document.addEventListener("DOMContentLoaded", function () {
    var colors;

    function readColors() {
        var styles = getComputedStyle(document.documentElement);
        colors = {
            speech: styles.getPropertyValue("--speech").trim(),
            stability: styles.getPropertyValue("--stability").trim(),
            text: styles.getPropertyValue("--text").trim(),
            textMuted: styles.getPropertyValue("--text-muted").trim(),
            line: styles.getPropertyValue("--line").trim(),
            surface: styles.getPropertyValue("--background-raised").trim()
        };
    }
    readColors();

    var containers = document.querySelectorAll("[data-progress-chart]");

    containers.forEach(function (container) {
        var configElement = container.dataset.progressChart
            ? document.getElementById(container.dataset.progressChart) : null;
        var config = configElement ? JSON.parse(configElement.textContent) : { labels: [] };
        var chart = echarts.init(container);

        function draw() {
            var y = config.y || { min: 0, max: 100, interval: 20 };
            var labels = config.labels || [];
            var empty = !(config.speech || []).some(function (value) { return value !== null; })
                && !(config.stability || []).some(function (value) { return value !== null; });
            // One series per score, with its dots.
            function scores(name, data, color, dashed) {
                return {
                    name: name,
                    type: "line",
                    data: data || [],
                    symbol: "circle",
                    symbolSize: 7,
                    connectNulls: false,
                    itemStyle: { color: color },
                    lineStyle: { color: color, width: 2, type: dashed ? [7, 5] : "solid" },
                    z: 3
                };
            }
            chart.setOption({
                animation: false,
                // No legend here: the page shows one over the chart.
                grid: { left: 8, right: 16, top: 12, bottom: 8, containLabel: true },
                tooltip: {
                    trigger: "axis",
                    backgroundColor: colors.surface,
                    borderColor: colors.line,
                    textStyle: { color: colors.text, fontSize: 12 },
                    valueFormatter: function (value) {
                        return value === null || value === undefined ? "–" : String(Math.round(value));
                    }
                },
                xAxis: {
                    type: "category",
                    data: labels,
                    boundaryGap: false,
                    axisLine: { show: false },
                    axisTick: { show: false },
                    axisLabel: { color: colors.textMuted, fontSize: 12, hideOverlap: true }
                },
                yAxis: {
                    type: "value",
                    min: y.min,
                    max: y.max,
                    interval: y.interval,
                    axisLine: { show: false },
                    axisTick: { show: false },
                    axisLabel: { color: colors.textMuted, fontSize: 12 },
                    splitLine: { showMinLine: false, showMaxLine: false, lineStyle: { color: colors.line } }
                },
                // Nothing in the range: a line of text in the middle instead of an empty grid.
                graphic: empty ? [{
                    type: "text",
                    left: "center",
                    top: "middle",
                    style: { text: "No talks in this range", fill: colors.textMuted, fontSize: 14 }
                }] : [],
                series: [
                    scores("Speech", config.speech, colors.speech, false),
                    scores("Stability", config.stability, colors.stability, true)
                ]
            }, true);
        }
        draw();

        container.progress = {
            chart: chart,
            redraw: draw,
            setConfig: function (newConfig) {
                config = newConfig;
                draw();
            }
        };

        // Redraw at the new size whenever the div changes size.
        new ResizeObserver(function () {
            chart.resize();
        }).observe(container);
    });

    // Theme switch (light/dark): read the colours again and redraw every chart.
    new MutationObserver(function () {
        readColors();
        containers.forEach(function (container) {
            if (container.progress) {
                container.progress.redraw();
            }
        });
    }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
});
