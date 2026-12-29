import QtQuick
import Tahoe.Lock

// Resolves read-only playback policy from the locker configuration, the
// read-only PowerState monitor (PowerProfiles/UPower/login1), fresh Sway output
// state, confirmed lock readiness, and the timed-window state.
//
// Unknown or invalid input resolves to a still. In single-output mode only
// the preferred powered output can play.
QtObject {
    id: policy

    readonly property var power: PowerState
    readonly property string profile: power.activeProfile
    readonly property bool profileKnown: power.profileKnown
    readonly property bool onBattery: power.onBattery
    readonly property bool batteryKnown: power.batteryKnown
    readonly property bool suspended: power.suspending

    property var config: null
    property bool configValid: false
    // Confirmed protocol readiness of the lock episode (not Qt callbacks).
    property bool inputReady: false
    // Latched once PAM accepts; denies any new or continued decoding.
    property bool accepted: false
    // Latched by the shell when a media clip fails/times out. Prevents any
    // retry-loop or migration to another clip for the rest of the episode.
    property bool clipUsable: true
    // Fresh Sway output snapshot: [{ name, power, width, height }, ...].
    property var outputs: []
    property bool outputsKnown: false
    readonly property bool animateAll: configValid && config?.output?.animateAll === true

    property bool timedExpired: false
    property double timedDeadlineMs: 0
    property string timedKey: ""
    property int decisionRevision: 0

    signal decisionChanged()

    readonly property var stillEntry: ({ mode: "still", seconds: 0 })

    function isPlainObject(value): bool {
        return value !== null && typeof value === "object" && !Array.isArray(value);
    }

    function parseModeEntry(entry): var {
        if (!isPlainObject(entry))
            return null;
        if (entry.mode === "still")
            return { mode: "still", seconds: 0 };
        if (entry.mode === "video")
            return { mode: "video", seconds: 0 };
        if (entry.mode === "timed") {
            const s = entry.seconds;
            if (typeof s === "number" && Number.isFinite(s) && s > 0 && s <= 86400)
                return { mode: "timed", seconds: s };
        }
        return null;
    }

    readonly property var currentEntry: {
        if (!configValid || !isPlainObject(config) || !profileKnown || !batteryKnown)
            return stillEntry;
        const powerCfg = config.power;
        if (!isPlainObject(powerCfg))
            return stillEntry;
        const table = onBattery ? powerCfg.battery : powerCfg.ac;
        if (!isPlainObject(table))
            return stillEntry;
        const entry = parseModeEntry(table[profile]);
        return entry ? entry : stillEntry;
    }
    readonly property string currentMode: currentEntry.mode
    readonly property bool outputsArePowered: {
        if (!outputsKnown || !outputs)
            return false;
        for (let i = 0; i < outputs.length; i++) {
            if (outputs[i] && outputs[i].power === true)
                return true;
        }
        return false;
    }
    readonly property string policyKey: {
        if (!configValid || !profileKnown || !batteryKnown)
            return "unknown";
        return (onBattery ? "battery" : "ac") + ":" + profile + ":"
            + currentMode + ":" + String(currentEntry.seconds || 0);
    }
    readonly property bool timedWindowActive: configValid && currentMode === "timed"
        && !accepted && !suspended && inputReady && clipUsable && outputsKnown
        && profileKnown && batteryKnown && outputsArePowered && !timedExpired

    readonly property string desiredAnimatedOutput: {
        if (!configValid || !isPlainObject(config) || accepted || suspended
                || !inputReady || !clipUsable || !outputsKnown
                || !profileKnown || !batteryKnown)
            return "";
        if (currentMode === "still")
            return "";
        if (currentMode === "timed") {
            if (timedExpired)
                return "";
            if (timedDeadlineMs > 0 && Date.now() >= timedDeadlineMs)
                return "";
        }
        if (!outputs || outputs.length === 0)
            return "";
        const preferred = config.output && typeof config.output.preferred === "string"
            ? config.output.preferred : "eDP-1";
        let candidate = "";
        if (preferred.length > 0) {
            for (let i = 0; i < outputs.length; i++) {
                if (outputs[i] && outputs[i].power === true && outputs[i].name === preferred) {
                    candidate = preferred;
                    break;
                }
            }
        }
        if (!candidate) {
            for (let i = 0; i < outputs.length; i++) {
                if (outputs[i] && outputs[i].power === true
                        && typeof outputs[i].name === "string" && outputs[i].name.length > 0) {
                    candidate = outputs[i].name;
                    break;
                }
            }
        }
        if (!candidate)
            return "";
        const video = videoPathFor(candidate);
        return video.length > 0 ? candidate : "";
    }

    property Timer timedTicker: Timer {
        interval: 100
        repeat: true
        running: false
        onTriggered: policy.tickTimed()
    }

    function policyLog(message: string): void {
        console.info("TAHOE_POLICY " + message);
    }

    function bump(): void {
        decisionRevision++;
        decisionChanged();
    }

    function resetTimedForKey(): void {
        if (timedKey !== policyKey) {
            timedKey = policyKey;
            timedExpired = false;
            timedDeadlineMs = 0;
            policyLog("key=" + policyKey + " mode=" + currentMode);
        }
        syncTimed();
        bump();
    }

    function expireTimed(): bool {
        if (timedExpired || timedDeadlineMs <= 0 || Date.now() < timedDeadlineMs)
            return false;
        timedExpired = true;
        timedDeadlineMs = 0;
        timedTicker.running = false;
        policyLog("timed_expired");
        return true;
    }

    function syncTimed(): void {
        if (!timedWindowActive) {
            timedTicker.running = false;
            if (currentMode !== "timed") {
                timedExpired = false;
                timedDeadlineMs = 0;
            }
            return;
        }
        if (timedExpired) {
            timedTicker.running = false;
            return;
        }
        if (timedDeadlineMs > 0 && Date.now() >= timedDeadlineMs) {
            expireTimed();
            return;
        }
        if (timedDeadlineMs <= 0) {
            const ms = Math.max(1, Math.round(currentEntry.seconds * 1000));
            timedDeadlineMs = Date.now() + ms;
            policyLog("timed_start seconds=" + currentEntry.seconds);
        }
        timedTicker.running = true;
    }

    function tickTimed(): void {
        if (!timedWindowActive) {
            timedTicker.running = false;
            return;
        }
        if (expireTimed())
            bump();
    }

    // Returns a policy-level permission decision. Callers still apply the
    // protocol-readiness and single-decoder migration gates.
    function allowVideo(outputName: string): bool {
        if (typeof outputName !== "string" || outputName.length === 0)
            return false;
        if (!inputReady || !configValid || !isPlainObject(config) || accepted
                || suspended || !clipUsable || !outputsKnown
                || !profileKnown || !batteryKnown)
            return false;
        if (!animateAll && outputName !== desiredAnimatedOutput)
            return false;
        const info = outputFor(outputName);
        if (!info || info.power !== true)
            return false;
        const video = videoPathFor(outputName);
        if (video.length === 0)
            return false;
        if (currentMode === "video")
            return true;
        if (currentMode === "timed")
            return timedWindowActive && (timedDeadlineMs <= 0 || Date.now() < timedDeadlineMs);
        return false;
    }

    function outputFor(name: string): var {
        if (!outputs || typeof name !== "string")
            return null;
        for (let i = 0; i < outputs.length; i++) {
            if (outputs[i] && outputs[i].name === name)
                return outputs[i];
        }
        return null;
    }

    function isWideOutput(name: string): bool {
        const info = outputFor(name);
        if (!info)
            return false;
        const w = Number(info.width);
        const h = Number(info.height);
        if (!(Number.isFinite(w) && Number.isFinite(h) && w > 0 && h > 0))
            return false;
        const raw = configValid && isPlainObject(config) && isPlainObject(config.output)
            ? config.output.wideAspectThreshold : undefined;
        const threshold = (typeof raw === "number" && Number.isFinite(raw)
            && raw >= 1 && raw <= 4) ? raw : 1.7;
        return (w / h) >= threshold;
    }

    function stillPathFor(name: string): string {
        if (!configValid || !isPlainObject(config) || !isPlainObject(config.media))
            return "";
        const entry = isWideOutput(name) ? config.media.wide : config.media.native;
        return isPlainObject(entry) && typeof entry.still === "string" ? entry.still : "";
    }

    function videoPathFor(name: string): string {
        if (!configValid || !isPlainObject(config) || !isPlainObject(config.media))
            return "";
        const entry = isWideOutput(name) ? config.media.wide : config.media.native;
        return isPlainObject(entry) && typeof entry.video === "string" ? entry.video : "";
    }

    function validateMediaEntry(entry, label: string): string {
        if (!isPlainObject(entry))
            return label + " must be an object";
        if (typeof entry.video !== "string" || entry.video.length === 0)
            return label + ".video must be a non-empty string";
        if (typeof entry.still !== "string" || entry.still.length === 0)
            return label + ".still must be a non-empty string";
        return "";
    }

    function validateModeEntry(entry, label: string): string {
        if (!isPlainObject(entry))
            return label + " must be an object";
        if (entry.mode === "still" || entry.mode === "video")
            return "";
        if (entry.mode === "timed") {
            const s = entry.seconds;
            if (typeof s !== "number" || !Number.isFinite(s) || s <= 0 || s > 86400)
                return label + ".seconds must be a number in (0, 86400] for timed mode";
            return "";
        }
        return label + ".mode must be still, video, or timed";
    }

    // Returns "" for a valid config, otherwise a controlled error string.
    // Callers must treat any error as an opaque/still lock with video denied.
    function validateConfig(cfg): string {
        if (!isPlainObject(cfg))
            return "config must be a JSON object";
        if (!isPlainObject(cfg.media))
            return "media must be an object";
        let err = validateMediaEntry(cfg.media.native, "media.native");
        if (err.length > 0)
            return err;
        err = validateMediaEntry(cfg.media.wide, "media.wide");
        if (err.length > 0)
            return err;
        if (cfg.output !== undefined) {
            if (!isPlainObject(cfg.output))
                return "output must be an object";
            if (cfg.output.preferred !== undefined
                    && typeof cfg.output.preferred !== "string")
                return "output.preferred must be a string";
            if (cfg.output.animateAll !== undefined && typeof cfg.output.animateAll !== "boolean")
                return "output.animateAll must be a boolean";
            if (cfg.output.wideAspectThreshold !== undefined) {
                const t = cfg.output.wideAspectThreshold;
                if (typeof t !== "number" || !Number.isFinite(t) || t < 1 || t > 4)
                    return "output.wideAspectThreshold must be a number in [1, 4]";
            }
        }
        if (!isPlainObject(cfg.power))
            return "power must be an object";
        if (!isPlainObject(cfg.power.ac))
            return "power.ac must be an object";
        if (!isPlainObject(cfg.power.battery))
            return "power.battery must be an object";
        const profiles = ["power-saver", "balanced", "performance"];
        const acKeys = Object.keys(cfg.power.ac);
        for (let i = 0; i < acKeys.length; i++) {
            if (profiles.indexOf(acKeys[i]) < 0)
                return "power.ac has unknown profile: " + acKeys[i];
        }
        const batteryKeys = Object.keys(cfg.power.battery);
        for (let i = 0; i < batteryKeys.length; i++) {
            if (profiles.indexOf(batteryKeys[i]) < 0)
                return "power.battery has unknown profile: " + batteryKeys[i];
        }
        for (let i = 0; i < profiles.length; i++) {
            const p = profiles[i];
            err = validateModeEntry(cfg.power.ac[p], "power.ac." + p);
            if (err.length > 0)
                return err;
            err = validateModeEntry(cfg.power.battery[p], "power.battery." + p);
            if (err.length > 0)
                return err;
        }
        return "";
    }

    onInputReadyChanged: { syncTimed(); bump(); }
    onProfileChanged: resetTimedForKey()
    onProfileKnownChanged: resetTimedForKey()
    onOnBatteryChanged: resetTimedForKey()
    onBatteryKnownChanged: resetTimedForKey()
    onConfigValidChanged: resetTimedForKey()
    onConfigChanged: resetTimedForKey()
    onSuspendedChanged: { syncTimed(); bump(); }
    onAcceptedChanged: { syncTimed(); bump(); }
    onClipUsableChanged: { syncTimed(); bump(); }
    onOutputsKnownChanged: { syncTimed(); bump(); }
    onOutputsChanged: { syncTimed(); bump(); }
    onTimedWindowActiveChanged: { syncTimed(); bump(); }
    onTimedExpiredChanged: bump()
    onCurrentModeChanged: { syncTimed(); bump(); }
    onDesiredAnimatedOutputChanged: bump()
    Component.onCompleted: resetTimedForKey()
}
