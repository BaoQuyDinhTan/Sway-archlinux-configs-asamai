pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Effects
import QtQuick.Shapes
import Quickshell.Wayland
import Tahoe.Lock

WlSessionLockSurface {
    id: surface

    required property AuthController auth
    required property date now
    required property bool releasing
    required property bool releaseRetry
    required property bool reducedMotion
    required property url stillUrl
    required property url avatarUrl
    required property url videoUrl
    required property bool playVideo
    readonly property string outputName: screen?.name ?? ""
    color: "#102a32"

    signal mediaFailed(string reason)
    signal retryRelease()

    Rectangle {
        anchors.fill: parent
        color: surface.color

        Image {
            anchors.fill: parent
            source: surface.stillUrl
            fillMode: Image.PreserveAspectCrop
            asynchronous: true
        }

        Loader {
            id: video
            anchors.fill: parent
            active: false
            asynchronous: true
            onStatusChanged: {
                if (status === Loader.Error)
                    surface.mediaFailed("loader_error");
            }
        }

        Item {
            id: interfaceLayer
            anchors.fill: parent
            opacity: surface.releasing ? 0 : 1
            Behavior on opacity {
                NumberAnimation { duration: surface.reducedMotion ? 0 : 150 }
            }

            LockClock {
                anchors.centerIn: parent
                anchors.verticalCenterOffset: Math.max(-interfaceLayer.height * 0.35,
                    -interfaceLayer.height / 2 + height / 2 + 24)
                now: surface.now
                clockSize: Math.round(Math.min(152, interfaceLayer.width * 0.22,
                                               interfaceLayer.height * 0.19))
                dateSize: Math.round(Math.min(24, Math.max(14, clockSize / 5.5)))
            }

            Item {
                id: authentication
                anchors.centerIn: parent
                anchors.verticalCenterOffset: Math.min(interfaceLayer.height * 0.36,
                    interfaceLayer.height / 2 - height / 2 - 118)
                width: Math.max(80, Math.min(296, interfaceLayer.width - 48))
                height: avatar.height
                readonly property string displayName: surface.auth.pamUser
                    ? surface.auth.pamUser.slice(0, 1).toUpperCase() + surface.auth.pamUser.slice(1)
                    : ""
                readonly property bool passwordRevealed: surface.auth.draft.length > 0
                    || surface.auth.statusText !== ""
                    || surface.auth.phase === "verifying" || surface.releaseRetry

                FontLoader {
                    id: nameFont
                    source: Qt.resolvedUrl("assets/fonts/Nunito-Date.ttf")
                }

                onPasswordRevealedChanged: {
                    if (passwordRevealed && input.activeFocus)
                        console.info("TAHOE_UI password_revealed output=" + surface.outputName);
                }

                Item {
                    id: avatar
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.max(44, Math.min(72, Math.round(interfaceLayer.height * 0.10)))
                    height: width

                    Shape {
                        id: avatarMask
                        anchors.fill: parent
                        preferredRendererType: Shape.CurveRenderer
                        layer.enabled: true
                        layer.smooth: true
                        layer.mipmap: true
                        layer.textureSize: Qt.size(avatar.width * 4, avatar.height * 4)
                        visible: false

                        ShapePath {
                            strokeColor: "transparent"
                            fillColor: "white"
                            PathAngleArc {
                                centerX: avatar.width / 2
                                centerY: avatar.height / 2
                                radiusX: avatar.width / 2 - 1.0
                                radiusY: avatar.height / 2 - 1.0
                                startAngle: 0
                                sweepAngle: 360
                            }
                        }
                    }

                    Shape {
                        anchors.fill: parent
                        preferredRendererType: Shape.CurveRenderer
                        visible: portrait.status !== Image.Ready

                        ShapePath {
                            strokeColor: "transparent"
                            fillColor: "#bb143039"
                            PathAngleArc {
                                centerX: avatar.width / 2
                                centerY: avatar.height / 2
                                radiusX: avatar.width / 2 - 1.0
                                radiusY: avatar.height / 2 - 1.0
                                startAngle: 0
                                sweepAngle: 360
                            }
                        }
                    }

                    Image {
                        id: portrait
                        anchors.fill: parent
                        source: surface.avatarUrl
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                        smooth: true
                        mipmap: true
                        sourceSize.width: 256
                        sourceSize.height: 256
                        layer.enabled: true
                        layer.smooth: true
                        layer.textureSize: Qt.size(avatar.width * 2, avatar.height * 2)
                        visible: false
                    }

                    MultiEffect {
                        anchors.fill: parent
                        source: portrait
                        maskEnabled: true
                        maskSource: avatarMask
                        maskThresholdMin: 0.5
                        maskSpreadAtMin: 1.0
                        antialiasing: true
                        visible: portrait.status === Image.Ready
                    }

                    Text {
                        anchors.centerIn: parent
                        visible: portrait.status !== Image.Ready
                        text: surface.auth.pamUser.slice(0, 1).toUpperCase()
                        color: "#edf7f4"
                        font.pixelSize: avatar.width * 0.42
                    }

                    Shape {
                        anchors.fill: parent
                        preferredRendererType: Shape.CurveRenderer
                        layer.enabled: true
                        layer.smooth: true
                        layer.mipmap: true
                        layer.textureSize: Qt.size(avatar.width * 4, avatar.height * 4)

                        ShapePath {
                            fillColor: "transparent"
                            strokeColor: "#78eef8f5"
                            strokeWidth: 1.5
                            PathAngleArc {
                                centerX: avatar.width / 2
                                centerY: avatar.height / 2
                                radiusX: avatar.width / 2 - 1.0
                                radiusY: avatar.height / 2 - 1.0
                                startAngle: 0
                                sweepAngle: 360
                            }
                        }
                    }
                }

                Text {
                    id: userName
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: avatar.bottom
                    anchors.topMargin: 8
                    text: authentication.displayName
                    color: "#f7fbf8"
                    renderType: Text.CurveRendering
                    font.family: nameFont.status === FontLoader.Ready ? nameFont.font.family : "Noto Sans"
                    font.pixelSize: 18
                    font.weight: nameFont.status === FontLoader.Ready ? Font.Normal : Font.DemiBold
                    font.hintingPreference: Font.PreferNoHinting
                    layer.enabled: true
                    layer.smooth: true
                    layer.mipmap: true
                    layer.textureSize: Qt.size(Math.max(1, Math.ceil(width * 2)),
                                               Math.max(1, Math.ceil(height * 2)))
                }

                Text {
                    id: idleHint
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: userName.bottom
                    anchors.topMargin: 5
                    text: "Touch ID or Enter Password"
                    opacity: authentication.passwordRevealed ? 0 : 0.9
                    color: "#e6f4f0"
                    renderType: Text.CurveRendering
                    font.family: "Noto Sans"
                    font.pixelSize: 13
                    font.weight: Font.Medium
                    font.hintingPreference: Font.PreferNoHinting
                    layer.enabled: true
                    layer.smooth: true
                    layer.mipmap: true
                    layer.textureSize: Qt.size(Math.max(1, Math.ceil(width * 2)),
                                               Math.max(1, Math.ceil(height * 2)))
                    Behavior on opacity {
                        NumberAnimation { duration: surface.reducedMotion ? 0 : 140 }
                    }
                }

                Rectangle {
                    id: field
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: userName.bottom
                    anchors.topMargin: 10
                    height: 40
                    radius: height / 2
                    opacity: authentication.passwordRevealed ? 1 : 0
                    color: "#ce102831"
                    border.width: input.activeFocus ? 2 : 1
                    border.color: input.activeFocus ? "#c8eee5" : "#93dbede7"
                    Behavior on opacity {
                        NumberAnimation { duration: surface.reducedMotion ? 0 : 140 }
                    }

                    Text {
                        anchors.fill: input
                        visible: input.text.length === 0 && !surface.auth.accepted
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        text: "Password"
                        color: "#d6ede8"
                        font: input.font
                    }

                    TextInput {
                        id: input
                        anchors.fill: parent
                        anchors.leftMargin: 18
                        anchors.rightMargin: 18
                        horizontalAlignment: TextInput.AlignHCenter
                        verticalAlignment: TextInput.AlignVCenter
                        color: "#fffaf0"
                        selectionColor: "#426d6b"
                        selectedTextColor: "#ffffff"
                        clip: true
                        font.family: "Noto Sans"
                        font.pixelSize: 18
                        echoMode: TextInput.Password
                        passwordMaskDelay: 0
                        selectByMouse: false
                        maximumLength: 2147483647
                        activeFocusOnPress: false
                        focus: true
                        readOnly: surface.auth.accepted || surface.auth.phase === "verifying"
                        inputMethodHints: Qt.ImhHiddenText | Qt.ImhSensitiveData
                            | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                        Accessible.name: "Password"
                        onTextEdited: surface.auth.setDraft(text)

                        function clipboardShortcut(event): bool {
                            const ctrl = event.modifiers & Qt.ControlModifier;
                            const shift = event.modifiers & Qt.ShiftModifier;
                            return (ctrl && [Qt.Key_C, Qt.Key_V, Qt.Key_X, Qt.Key_Insert].includes(event.key))
                                || (shift && [Qt.Key_Insert, Qt.Key_Delete].includes(event.key));
                        }

                        Keys.onShortcutOverride: (event) => {
                            if (clipboardShortcut(event))
                                event.accepted = true;
                        }
                        Keys.onPressed: (event) => {
                            if (clipboardShortcut(event)) {
                                event.accepted = true;
                            } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                event.accepted = true;
                                if (surface.releaseRetry)
                                    surface.retryRelease();
                                else
                                    surface.auth.submit();
                            } else if (event.key === Qt.Key_Escape) {
                                event.accepted = true;
                                surface.auth.cancel();
                            }
                        }
                        onActiveFocusChanged: {
                            if (activeFocus)
                                console.info("TAHOE_UI prompt_focused output=" + surface.outputName);
                        }
                        Component.onCompleted: {
                            text = surface.auth.draft;
                            forceActiveFocus();
                        }
                        Connections {
                            target: surface.auth
                            function onDraftChanged() {
                                if (input.text !== surface.auth.draft)
                                    input.text = surface.auth.draft;
                            }
                        }
                    }

                    // Even a middle-button PRIMARY paste goes through the
                    // pointer blocker; the field is keyboard-only.
                    MouseArea {
                        anchors.fill: parent
                        acceptedButtons: Qt.AllButtons
                    }
                }

                Text {
                    anchors.left: field.left
                    anchors.right: field.right
                    anchors.top: field.bottom
                    anchors.topMargin: 6
                    opacity: authentication.passwordRevealed ? 1 : 0
                    text: surface.releaseRetry ? "Could not unlock. Press Enter to retry."
                        : surface.auth.statusText
                        || (surface.auth.phase === "verifying" ? "Verifying…" : "Touch ID or Enter Password")
                    horizontalAlignment: Text.AlignHCenter
                    color: surface.releaseRetry || surface.auth.statusIsError ? "#ffd0bd" : "#e6f4f0"
                    renderType: Text.CurveRendering
                    font.family: input.font.family
                    font.pixelSize: surface.releaseRetry || surface.auth.statusIsError ? 14 : 13
                    font.weight: surface.releaseRetry || surface.auth.statusIsError ? Font.Normal : Font.Medium
                    font.hintingPreference: Font.PreferNoHinting
                    layer.enabled: true
                    layer.smooth: true
                    layer.mipmap: true
                    layer.textureSize: Qt.size(Math.max(1, Math.ceil(width * 2)),
                                               Math.max(1, Math.ceil(height * 2)))
                    wrapMode: Text.Wrap
                    Behavior on opacity {
                        NumberAnimation { duration: surface.reducedMotion ? 0 : 140 }
                    }
                }
            }
        }
    }

    SurfaceGate {}

    function updateVideo(): void {
        if (video.item)
            video.item.stopPlayback();
        video.active = false;
        if (playVideo && String(videoUrl) && outputName) {
            video.setSource(Qt.resolvedUrl("VideoBackdrop.qml"), {
                sourceUrl: surface.videoUrl,
                outputName: surface.outputName
            });
            video.active = true;
        }
    }

    onPlayVideoChanged: updateVideo()
    onVideoUrlChanged: { if (playVideo) updateVideo(); }

    Connections {
        target: video.item
        function onFailed(reason) { surface.mediaFailed(reason); }
    }
}
