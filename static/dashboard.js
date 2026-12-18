
const $ = id => document.getElementById(id);

let allEvents = [];

// Toast Notification
const toast = m => {
    const t = $('toast');

    if (!t) return;

    t.textContent = m;
    t.classList.add('show');

    setTimeout(() => t.classList.remove('show'), 2600);
};


// API Function
const api = async (url, opt = {}) => {
    const r = await fetch(url, {
        ...opt,
        headers: {
            'Content-Type': 'application/json',
            ...(opt.headers || {})
        }
    });

    // Session expire hone par Flask login page par redirect karta hai
    if (r.status === 401 || r.redirected) {
        location.href = '/';
        throw Error('Please sign in again');
    }

    const d = await r.json().catch(() => ({}));

    if (!r.ok) {
        throw Error(d.error || 'Request failed');
    }

    return d;
};


// Navigation Function
function go(page) {
    document.querySelectorAll('.page').forEach(p => {
        p.classList.toggle('active', p.id === 'page-' + page);
    });

    document.querySelectorAll('.nav-link').forEach(b => {
        b.classList.toggle('active', b.dataset.page === page);
    });

    const names = {
        dashboard: 'Dashboard',
        live: 'Live Exam Monitoring',
        events: 'Flagged Events',
        reports: 'Reports & Analytics',
        settings: 'Settings'
    };

    $('pageTitle').textContent = names[page] || 'Dashboard';
}


// Navigation Event Listeners
document.querySelectorAll('.nav-link').forEach(b => {
    b.addEventListener('click', () => go(b.dataset.page));
});

document.querySelectorAll('[data-goto]').forEach(b => {
    b.addEventListener('click', () => go(b.dataset.goto));
});


// Logout
$('logoutBtn')?.addEventListener('click', async () => {
    await fetch('/logout', { method: 'POST' });
    location.href = '/';
});


// Current Date
$('todayDate').textContent = new Date().toLocaleDateString(undefined, {
    weekday: 'long',
    year: 'numeric',
    month: 'short',
    day: 'numeric'
});


// Helper Functions
function time(v) {
    return new Date(v).toLocaleString();
}

