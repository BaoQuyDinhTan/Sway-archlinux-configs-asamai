pragma ComponentBehavior: Bound

import QtQuick
import QtMultimedia
import Quickshell

// Loaded only for the selected output. The parent destroys this whole item
// whenever permission is revoked; the lock surface owns the still and UI.
Item {
    id: backdrop

    required property url sourceUrl
    required property string outputName
    property bool stopping: false
    property bool firstFrame: false
    property double lastFrameAt: Date.now()
    readonly property real startupTimeout: timeout("TAHOE_MEDIA_START_TIMEOUT_MS", 6000)
    readonly property real stallTimeout: timeout("TAHOE_MEDIA_STALL_TIMEOUT_MS", 5000)

    signal failed(string reason)

    function timeout(variable: string, defaultMs: int): real {
        const value = Number(Quickshell.env(variable));
        return Number.isFinite(value) && value >= 50 ? Math.min(value, 60000) : defaultMs;
    }

    function stopPlayback(): void {
        stopping = true;
        player.stop();
        player.source = "";
        video.clearOutput();
    }

    function fail(reason: string): void {
        if (stopping)
            return;
        stopPlayback();
        failed(reason);
    }

    MediaPlayer {
        id: player
        videoOutput: video
        activeAudioTrack: -1
        activeSubtitleTrack: -1
        loops: MediaPlayer.Infinite
        autoPlay: true
        source: backdrop.sourceUrl

        onErrorOccurred: () => backdrop.fail("media_error")
        onMediaStatusChanged: {
            if (mediaStatus === MediaPlayer.InvalidMedia)
                backdrop.fail("invalid_media");
        }
    }

    VideoOutput {
        id: video
        anchors.fill: parent
        fillMode: VideoOutput.PreserveAspectCrop
        endOfStreamPolicy: VideoOutput.KeepLastFrame
        opacity: backdrop.firstFrame ? 1 : 0
        Behavior on opacity {
            NumberAnimation { duration: 200; easing.type: Easing.OutCubic }
        }
    }

    Connections {
        target: video.videoSink as VideoSink
        function onVideoFrameChanged() {
            const size = video.videoSink.videoSize;
            if (backdrop.stopping || size.width <= 0 || size.height <= 0)
                return;
            backdrop.lastFrameAt = Date.now();
            if (!backdrop.firstFrame) {
                backdrop.firstFrame = true;
                console.info("TAHOE_MEDIA first_frame output=" + backdrop.outputName);
            }
        }
    }

    Timer {
        interval: 150
        repeat: true
        running: !backdrop.stopping
        onTriggered: {
            const limit = backdrop.firstFrame ? backdrop.stallTimeout : backdrop.startupTimeout;
            if (Date.now() - backdrop.lastFrameAt > limit)
                backdrop.fail(backdrop.firstFrame ? "frame_stall" : "startup_timeout");
        }
    }

    Component.onCompleted: console.info("TAHOE_MEDIA decoder_start output=" + outputName
                                         + " file=" + String(sourceUrl).split("/").pop())
    Component.onDestruction: console.info("TAHOE_MEDIA decoder_teardown output=" + outputName)
}
