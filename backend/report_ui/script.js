
const esc = v => String(v ?? "—").replace(
    /[&<>"']/g,
    c => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    }[c])
);

const data = window.NAO_REPORT_DATA || {};
const session = data.session || {};
const attempts = data.attempt_history || [];
const frames = data.facial?.frames || [];
const $ = id => document.getElementById(id);

function normalizeResult(value) {
    const result = String(value ?? "").toLowerCase();

    return ["correct", "incorrect"].includes(result)
        ? result : "unclear";
}

function averageTime(rows) {
    const times = rows
        .map(x => x.response_time)
        .filter(x => typeof x === "number"
            && Number.isFinite(x) && x >= 0);

    return times.length
        ? `${(times.reduce((a, b) => a + b, 0) / times.length).toFixed(1)}s`
        : "—";
}

function render() {
    $("sessionId").textContent = session.session_id ?? "—";
    $("sessionDate").textContent = session.started_at ?? "—";
    $("participant").textContent = session.status ?? "—";

    const accuracy =
        data.first_attempt_performance?.accuracy_excluding_unclear;

    $("accuracy").textContent =
        accuracy == null ? "N/A" : `${accuracy}%`;

    $("accuracyBar").style.width =
        `${Math.max(0, Math.min(100, Number(accuracy) || 0))}%`;

    $("scenarioCount").textContent =
        `${session.completed_scenarios ?? 0}/${session.total_scenarios ?? "—"}`;

    $("avgTime").textContent = averageTime(attempts);
    $("frameCount").textContent = frames.length;
    $("attemptCount").textContent = `${attempts.length} RECORDS`;

    renderAttempts();
    renderEmotionSummary();
    renderFrames();
}

function renderAttempts() {
    const query = $("searchInput").value.trim().toLowerCase();
    const filter = $("evaluationFilter").value;

    const shown = attempts.filter(x =>
        Object.values(x).join(" ").toLowerCase().includes(query)
        && (filter === "all"
            || normalizeResult(x.answer_evaluation) === filter)
    );

    $("attemptRows").innerHTML = shown.length
        ? shown.map(x => `
            <tr>
                <td><span class="scenario-chip">
                    SCN-${esc(x.scenario_id)}
                </span></td>
                <td>${esc(x.attempt)}</td>
                <td>${esc(x.response_time)}</td>
                <td>${esc(x.reference_label)}</td>
                <td title="${esc(x.spoken_text)}">
                    ${esc(x.spoken_text || "No transcript")}
                </td>
                <td>${esc(x.verbal_emotion)}</td>
                <td>
                    <span class="result ${normalizeResult(x.answer_evaluation)}">
                        ${esc(x.answer_evaluation || "Unclear")}
                    </span>
                </td>
            </tr>
        `).join("")
        : `<tr><td colspan="7" class="empty-row">
            No matching responses.
           </td></tr>`;

    $("tableSummary").textContent =
        `Showing ${shown.length} of ${attempts.length} responses`;
}

function renderEmotionSummary() {
    const analyzed = frames.filter(f =>
        f.analysis_status === "Analyzed"
        && f.dominant_expression
    );

    const tally = {};

    analyzed.forEach(f => {
        const label = f.dominant_expression;
        tally[label] = (tally[label] || 0) + 1;
    });

    const sorted = Object.entries(tally)
        .sort((a, b) => b[1] - a[1]);

    $("emotionList").innerHTML = sorted.length
        ? sorted.map(([name, count]) => `
            <div class="emotion-row">
                <span>${esc(name)}</span>
                <div class="emotion-track">
                    <i style="width:${count / analyzed.length * 100}%"></i>
                </div>
                <span class="emotion-value">${count}</span>
            </div>
        `).join("")
        : `<p class="insight-copy">
            No analyzed facial expressions.
           </p>`;
}

function frameCategory(frame) {
    return frame.dominant_expression
        || frame.analysis_status
        || "Observation";
}

