"use strict";
(() => {
    function element(id) {
        const found = document.getElementById(id);
        if (!found)
            throw new Error(`Missing viewer element: ${id}`);
        return found;
    }
    const replay = JSON.parse(element("replay-data").textContent);
    const column = element("column");
    const cutoff = element("cutoff");
    const detector = element("detector");
    const examples = element("cases");
    const limits = { combined: replay.textureThreshold, gap: replay.gapThreshold, step: replay.threshold };
    const reference = element("reference");
    const play = element("play");
    const previous = element("previous");
    const next = element("next");
    const scan = element("scan");
    const chart = element("chart");
    let sample = replay.cases[0];
    let index = 0;
    let timer;
    let restartOnPlay = true;
    let chartMax = 100;
    function mode() {
        return detector.value;
    }
    function chartScore(i) {
        if (mode() === "step")
            return sample.steps[i];
        if (mode() === "gap")
            return sample.gaps[i];
        return sample.steps[i] <= 1
            ? sample.textures[i] / limits.combined
            : sample.gaps[i] / replay.gapThreshold;
    }
    function write(id, value) {
        element(id).textContent = String(value);
    }
    function attributes(id, values) {
        const node = element(id);
        for (const [name, value] of Object.entries(values))
            node.setAttribute(name, String(value));
    }
    function chartX(i) {
        return 2 + (296 * i) / (sample.steps.length - 1);
    }
    function chartY(score) {
        return 67 - (62 * score) / chartMax;
    }
    function drawChart() {
        const combined = mode() === "combined";
        const useGap = mode() === "gap";
        const scores = sample.steps.map((_, i) => chartScore(i));
        const limit = combined ? 1 : Number(cutoff.value);
        chartMax = combined ? Math.max(2, Math.ceil(Math.max(...scores)))
            : useGap ? Math.max(20, 10 * Math.ceil(Math.max(limit, ...scores) / 10)) : 11;
        write("chart-title", combined ? "Signal relative to cutoff" : useGap ? "CT gap contrast" : "Step size");
        write("chart-scale", combined ? `0 to ${chartMax}×` : useGap ? `0 to ${chartMax}%` : "0 to 11 px");
        write("series-label", combined ? "Signal" : useGap ? "Contrast" : "Step");
        write("cutoff-label", combined ? "Texture cutoff" : "Alert threshold");
        write("threshold-help", combined
            ? "Texture scores apply to 0 and 1 px steps. Larger moves use a fixed 10% CT gap cutoff. On the chart, 1× triggers an alert."
            : useGap
                ? "Alerts fire when a dark gap persists in nearby CT columns or slices and reaches this contrast."
                : "Alerts fire when a single vertical step reaches this many pixels.");
        attributes("signal", { points: scores.map((score, i) => `${chartX(i)},${chartY(score)}`).join(" ") });
        attributes("limit", { y1: chartY(limit), y2: chartY(limit) });
    }
    function verdictAt(before, after) {
        if (index === 0)
            return {
                state: "seed", title: "Starting point",
                text: `The tracker starts on sheet ${after}. Advance one column to see its first decision.`,
            };
        if (!before || !after)
            return {
                state: "unlabeled", title: "Unlabeled point",
                text: "One of these two pixels has no hand label, so the crossing is undetermined.",
            };
        const texture = mode() === "combined" && sample.steps[index] <= 1;
        const gap = mode() === "gap" || (mode() === "combined" && !texture);
        const score = texture ? sample.textures[index] : gap ? sample.gaps[index] : sample.steps[index];
        const limit = mode() === "combined" && gap ? replay.gapThreshold : limits[mode()];
        const alert = score >= limit;
        const relation = alert ? "meets" : "falls below";
        let evidence = texture
            ? `The CT texture score of ${score.toFixed(2)} ${relation} the ${limit}/100 cutoff.`
            : gap
                ? `The ${score.toFixed(2)}% gap contrast ${relation} the ${limit}% threshold.`
                : `The ${score}-pixel step ${relation} the ${limit}-pixel threshold.`;
        if (mode() === "gap" && sample.steps[index] < 2) {
            evidence = "There is no interior pixel between the tracker rows, so the gap score is zero.";
        }
        if (before !== after)
            return {
                state: alert ? "caught" : "missed", title: alert ? "Jump caught" : "Jump missed",
                text: `The tracker crosses onto sheet ${after}. ${evidence}`,
            };
        if (alert)
            return {
                state: "false_alarm", title: "False alarm",
                text: `Both points lie on sheet ${after}. ${evidence}`,
            };
        return {
            state: "same_sheet", title: after === sample.labels[0] ? "On the starting sheet" : "On the other sheet",
            text: `Both points lie on sheet ${after}. ${evidence}`,
        };
    }
    function updatePlayButton() {
        write("play-text", timer !== undefined ? "Pause" : restartOnPlay ? "Replay" : "Play");
        element("play-icon").classList.toggle("pause", timer !== undefined);
    }
    function pause() {
        if (timer !== undefined)
            window.clearInterval(timer);
        timer = undefined;
        updatePlayButton();
    }
    function drawCursor() {
        const x = sample.start + index;
        const y = sample.ys[index];
        const step = sample.steps[index];
        const after = sample.labels[index];
        const before = sample.labels[Math.max(0, index - 1)];
        const limit = Number(cutoff.value);
        const texture = mode() === "combined" && step <= 1;
        const score = chartScore(index);
        const verdict = verdictAt(before, after);
        const points = sample.ys.slice(0, index + 1)
            .map((row, i) => `${sample.start + i + 0.5},${row + 0.5}`).join(" ");
        attributes("trace", { points });
        attributes("trace-back", { points });
        attributes("point", { cx: x + 0.5, cy: y + 0.5, r: 1.25 * sample.view[2] / 168 });
        attributes("cursor", { x1: x + 0.5, x2: x + 0.5, y1: sample.view[1], y2: sample.view[1] + sample.view[3] });
        attributes("chart-cursor", { x1: chartX(index), x2: chartX(index) });
        attributes("chart-point", { cx: chartX(index), cy: chartY(score) });
        column.value = String(x);
        column.setAttribute("aria-valuetext", `Column ${x}. ${verdict.title}.`);
        write("column-value", x);
        write("position", `Column ${x}`);
        write("cutoff-value", mode() === "combined" ? `${limit}/100` : mode() === "gap" ? `${limit}%` : `${limit} px`);
        cutoff.setAttribute("aria-valuetext", element("cutoff-value").textContent);
        write("verdict", verdict.title);
        element("verdict").dataset.state = verdict.state;
        write("explanation", verdict.text);
        write("label-change", index === 0 ? String(after) : `${before} → ${after}`);
        write("step-value", index === 0 ? "Seed" : `${step} px`);
        write("signal-name", texture ? "CT texture" : "CT gap");
        write("gap-value", index === 0 ? "Seed" : texture ? `${sample.textures[index].toFixed(2)}/100` : `${sample.gaps[index].toFixed(2)}%`);
        write("scan-desc", `CT section ${sample.section}, column ${x}, row ${y}. ${verdict.text}`);
        previous.disabled = index === 0;
        next.disabled = index === sample.ys.length - 1;
        updatePlayButton();
    }
    function goTo(i, restart = false) {
        pause();
        index = Math.max(0, Math.min(sample.ys.length - 1, i));
        restartOnPlay = restart || index === sample.ys.length - 1;
        drawCursor();
    }
    function showLabels() {
        element("mask-image").setAttribute("visibility", reference.checked ? "visible" : "hidden");
        element("start-key").hidden = !reference.checked;
        element("other-key").hidden = !reference.checked || sample.other === null;
    }
    function chooseCase(caseIndex) {
        sample = replay.cases[caseIndex];
        examples.value = String(caseIndex);
        const stop = sample.start + sample.ys.length - 1;
        write("section-num", sample.section);
        write("source-cube", sample.cube);
        const source = element("source-files");
        source.href = new URL(`../${sample.cube}/`, source.href).href;
        write("first-sheet", `Sheet ${sample.labels[0]}`);
        write("second-sheet", sample.other === null ? "" : `Sheet ${sample.other}`);
        write("span-caption", `Columns ${sample.start} to ${stop}`);
        column.min = String(sample.start);
        column.max = String(stop);
        scan.setAttribute("viewBox", sample.view.join(" "));
        attributes("ct-image", { href: sample.image });
        attributes("mask-image", { href: sample.mask });
        attributes("seed", { cx: sample.start + 0.5, cy: sample.ys[0] + 0.5, r: 0.9 * sample.view[2] / 168 });
        drawChart();
        showLabels();
        goTo(sample.focus - sample.start, true);
    }
    for (const [i, example] of replay.cases.entries()) {
        const group = replay.fresh.includes(example.cube) ? "fresh-cases" : "dev-cases";
        element(group).append(new Option(example.title, String(i)));
    }
    examples.addEventListener("change", () => chooseCase(Number(examples.value)));
    column.addEventListener("input", () => goTo(Number(column.value) - sample.start));
    cutoff.addEventListener("input", () => {
        limits[mode()] = Number(cutoff.value);
        drawChart();
        drawCursor();
    });
    detector.addEventListener("change", () => {
        cutoff.max = mode() === "step" ? "11" : "100";
        cutoff.value = String(limits[mode()]);
        drawChart();
        drawCursor();
    });
    reference.addEventListener("change", showLabels);
    previous.addEventListener("click", () => goTo(index - 1));
    next.addEventListener("click", () => goTo(index + 1));
    element("event").addEventListener("click", () => goTo(sample.focus - sample.start, true));
    play.addEventListener("click", () => {
        if (timer !== undefined) {
            pause();
            return;
        }
        if (restartOnPlay)
            index = 0;
        restartOnPlay = false;
        timer = window.setInterval(() => {
            index += 1;
            if (index >= sample.ys.length - 1) {
                restartOnPlay = true;
                pause();
            }
            else if (index === sample.focus - sample.start) {
                pause();
            }
            drawCursor();
        }, 100);
        drawCursor();
    });
    scan.addEventListener("click", (event) => {
        const rect = scan.getBoundingClientRect();
        const x = sample.view[0] + ((event.clientX - rect.left) / rect.width) * sample.view[2];
        goTo(Math.floor(x) - sample.start);
    });
    chart.addEventListener("click", (event) => {
        const rect = chart.getBoundingClientRect();
        const chartPosition = 300 * (event.clientX - rect.left) / rect.width;
        goTo(Math.round((chartPosition - 2) / 296 * (sample.ys.length - 1)));
    });
    document.querySelector(".method-link").addEventListener("click", () => {
        element("method").open = true;
    });
    document.addEventListener("visibilitychange", () => {
        if (document.hidden)
            pause();
    });
    function resultGroup(body, name, regions) {
        const sum = (read) => regions.reduce((acc, r) => acc + read(r), 0);
        const names = { step: "Step size", gap: "CT gap", combined: "CT gap + texture" };
        for (const id of ["step", "gap", "combined"]) {
            const row = document.createElement("tr");
            if (id === "step") {
                const heading = document.createElement("th");
                heading.scope = "row";
                heading.rowSpan = 3;
                heading.textContent = name;
                row.append(heading);
                row.className = "start-group";
            }
            const method = document.createElement("th");
            method.scope = "row";
            method.className = "method-name";
            method.textContent = names[id];
            row.append(method);
            const small = [0, 1].map(i => {
                const catches = id === "combined" ? sum(r => r.combined_by_small_step[i].tp) : 0;
                const total = sum(r => r.combined_by_small_step[i].tp + r.combined_by_small_step[i].fn);
                return `${catches}/${total}`;
            });
            const all = sum(r => r.counts[id].tp);
            const total = all + sum(r => r.counts[id].fn);
            const cells = [...small, `${all}/${total}`, sum(r => r.counts[id].fp).toLocaleString("en-US")];
            if (id === "combined")
                row.classList.add("texture-row");
            for (const value of cells) {
                const td = document.createElement("td");
                td.textContent = value;
                row.append(td);
            }
            element(body).append(row);
        }
    }
    element("development-head").append(element("result-head").firstElementChild.cloneNode(true));
    const fresh = replay.regions.filter(r => replay.fresh.includes(r.cube));
    for (const [i, region] of replay.regions.entries()) {
        const body = replay.fresh.includes(region.cube) ? "results-body" : "development-body";
        resultGroup(body, `Test ${String.fromCharCode(65 + i)}`, [region]);
    }
    resultGroup("results-body", "C + D", fresh);
    const added = fresh.reduce((s, r) => s + r.counts.combined.tp - r.counts.gap.tp, 0);
    const extra = fresh.reduce((s, r) => s + r.counts.combined.fp - r.counts.gap.fp, 0);
    const small = fresh.reduce((s, r) => s + r.combined_by_small_step.reduce((n, c) => n + c.tp + c.fn, 0), 0);
    const scored = fresh.reduce((s, r) => s + r.scored, 0).toLocaleString("en-US");
    write("validation-summary", `Texture recovered ${added} of ${small} zero- and one-pixel crossings and added ${extra} false alarms to CT gap across ${scored} labeled steps.`);
    cutoff.value = String(replay.textureThreshold);
    chooseCase(replay.cases.findIndex(c => c.title === "Test B · 1 px"));
})();
