import QtQuick
import QtQuick.Shapes

// Reusable clock/date block. `now` is injectable so midnight rollover and
// timezone behavior can be checked without changing the system clock.
Column {
    id: root

    property date now: new Date()
    property int clockSize: 104
    property int dateSize: 22
    property string fontFamily: "Noto Sans"

    readonly property string timeText: Qt.formatTime(now, "HH:mm")
    readonly property string dateText: now.toLocaleDateString(Qt.locale(), Locale.LongFormat)
    readonly property string clockFontFamily: clockFont.status === FontLoader.Ready
        ? clockFont.font.family : root.fontFamily
    readonly property string dateFontFamily: dateFont.status === FontLoader.Ready
        ? dateFont.font.family : root.fontFamily

    spacing: 20

    FontLoader {
        id: clockFont
        source: Qt.resolvedUrl("assets/fonts/Nunito-Clock.ttf")
    }

    FontLoader {
        id: dateFont
        source: Qt.resolvedUrl("assets/fonts/Nunito-Date.ttf")
    }

    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        text: root.dateText
        color: "#f7fbf8"
        renderType: Text.CurveRendering
        font.family: root.dateFontFamily
        font.pixelSize: root.dateSize
        font.weight: dateFont.status === FontLoader.Ready ? Font.Normal : Font.DemiBold
        font.hintingPreference: Font.PreferNoHinting
        layer.enabled: true
        layer.smooth: true
        layer.mipmap: true
        layer.textureSize: Qt.size(Math.max(1, Math.ceil(width * 2)),
                                   Math.max(1, Math.ceil(height * 2)))
    }

    Shape {
        id: clockFace
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.ceil(ink.width) + 8
        height: Math.ceil(ink.height) + 8
        preferredRendererType: Shape.CurveRenderer
        layer.enabled: true
        layer.smooth: true
        layer.mipmap: true
        layer.textureSize: Qt.size(Math.max(1, Math.round(width * 2)),
                                   Math.max(1, Math.round(height * 2)))
        readonly property rect ink: metrics.tightBoundingRect

        TextMetrics {
            id: metrics
            text: numerals.text
            font: numerals.font
        }

        // Fill the font outline directly. There is no texture mask or
        // offset duplicate to add a fringe outside the antialiased edges.
        ShapePath {
            strokeColor: "transparent"
            fillRule: ShapePath.WindingFill
            fillGradient: LinearGradient {
                x1: 0; y1: 0
                x2: 0; y2: clockFace.height
                GradientStop { position: 0.00; color: "#ffffffff" }
                GradientStop { position: 0.28; color: "#faf5fffe" }
                GradientStop { position: 0.61; color: "#e4c7e2e8" }
                GradientStop { position: 1.00; color: "#f3e2f1f5" }
            }

            PathText {
                id: numerals
                x: 4 - clockFace.ink.x
                y: 4
                text: root.timeText
                font.family: root.clockFontFamily
                font.pixelSize: root.clockSize
                font.weight: clockFont.status === FontLoader.Ready ? Font.Normal : Font.Bold
            }
        }
    }
}