function esc(v) {
    return String(v ?? '').replace(/[&<>"']/g, c => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    }[c]));
}


// Flagged Events ke type filter me naye event types add karna (HTML change nahi karna padta)
['No Face Detected', 'Students Interacting', 'Suspicious Head Movement', 'Possible Object Passing']
    .forEach(t => {
        const f = $('typeFilter');
        if (f && ![...f.options].some(o => o.value === t)) {
            const o = document.createElement('option');
            o.value = t;
            o.textContent = t;
            f.append(o);
        }
    });


// Render Events
function renderEvents() {
    const body = $('eventsTableBody');
    const recent = $('recentEvents');

    const search = ($('eventSearch')?.value || '').toLowerCase();
    const status = $('statusFilter')?.value || 'all';
    const type = $('typeFilter')?.value || 'all';

    const filtered = allEvents.filter(e =>
        (status === 'all' || e.status === status) &&
        (type === 'all' || e.type === type) &&
        [e.type, e.details, e.seat, e.student_name]
            .join(' ')
            .toLowerCase()
            .includes(search)
    );

    body.innerHTML = filtered.map((e, i) => `
        <tr>
            <td>${i + 1}</td>
            <td>${esc(time(e.created_at))}</td>
            <td class="event-type">${esc(e.type)}</td>
            <td>${esc(e.seat || '—')}</td>
            <td>${esc(e.details)}</td>
            <td>
                <span class="badge ${e.status === 'Resolved' ? 'resolved' : 'pending'}">
                    ${esc(e.status)}
                </span>
            </td>
            <td>
                ${e.evidence
                    ? `<a class="small-link" href="/evidence/${encodeURIComponent(e.evidence)}" target="_blank" rel="noopener">View evidence</a> · `
                    : ''}
                ${e.status === 'Pending'
                    ? `<button class="small-link resolve" data-id="${esc(e._id)}">Mark resolved</button>`
                    : 'Reviewed'}
            </td>
        </tr>
    `).join('') || '<tr><td colspan="7">No matching events.</td></tr>';

    $('eventResultCount').textContent = `${filtered.length} events`;


    // Recent Events
    recent.innerHTML = allEvents.slice(0, 5).map(e => `
        <div class="recent-event">
            <span class="event-symbol ${e.type === 'Multiple Person' ? 'amber' : 'red'}">!</span>

            <div>
                <b>${esc(e.type)}</b>
                <small>${esc(e.student_name)} · ${esc(time(e.created_at))}</small>
            </div>

            <span class="badge ${e.status === 'Resolved' ? 'resolved' : 'pending'}">
                ${esc(e.status)}
            </span>
        </div>
    `).join('') || '<p>No flagged events yet.</p>';


    // Resolve Event
    document.querySelectorAll('.resolve').forEach(b => {
        b.onclick = async () => {
            try {
                await api(`/api/admin/events/${b.dataset.id}/resolve`, {
                    method: 'POST'
                });

                await refresh();
                toast('Event marked resolved');

            } catch (e) {
                toast(e.message);
            }
        };
    });
}


// Refresh Dashboard Data
async function refresh() {
    try {
        const [s, e] = await Promise.all([
            api('/api/admin/summary'),
            api('/api/admin/events')
        ]);

        allEvents = e;

        $('studentCount').textContent = s.students;

        $('occupiedCount').innerHTML =
            `${s.occupied} <small>/ ${s.seats}</small>`;

        $('flaggedCount').textContent = s.flagged;
        $('reportEventCount').textContent = s.flagged;
        $('resolvedCount').textContent = s.resolved;

        $('resolvedLegend').textContent = s.resolved;
        $('pendingLegend').textContent = s.pending;

        $('pendingSummary').textContent = `${s.pending} events`;

        $('resolvedPercent').textContent =
            (s.flagged ? Math.round(s.resolved / s.flagged * 100) : 0) + '%';

        $('statusDonut').style.background = `
            conic-gradient(
                #19b979 ${s.flagged ? s.resolved / s.flagged * 100 : 0}%,
                #e83f48 0
            )
        `;

        seats(s.occupied);
        renderEvents();
        renderChart(e);

    } catch (e) {
        toast(e.message);
    }
}


// Render Category Chart (CSS classes: bar-row / bar-track / bar-fill)
function renderChart(events) {
    const el = $('categoryChart');
    const cats = {};

    events.forEach(e => {
        cats[e.type] = (cats[e.type] || 0) + 1;
    });

    const max = Math.max(1, ...Object.values(cats));

    el.innerHTML = Object.entries(cats).map(([k, v]) => `
        <div class="bar-row">
            <span>${esc(k)}</span>

            <div class="bar-track">
                <div class="bar-fill" style="width:${v / max * 100}%"></div>
            </div>

            <b>${v}</b>
        </div>
    `).join('') || '<p>No event data yet.</p>';
}


// Dashboard Seats
function seats(occupied = 0) {
    const el = $('dashboardSeats');

    el.innerHTML = '';

    for (let i = 1; i <= 40; i++) {

        if (i === 1 || i === 11 || i === 21 || i === 31) {
            const l = document.createElement('div');

            l.className = 'seat-row-label';
            l.textContent = 'ROW ' + String.fromCharCode(64 + Math.ceil(i / 10));

            el.append(l);
        }

        const s = document.createElement('div');

        s.className = 'seat ' +
            (i <= Math.min(40, Number(occupied) || 0)
                ? 'occupied'
                : 'vacant');

        s.innerHTML = `
            <span class="seat-icon">♟</span>
            <span>${i}</span>
        `;

        el.append(s);
    }
}


// Event Search and Filters
$('eventSearch')?.addEventListener('input', renderEvents);

$('statusFilter')?.addEventListener('change', renderEvents);

$('typeFilter')?.addEventListener('change', renderEvents);


// Export Events
$('exportEvents')?.addEventListener('click', () => {
    location.href = '/api/admin/export.csv';
});

$('exportReport')?.addEventListener('click', () => {
    location.href = '/api/admin/export.csv';
});


// Notifications
$('notificationsBtn')?.addEventListener('click', () => {
    go('events');
    toast('Showing flagged events');
});


// =====================================================
// LIVE AI MONITORING (video frames -> YOLOv8 -> alerts)
// =====================================================
const DETECT_INTERVAL_MS = 1500;     // har 1.5 sec me ek frame bhejna

// In alerts ko "danger" (red) style milegi, baaki "caution" (amber)
const DANGER_TYPES = new Set(['Multiple Person', 'Students Interacting', 'Possible Object Passing']);

let detectBusy = false;              // pichli request khatam hone tak nayi nahi bhejni
let liveAlerts = [];                 // Live Monitoring page ke alerts (max 6)
let lastDetectToastAt = 0;

const frameCanvas = document.createElement('canvas');

function currentCamera() {
    return $('cameraSelect')?.value || 'classroom';
}

// Dropdown se camera ka naam nikalna
function camLabel(id) {
    const sel = $('cameraSelect');
    const o = sel ? [...sel.options].find(x => x.value === id) : null;
    return o ? o.textContent : id;
}

function clearOverlay() {
    const overlay = document.querySelector('#page-live .feed-overlay');
    if (overlay) overlay.innerHTML = '';
}

// Server se video list laakar dropdown bharna (built-in + uploaded)
async function loadVideoList(selectId) {
    const sel = $('cameraSelect');
    if (!sel) return;

    try {
        const list = await api('/api/admin/videos');
        const keep = selectId || sel.value || 'classroom';

        sel.innerHTML = list
            .map(v => `<option value="${esc(v.id)}">${esc(v.label)}</option>`)
            .join('');

        sel.value = list.some(v => v.id === keep) ? keep : list[0].id;

    } catch (e) {
        toast(e.message);
    }
}

// Selected camera ka video load karna
function loadCameraVideo() {
    const v = $('liveVideo');
    if (!v) return;

    const cam = currentCamera();

    let src = v.querySelector('source');
    if (!src) {
        src = document.createElement('source');
        src.type = 'video/mp4';
        v.appendChild(src);
    }

    src.src = `/demo-video/${encodeURIComponent(cam)}`;
    v.load();
    v.play().catch(() => { });

    $('feedTitle').textContent = camLabel(cam);
    $('peopleDetected').textContent = '0';
    clearOverlay();
}

// Video ka current frame JPEG (base64) me convert karna
function captureFrame(v) {
    if (v.readyState < 2 || !v.videoWidth) return null;

    const scale = Math.min(1, 800 / v.videoWidth);
    frameCanvas.width = Math.round(v.videoWidth * scale);
    frameCanvas.height = Math.round(v.videoHeight * scale);

    frameCanvas.getContext('2d').drawImage(v, 0, 0, frameCanvas.width, frameCanvas.height);

    return frameCanvas.toDataURL('image/jpeg', 0.7);
}

// Real detection boxes draw karna (video object-fit: cover ke hisaab se position)
function drawOverlay(detections) {
    const v = $('liveVideo');
    const overlay = document.querySelector('#page-live .feed-overlay');
    if (!v || !overlay || !v.videoWidth) return;

    const wrap = v.parentElement;
    const cw = wrap.clientWidth, ch = wrap.clientHeight;
    const scale = Math.max(cw / v.videoWidth, ch / v.videoHeight);
    const dw = v.videoWidth * scale, dh = v.videoHeight * scale;
    const ox = (cw - dw) / 2, oy = (ch - dh) / 2;

    overlay.innerHTML = detections
        .filter(d => d.box)
        .map(d => {
            const [x1, y1, x2, y2] = d.box;

            let color = '';
            let text = '';

            if (d.name === 'person') {
                text = `Person · ${d.confidence}%`;
            } else if (d.name === 'review') {
                color = 'border-color:#f59e0b;background:#f59e0b40;color:#fff';
                text = `Review: ${d.label}`;
            } else {
                color = 'border-color:#e83f48;background:#e83f4840;color:#fff';
                text = `${d.name} · ${d.confidence}%`;
            }

            const style = [
                `left:${ox + x1 * dw}px`,
                `top:${oy + y1 * dh}px`,
                `width:${(x2 - x1) * dw}px`,
                `height:${(y2 - y1) * dh}px`,
                color
            ].join(';');

            return `<span class="detection-box" style="${style}">${esc(text)}</span>`;
        }).join('');
}

// AI Alerts panel render karna
function renderLiveAlerts() {
    const el = $('liveAiAlerts');
    const badge = document.querySelector('.alert-panel .count-badge');

    if (badge) badge.textContent = liveAlerts.length;
    if (!el) return;

    el.innerHTML = liveAlerts.map(a => `
        <div class="alert-item ${DANGER_TYPES.has(a.type) ? 'danger' : 'caution'}">
            <span class="alert-symbol">!</span>
            <div>
                <b>${esc(a.type)}</b>
                <p>${esc(a.detail)}</p>
                <p>${esc(a.camera)} · ${esc(time(a.time))}</p>
                ${a.evidence
                    ? `<a class="small-link" href="/evidence/${encodeURIComponent(a.evidence)}" target="_blank" rel="noopener">View evidence</a>`
                    : ''}
            </div>
        </div>
    `).join('') || '<p class="ai-note">Waiting for AI detections...</p>';
}

// Ek detection cycle
async function runDetection() {
    const v = $('liveVideo');

    if (detectBusy || !v) return;
    if (!$('page-live')?.classList.contains('active')) return;   // sirf Live page khula ho tab
    if (v.paused || v.ended || document.hidden) return;

    const image = captureFrame(v);
    if (!image) return;

    const camera = currentCamera();
    detectBusy = true;

    try {
        const d = await api('/api/admin/demo-detect', {
            method: 'POST',
            body: JSON.stringify({ image, camera })
        });

        // Response aane tak user ne camera badal diya ho to ignore
        if (camera !== currentCamera()) return;

        $('peopleDetected').textContent = d.person_count;
        drawOverlay(d.detections || []);

        if (d.new_alerts && d.new_alerts.length) {
            d.new_alerts.forEach(a => {
                liveAlerts.unshift({ ...a, camera: camLabel(camera) });
            });

            liveAlerts = liveAlerts.slice(0, 6);
            renderLiveAlerts();
            toast(`AI alert: ${d.new_alerts.map(a => a.type).join(', ')} — review required`);

            await refresh();   // Flagged Events + stats update
        }

    } catch (err) {
        // Har 1.5 sec par toast spam na ho
        if (Date.now() - lastDetectToastAt > 10000) {
            toast(err.message);
            lastDetectToastAt = Date.now();
        }
    } finally {
        detectBusy = false;
    }
}

// Upload button (toolbar me JS se add hota hai, HTML/CSS change nahi)
function setupUpload() {
    const toolbar = document.querySelector('.camera-toolbar');
    if (!toolbar || $('uploadVideoBtn')) return;

    const input = document.createElement('input');
    input.type = 'file';
    input.id = 'uploadVideoInput';
    input.accept = 'video/mp4,video/webm,video/quicktime,.mp4,.webm,.mov,.m4v';
    input.hidden = true;

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'uploadVideoBtn';
    btn.className = 'primary-button';
    btn.textContent = '⬆ Upload video';

    toolbar.append(btn, input);

    btn.addEventListener('click', () => input.click());

    input.addEventListener('change', async () => {
        const file = input.files[0];
        if (!file) return;

        const fd = new FormData();
        fd.append('video', file);

        btn.disabled = true;
        btn.textContent = 'Uploading…';

        try {
            // FormData ke liye Content-Type header manually nahi lagate
            const r = await fetch('/api/admin/upload-video', { method: 'POST', body: fd });

            if (r.status === 401 || r.redirected) {
                location.href = '/';
                return;
            }

            const d = await r.json().catch(() => ({}));
            if (!r.ok) throw Error(d.error || 'Upload failed');

            await loadVideoList(d.id);
            loadCameraVideo();
            toast('Video uploaded — AI monitoring started');

        } catch (e) {
            toast(e.message);
        } finally {
            btn.disabled = false;
            btn.textContent = '⬆ Upload video';
            input.value = '';
        }
    });
}

$('cameraSelect')?.addEventListener('change', loadCameraVideo);

$('refreshCamera')?.addEventListener('click', () => {
    loadCameraVideo();
    toast('Camera feed refreshed');
});

// HTML ke hardcoded fake boxes hata do, sirf real detections dikhengi
clearOverlay();
renderLiveAlerts();
setupUpload();
loadVideoList();
setInterval(runDetection, DETECT_INTERVAL_MS);


// Save Settings
$('saveSettings')?.addEventListener('click', async () => {
    try {
        const d = {
            exam_name: $('examName').value,
            exam_hall: $('examHall').value,
            total_seats: $('totalSeats').value,
            live: $('settingLive').checked,
            movement: $('settingMovement').checked,
            objects: $('settingObjects').checked,
            seats: $('settingSeats').checked
        };

        await api('/api/admin/settings', {
            method: 'POST',
            body: JSON.stringify(d)
        });

        toast('Settings saved to MongoDB');

    } catch (e) {
        toast(e.message);
    }
});


// Load Settings
async function loadSettings() {
    try {
        const s = await api('/api/admin/settings');

        $('examName').value = s.exam_name;
        $('examHall').value = s.exam_hall;
        $('totalSeats').value = s.total_seats;

        $('settingLive').checked = s.live;
        $('settingMovement').checked = s.movement;
        $('settingObjects').checked = s.objects;
        $('settingSeats').checked = s.seats;

    } catch (e) {
        toast(e.message);
    }
}


// Initial Function Calls
seats(0);

refresh();

loadSettings();


// Auto Refresh Every 8 Seconds
setInterval(refresh, 8000); 