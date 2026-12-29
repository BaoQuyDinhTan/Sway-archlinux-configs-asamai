pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.I3
import Quickshell.Io
import Quickshell.Wayland
import Tahoe.Lock

ShellRoot {
    id: root

    readonly property string stateDir: Quickshell.env("TAHOE_LOCK_STATE_DIR") ?? ""
    readonly property string configPath: Quickshell.env("TAHOE_LOCK_CONFIG")
        || Quickshell.shellDir + "/../config/example.json"
    readonly property var configuration: parseConfig(configFile.text())
    property var outputs: []
    property bool outputsKnown: false
    property bool refreshAgain: false
    property bool releasePending: false
    property bool releaseRetry: false
    property bool mediaFailed: false
    property bool sleepStartup: Quickshell.env("TAHOE_LOCK_START_SUSPENDED") === "1"
    property int phaseRevision: 0
    property string animatedOutput: ""
    readonly property string requestedOutput: policy.animateAll ? "" : policy.desiredAnimatedOutput
    readonly property url requestedVideo: requestedOutput
        ? mediaUrl(policy.videoPathFor(requestedOutput)) : ""

    readonly property bool reducedMotion: configuration?.reducedMotion === true
    readonly property string phase: authController.accepted ? "releasing"
        : ProtocolGate.ready && outputsKnown ? "secure" : "starting"

    function publishPhase(): void {
        if (stateDir)
            phaseFile.setText(phase + "\n" + ++phaseRevision + "\n"
                              + (lock.secure ? "acquired\n" : "pending\n"));
    }

    function parseConfig(text: string): var {
        try {
            const parsed = JSON.parse(text);
            if (policy.validateConfig(parsed) === ""
                    && (parsed.reducedMotion === undefined || typeof parsed.reducedMotion === "boolean"))
                return parsed;
        } catch (_) {}
        return null;
    }

    function mediaUrl(path: string): url {
        if (!path || /^[a-z][a-z0-9+.-]*:/i.test(path) || path.startsWith("//"))
            return "";
        const absolute = path.startsWith("/") ? path
            : configPath.slice(0, configPath.lastIndexOf("/") + 1) + path;
        return "file://" + absolute.split("/").map(segment => encodeURIComponent(segment)).join("/");
    }

    function refreshOutputs(invalidate: bool): void {
        if (invalidate) {
            outputsKnown = false;
            ProtocolGate.setOutputState([], false);
            if (outputQuery.running)
                refreshAgain = true;
        }
        if (!outputQuery.running)
            outputQuery.running = true;
    }

    function applyOutputSnapshot(text: string): void {
        let snapshot;
        try {
            snapshot = JSON.parse(text);
        } catch (_) {
            snapshot = null;
        }
        if (!Array.isArray(snapshot) || snapshot.length === 0
                || snapshot.some(o => !o || typeof o.active !== "boolean"
                    || typeof o.name !== "string" || !o.name
                    || (o.active && (typeof o.power !== "boolean" || !o.rect)))) {
            outputsKnown = false;
            ProtocolGate.setOutputState([], false);
            return;
        }
        const next = snapshot.filter(o => o.active).map(o => ({
            name: o.name, power: o.power, width: o.rect.width, height: o.rect.height,
            transform: o.transform, scale: o.scale
        }));
        const powered = next.filter(o => o.power).map(o => o.name);
        for (const output of next) {
            const previous = outputs.find(o => o.name === output.name);
            if (output.power && previous?.power
                    && (output.width !== previous.width || output.height !== previous.height
                        || output.transform !== previous.transform || output.scale !== previous.scale))
                ProtocolGate.requireFreshPresentation(output.name);
        }
        if (JSON.stringify(next) !== JSON.stringify(outputs))
            outputs = next;
        // When all connectors are off, require an opaque surface for every
        // active connector in the fresh IPC response, not just Qt's first one.
        const tracked = ProtocolGate.trackedOutputs;
        outputsKnown = powered.length > 0
            || (next.length > 0 && next.every(o => tracked.includes(o.name)));
        ProtocolGate.setOutputState(powered, outputsKnown);
        // Each successful output check renews the launcher's readiness lease.
        if (phase === "secure")
            publishPhase();
    }

    function maybeRelease(): void {
        if (!authController.accepted || !lock.secure || releasePending)
            return;
        releasePending = true;
        releaseRetry = false;
        releaseDelay.start();
    }

    WlSessionLock {
        id: lock
        locked: true
        onSecureChanged: {
            root.publishPhase();
            root.maybeRelease();
        }
        onLockedChanged: {
            if (!locked && !authController.accepted)
                Qt.exit(1);
        }

        surface: Component {
            LockSurface {
                auth: authController
                now: clock.date
                releasing: root.releasePending
                releaseRetry: root.releaseRetry
                reducedMotion: root.reducedMotion
                stillUrl: root.mediaUrl(policy.stillPathFor(outputName))
                avatarUrl: root.mediaUrl((Quickshell.env("HOME") || "") + "/.config/gtklock/avatar.jpeg")
                videoUrl: root.mediaUrl(policy.videoPathFor(outputName))
                playVideo: policy.animateAll ? policy.allowVideo(outputName) && String(videoUrl) !== ""
                    : outputName !== "" && outputName === root.animatedOutput
                onMediaFailed: reason => {
                    console.warn("TAHOE_MEDIA failed reason=" + reason + " output=" + outputName);
                    root.mediaFailed = true;
                }
                onRetryRelease: root.maybeRelease()
            }
        }
    }

    AuthController {
        id: authController
        pamConfig: Quickshell.env("TAHOE_ISOLATED_PAM") === "1"
            ? Quickshell.env("TAHOE_PAM_CONFIG") : "swaylock"
        pamConfigDirectory: Quickshell.env("TAHOE_ISOLATED_PAM") === "1"
            ? Quickshell.env("TAHOE_PAM_DIR") : "/etc/pam.d"
        onAuthenticated: root.maybeRelease()
    }

    PlaybackPolicy {
        id: policy
        config: root.configuration
        configValid: root.configuration !== null
        inputReady: root.phase === "secure"
        accepted: authController.accepted
        clipUsable: !root.mediaFailed && !root.reducedMotion && !root.sleepStartup
        outputs: root.outputs
        outputsKnown: root.outputsKnown
    }

    Binding {
        target: ProtocolGate
        property: "compositorLocked"
        value: lock.secure
    }

    Connections {
        target: ProtocolGate
        function onReleaseSynced() { Qt.quit(); }
    }

    Connections {
        target: I3
        function onRawEvent(event) {
            if (event.type === "output")
                root.refreshOutputs(true);
        }
    }

    Connections {
        target: PowerState
        function onSleepTransition(preparing) {
            root.refreshOutputs(true);
            if (!preparing)
                root.sleepStartup = false;
        }
    }

    Process {
        id: outputQuery
        command: [Quickshell.env("TAHOE_SWAYMSG") || "swaymsg", "-s", Quickshell.env("SWAYSOCK"),
                  "-t", "get_outputs", "-r"]
        stdout: StdioCollector { id: outputReply }
        onExited: (code, status) => {
            if (root.refreshAgain) {
                root.refreshAgain = false;
                Qt.callLater(root.refreshOutputs, false);
            } else {
                root.applyOutputSnapshot(code === 0 && status === 0 ? outputReply.text : "");
            }
        }
    }

    Timer {
        id: mediaHandoff
        interval: 20
        onTriggered: root.animatedOutput = String(root.requestedVideo) ? root.requestedOutput : ""
    }

    Timer {
        interval: 400
        repeat: true
        running: !root.releasePending
        onTriggered: root.refreshOutputs(false)
    }

    Timer {
        interval: 350
        running: outputQuery.running
        onTriggered: {
            root.applyOutputSnapshot("");
            outputQuery.signal(9);
        }
    }

    Timer {
        id: releaseDelay
        interval: root.reducedMotion ? 0 : 150
        onTriggered: {
            if (!ProtocolGate.releaseAndSync(lock)) {
                console.error("TAHOE_LOCK release acknowledgement unavailable");
                if (!ProtocolGate.releaseStarted) {
                    root.releaseRetry = true;
                    root.releasePending = false;
                }
            }
        }
    }

    SystemClock {
        id: clock
        precision: SystemClock.Minutes
    }

    FileView {
        id: phaseFile
        path: root.stateDir ? root.stateDir + "/phase" : ""
        preload: false
        atomicWrites: true
        blockWrites: true
        onSaveFailed: error => console.error("TAHOE_LOCK phase write failed", error)
    }

    FileView {
        id: configFile
        path: root.configPath
        printErrors: false
    }

    // Stop the old Loader before granting a new output access to the decoder.
    onRequestedOutputChanged: {
        animatedOutput = "";
        mediaHandoff.restart();
    }
    onRequestedVideoChanged: {
        animatedOutput = "";
        mediaHandoff.restart();
    }
    onPhaseChanged: publishPhase()
    Component.onCompleted: {
        publishPhase();
        refreshOutputs(false);
    }
}