function frameCard(f) {
    const number = (Number(f.frame_index) || 0) + 1;

    const confidence = f.confidence_percent == null
        ? "N/A"
        : `${Number(f.confidence_percent).toFixed(1)}%`;

    const observation = f.analysis_status === "Analyzed"
        ? `${f.dominant_expression ?? "Observation"} · ${confidence}`
        : f.analysis_status || "Not analyzed";

    const caption =
        `Scenario ${f.scenario_id} · Frame ${number} · ${observation}`;

    return `
        <article class="frame-card">
            <div class="frame-image"
                 tabindex="0"
                 role="button"
                 aria-label="${esc(caption)}"
                 data-image="${esc(f.image_url || "")}"
                 data-caption="${esc(caption)}">

                ${f.image_url
                    ? `<img src="${esc(f.image_url)}"
                            alt="${esc(caption)}"
                            loading="lazy">`
                    : `<div class="placeholder">No image</div>`}

                <span class="frame-index">
                    FRAME ${String(number).padStart(2, "0")}
                </span>
            </div>

            <div class="frame-body">
                <strong>Scenario ${esc(f.scenario_id)}</strong>
                <p>${esc(f.capture_source)}</p>
                <p>Analysis time: ${esc(f.recorded_at)}</p>
                <span class="observation">
                    ${esc(observation)}
                </span>
            </div>
        </article>
    `;
}

function renderFrames() {
    const select = $("frameFilter");
    const current = select.value;

    const categories = [...new Set(frames.map(frameCategory))];

    select.innerHTML =
        '<option value="all">All observations</option>'
        + categories.map(x =>
            `<option value="${esc(x)}">${esc(x)}</option>`
        ).join("");

    select.value = categories.includes(current)
        ? current : "all";

    const filter = select.value;

    const scenarioIds = [...new Set(
        frames.map(f => f.scenario_id)
    )].sort((a, b) => Number(a) - Number(b));

    $("galleryCount").textContent = `${frames.length} FRAMES`;

    $("frameGallery").innerHTML = scenarioIds.length
        ? scenarioIds.map(id => {
            const group = frames
                .filter(f => f.scenario_id === id)
                .sort((a, b) => a.frame_index - b.frame_index);

            const shown = group.filter(f =>
                filter === "all" || frameCategory(f) === filter
            );

            if (!shown.length) return "";

            return `
                <section class="scenario-group">
                    <h3>
                        Scenario ${esc(id)}
                        — ${group.length}/4 captured
                    </h3>
                    <div class="gallery">
                        ${shown.map(frameCard).join("")}
                    </div>
                </section>
            `;
        }).join("")
        : `<div class="gallery-empty">
            No camera frames captured for this session.
           </div>`;
}

$("searchInput").addEventListener("input", renderAttempts);
$("evaluationFilter").addEventListener("change", renderAttempts);
$("frameFilter").addEventListener("change", renderFrames);
$("printBtn").addEventListener("click", () => window.print());

const lightbox = $("lightbox");

function openImage(el) {
    if (!el.dataset.image) return;

    $("lightboxImage").src = el.dataset.image;
    $("lightboxCaption").textContent = el.dataset.caption;

    lightbox.classList.add("open");
    $("closeLightbox").focus();
}

document.addEventListener("click", e => {
    const el = e.target.closest(".frame-image");
    if (el) openImage(el);
});

document.addEventListener("keydown", e => {
    if (e.key === "Escape") {
        lightbox.classList.remove("open");
    }

    if ((e.key === "Enter" || e.key === " ")
        && e.target.matches(".frame-image")) {
        e.preventDefault();
        openImage(e.target);
    }
});

$("closeLightbox").addEventListener("click", () =>
    lightbox.classList.remove("open")
);

lightbox.addEventListener("click", e => {
    if (e.target === lightbox) {
        lightbox.classList.remove("open");
    }
});

render();
