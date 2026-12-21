/* Scale optional rendering work, never playback or the process's CPU budget.
   Hardware hints choose a starting point; sustained interactive frame pressure
   can lower it. Idle time alone never counts as evidence of recovery. */
(() => {
    function summarize(values) {
        const sorted = values.filter(value => Number.isFinite(value) && value >= 0).sort((a, b) => a - b);
        const percentile = fraction => sorted.length ? sorted[Math.max(0, Math.ceil(sorted.length * fraction) - 1)] : null;
        return {samples: sorted.length, p50Ms: percentile(.5), p95Ms: percentile(.95), p99Ms: percentile(.99),
            maxMs: sorted.length ? sorted[sorted.length - 1] : null};
    }
    function createPolicy({cores, memory} = {}) {
        const constrained = (cores > 0 && cores <= 4) || (memory > 0 && memory <= 4);
        let mode = constrained ? 'reduced' : 'full';
        let reason = constrained ? 'hardware' : 'default';
        let bad = 0, good = 0, changedAt = -Infinity;
        return {
            get mode() { return mode; },
            get reason() { return reason; },
            observe({frames, slow, stalled, duration}, now) {
                if (constrained || ![frames, slow, stalled, duration, now].every(Number.isFinite)
                        || frames < 8 || slow < 0 || slow > frames || stalled < 0 || duration < 900) return false;
                const busy = slow / frames >= .2 || stalled / duration >= .25;
                const smooth = slow / frames <= .08 && stalled / duration <= .08;
                bad = busy ? bad + 1 : 0;
                good = smooth ? good + 1 : 0;
                if (mode === 'full' && bad >= 2) {
                    mode = 'reduced'; reason = 'responsiveness'; changedAt = now;
                } else if (mode === 'reduced' && good >= 3 && now - changedAt >= 20000) {
                    mode = 'full'; reason = 'recovered'; changedAt = now;
                } else return false;
                bad = good = 0;
                return true;
            }
        };
    }
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = {createPolicy, summarize};
        return;
    }
    const policy = createPolicy({cores: navigator.hardwareConcurrency, memory: navigator.deviceMemory});
    const preference = 'monet.spotify.efficiency.v1';
    const batteryPreference = 'monet.spotify.batteryEfficiency.v1';
    const enabled = key => {
        try { return localStorage.getItem(key) === '1'; } catch { return false; }
    };
    let manual = enabled(preference), automatic = enabled(batteryPreference), onBattery = null;
    const listeners = new Set();
    let activeMode, activeReason;
    let lastInput = -Infinity, frame = 0, previous = 0, duration = 0, frames = 0, slow = 0, stalled = 0;
    const publish = (settingsChanged = false) => {
        const efficiency = manual || (automatic && onBattery === true);
        const mode = efficiency ? 'efficiency' : policy.mode;
        if (activeMode === mode && !settingsChanged) return;
        activeMode = mode;
        activeReason = manual ? 'preference' : efficiency ? 'battery' : policy.reason;
        const data = document.documentElement.dataset;
        if (data.monetPerformance !== mode) data.monetPerformance = mode;
        for (const listener of listeners) listener(activeMode);
    };
    const reset = now => { previous = now; duration = frames = slow = stalled = 0; };
    const refresh = () => {
        if (frame) cancelAnimationFrame(frame);
        frame = 0;
        lastInput = -Infinity;
        reset(performance.now());
        publish(true);
    };
    const setPreference = (key, value, persist) => {
        if (key === preference) manual = !!value;
        else automatic = !!value;
        if (persist) {
            try { localStorage.setItem(key, value ? '1' : '0'); } catch { /* Session only. */ }
        }
        refresh();
    };
    window.addEventListener('storage', event => {
        if (event.key === preference || event.key === batteryPreference)
            setPreference(event.key, event.newValue === '1', false);
    });
    const report = now => {
        policy.observe({frames, slow, stalled, duration}, now);
        reset(now);
    };
    const tick = now => {
        frame = 0;
        if (document.hidden || !document.hasFocus()) return;
        const elapsed = now - previous;
        previous = now; frames++; duration += elapsed;
        if (elapsed > 40) slow++;
        stalled += Math.max(0, elapsed - 25);
        if (duration >= 1200) report(now);
        if (now - lastInput < 250) frame = requestAnimationFrame(tick);
        else {
            if (duration >= 900) report(now);
            // Changing the root attribute restyles every card and notifies
            // the React shelf loader. Do that once after the gesture ends.
            publish();
        }
    };
    const activity = event => {
        if (activeMode === 'efficiency' || document.hidden || !event.target.closest?.('.main-view-container')) return;
        const now = performance.now(), idle = now - lastInput;
        lastInput = now;
        if (!frame && document.hasFocus()) {
            // Normal browsing uses short wheel/keyboard bursts. Keep nearby
            // samples instead of discarding each burst below 900 ms, but never
            // count the idle gap as a stalled frame or evidence of recovery.
            if (idle > 5000) reset(now);
            else previous = now;
            frame = requestAnimationFrame(tick);
        }
    };
    for (const event of ['wheel', 'scroll', 'pointerdown', 'keydown'])
        document.addEventListener(event, activity, {passive: true, capture: true});
    document.addEventListener('visibilitychange', () => {
        if (document.hidden) { cancelAnimationFrame(frame); frame = 0; lastInput = -Infinity; }
        else publish();
    });
    window.addEventListener('focus', () => { if (!frame && !document.hidden) publish(); });
    let measuring = false;
    function measure(label, {durationMs = 15000, refreshHz = 60} = {}) {
        if (measuring || typeof label !== 'string' || !label.trim() || label.length > 80
                || !Number.isFinite(durationMs) || durationMs < 1000 || durationMs > 60000
                || !Number.isFinite(refreshHz) || refreshHz < 30 || refreshHz > 360
                || document.hidden || !document.hasFocus())
            return Promise.reject(new Error('Choose a label, 1–60 seconds and 30–360 Hz in a focused Spotify window; one recording at a time.'));
        measuring = true;
        return new Promise(resolve => {
            const started = performance.now(), intervals = [], delays = [], durations = [], modes = [];
            let previousFrame = null, handle = 0, observer = null, timer = null, done = false;
            let eventTiming = 'unavailable';
            const modeChanged = mode => modes.push({afterMs: performance.now() - started, mode, reason: activeReason});
            modeChanged(activeMode);
            listeners.add(modeChanged);
            const collect = entries => {
                for (const entry of entries) {
                    // Event Timing reports discrete events above its 16ms threshold,
                    // not wheel/scroll latency. Never retain keys, targets or text.
                    if (entry.startTime < started || delays.length >= 5000) continue;
                    const delay = entry.processingStart - entry.startTime;
                    if (Number.isFinite(delay) && delay >= 0 && Number.isFinite(entry.duration) && entry.duration >= 0) {
                        delays.push(delay); durations.push(entry.duration);
                    }
                }
            };
            const finish = status => {
                if (done) return;
                done = true;
                cancelAnimationFrame(handle);
                clearTimeout(timer);
                if (observer) { collect(observer.takeRecords()); observer.disconnect(); }
                listeners.delete(modeChanged);
                document.removeEventListener('visibilitychange', visibility);
                window.removeEventListener('blur', blurred);
                measuring = false;
                const budget = 1000 / refreshHz;
                resolve({schema: 1, label, status, durationMs: performance.now() - started, refreshHz,
                    scope: 'Renderer animation-frame intervals; discrete Event Timing samples of at least 16ms, not compositor presentation or scroll input latency',
                    hardwareHints: {cores: navigator.hardwareConcurrency || null, memoryGiB: navigator.deviceMemory || null},
                    frame: {...summarize(intervals), budgetMs: budget,
                        overBudgetFrames: intervals.filter(value => value > budget * 1.5).length},
                    discreteInput: {availability: eventTiming, minimumEventDurationMs: 16,
                        processingDelay: summarize(delays), eventDuration: summarize(durations)}, modes});
            };
            const visibility = () => { if (document.hidden) finish('interrupted'); };
            const blurred = () => finish('interrupted');
            const tick = now => {
                if (document.hidden || !document.hasFocus()) { finish('interrupted'); return; }
                if (previousFrame !== null) intervals.push(now - previousFrame);
                previousFrame = now;
                if (now - started >= durationMs) { finish('complete'); return; }
                handle = requestAnimationFrame(tick);
            };
            try {
                if (typeof PerformanceObserver !== 'undefined' && PerformanceObserver.supportedEntryTypes?.includes('event')) {
                    observer = new PerformanceObserver(list => collect(list.getEntries()));
                    observer.observe({type: 'event', buffered: false, durationThreshold: 16});
                    eventTiming = 'available';
                }
            } catch (_) {
                observer?.disconnect(); observer = null;
            }
            document.addEventListener('visibilitychange', visibility);
            window.addEventListener('blur', blurred);
            // A throttled renderer must also finish, with an honest incomplete status.
            timer = setTimeout(() => finish('interrupted'), durationMs + 2000);
            handle = requestAnimationFrame(tick);
        });
    }
    window.MonetPerformance = {
        get mode() { return activeMode; },
        get reason() { return activeReason; },
        get interacting() { return performance.now() - lastInput < 250; },
        measure,
        get manualEfficiency() { return manual; },
        get batteryEfficiency() { return automatic; },
        setEfficiency(value, persist = true) { setPreference(preference, value, persist); },
        setBatteryEfficiency(value, persist = true) { setPreference(batteryPreference, value, persist); },
        setPowerSource(value) {
            const next = typeof value === 'boolean' ? value : null;
            if (next === onBattery) return;
            onBattery = next;
            if (automatic && !manual) refresh();
        },
        subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener); }
    };
    publish();
})();
