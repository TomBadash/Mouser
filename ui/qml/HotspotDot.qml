import QtQuick
import "Theme.js" as Theme

/*  A single clickable hotspot dot placed over the mouse image.
    Position is given as normalised coordinates (0-1) within the
    source image, so it adapts when the image is scaled.

    An annotation label with a connecting line is drawn from the
    dot to an offset position.                                    */

Item {
    id: hotspot
    readonly property var theme: Theme.palette(uiState.darkMode)

    // ── Required properties ───────────────────────────────────
    required property var imgItem         // the Image element
    required property real normX          // 0-1 x in source image
    required property real normY          // 0-1 y in source image
    required property string buttonKey    // config key (e.g. "middle")
    property bool isHScroll: false        // true for horizontal scroll dot

    property string label: ""
    property string sublabel: ""
    property string iconName: ""          // icon of the current action
    readonly property real iconRoom: iconName ? 28 : 0
    property string labelSide: "right"    // "left" or "right"
    property real labelOffX: 120          // x offset for annotation
    property real labelOffY: -30          // y offset for annotation

    // ── Computed centre ───────────────────────────────────────
    property real cx: imgItem.x + imgItem.offX + normX * imgItem.paintedWidth
    property real cy: imgItem.y + imgItem.offY + normY * imgItem.paintedHeight

    property bool isSelected: isHScroll ? mousePage.selectedButton === "hscroll_left"
                                        : mousePage.selectedButton === buttonKey
    property bool isPressed: false        // held down on the real mouse
    property bool isHovered: dotMa.containsMouse
    // Pulse only for a selection the user can actually see: a hidden or
    // background window must not keep the scene graph rendering (it repaints
    // the whole window per frame — docs/cpu-usage-review.md).
    readonly property bool pulseWanted: isSelected && mousePage.windowInFront
    onPulseWantedChanged: {
        if (pulseWanted)
            pulseAnimation.start()
        else
            pulseAnimation.stop()
    }
    Component.onCompleted: if (pulseWanted) pulseAnimation.start()
    property real labelHeight: labelCol.implicitHeight + 14
    // The offsets place each label beside the mouse. In a narrow window the
    // label gets narrower there: on the other side of its anchor it would
    // cover the mouse and the other buttons.
    property real naturalLabelWidth: Math.max(
        titleText.implicitWidth,
        sublabelText.visible ? Math.min(sublabelText.implicitWidth, 220) : 0) + 20 + iconRoom
    property real labelRoom: labelSide === "left"
                             ? cx + labelOffX - 14 - 8
                             : width - 8 - (cx + labelOffX + 6)
    property real labelWidth: Math.min(naturalLabelWidth, Math.max(110, labelRoom))
    property real unclampedLabelX: labelSide === "left"
                                   ? cx + labelOffX - labelWidth - 14
                                   : cx + labelOffX + 6
    property real labelX: Math.max(8, Math.min(width - labelWidth - 8, unclampedLabelX))
    property real labelY: Math.max(8, Math.min(height - labelHeight - 8, cy + labelOffY - 8))
    property real labelCenterX: labelX + labelWidth / 2
    property bool sourceIsRightOfLabel: cx >= labelCenterX
    property real lineEndX: sourceIsRightOfLabel
                            ? labelX + labelWidth - 6
                            : labelX + 6
    property real lineEndY: labelY + labelHeight / 2

    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: label

    function triggerSelection() {
        if (isHScroll)
            mousePage.selectHScroll()
        else
            mousePage.selectButton(buttonKey)
    }

    Keys.onReturnPressed: triggerSelection()
    Keys.onEnterPressed: triggerSelection()
    Keys.onSpacePressed: triggerSelection()

    // ── Light while the real button is held ───────────────────
    Rectangle {
        x: cx - width / 2
        y: cy - height / 2
        width: 52; height: 52; radius: 26
        color: Qt.alpha(theme.accent, 0.45)
        border { width: 2; color: theme.accentHover }
        opacity: isPressed ? 1 : 0
        scale: isPressed ? 1 : 0.5
        // On at once, off slowly, so that a short click is seen too.
        Behavior on opacity {
            NumberAnimation { duration: isPressed ? 40 : 450; easing.type: Easing.InQuad }
        }
        Behavior on scale {
            NumberAnimation { duration: isPressed ? 90 : 450; easing.type: Easing.OutQuad }
        }
    }

    // ── Glow ring ─────────────────────────────────────────────
    Rectangle {
        id: glow
        x: cx - width / 2
        y: cy - height / 2
        width: 30; height: 30; radius: 15
        color: "transparent"
        border.width: isSelected || hotspot.activeFocus ? 2 : 1
        border.color: isSelected || hotspot.activeFocus
                      ? theme.accent
                      : Qt.rgba(0, 0.83, 0.67, 0.3)
        opacity: isSelected || isHovered || hotspot.activeFocus ? 1 : 0.6

        Behavior on opacity { NumberAnimation { duration: 200 } }
        Behavior on border.width { NumberAnimation { duration: 150 } }

        // Selected-state pulse. A frame of it dirties this item, and Qt Quick
        // then repaints the whole window, so it runs a few cycles to confirm
        // the selection and then leaves the static accent ring behind. Driven
        // by start()/stop() rather than a bound `running`: the animation clears
        // its own running flag when the last cycle ends, which would drop the
        // binding for good.
        SequentialAnimation on scale {
            id: pulseAnimation
            loops: 3
            onStopped: glow.scale = 1.0
            NumberAnimation { from: 1.0; to: 1.25; duration: 800; easing.type: Easing.InOutQuad }
            NumberAnimation { from: 1.25; to: 1.0; duration: 800; easing.type: Easing.InOutQuad }
        }
    }

    // ── Dot ───────────────────────────────────────────────────
    Rectangle {
        id: dot
        x: cx - width / 2
        y: cy - height / 2
        width: 16; height: 16; radius: 8
        color: isSelected ? theme.accentHover : theme.accent
        border.width: 2
        border.color: hotspot.activeFocus ? theme.textPrimary : Qt.rgba(0, 0, 0, 0.3)

        scale: isHovered ? 1.2 : 1.0
        Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }
        Behavior on color { ColorAnimation { duration: 150 } }
    }

    // ── Click area (larger than the dot for easier targeting) ─
    MouseArea {
        id: dotMa
        x: cx - 18
        y: cy - 18
        width: 36; height: 36
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: hotspot.triggerSelection()
    }

    // ── Connecting line ───────────────────────────────────────
    Canvas {
        id: lineCanvas
        anchors.fill: parent
        z: 0
        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            ctx.strokeStyle = isSelected ? theme.accent : Qt.rgba(0, 0.83, 0.67, 0.35)
            ctx.lineWidth = 1
            ctx.setLineDash([4, 3])
            ctx.beginPath()
            ctx.moveTo(cx, cy)
            ctx.lineTo(lineEndX, lineEndY)
            ctx.stroke()
        }

        // Repaint when position or selection changes
        Connections {
            target: hotspot
            function onCxChanged() { lineCanvas.requestPaint() }
            function onCyChanged() { lineCanvas.requestPaint() }
            function onIsSelectedChanged() { lineCanvas.requestPaint() }
            function onLabelXChanged() { lineCanvas.requestPaint() }
            function onLabelYChanged() { lineCanvas.requestPaint() }
        }
        Component.onCompleted: requestPaint()
    }

    // ── Annotation label ──────────────────────────────────────
    Rectangle {
        id: labelBg
        z: 2
        x: labelX
        y: labelY
        width: labelWidth
        height: labelHeight
        radius: 8
        color: isSelected
               ? (uiState.darkMode
                  ? Qt.rgba(0, 0.83, 0.67, 0.12)
                  : Qt.rgba(0.82, 0.97, 0.93, 0.9))
                          : uiState.darkMode ? Qt.rgba(0, 0, 0, 0.35) : Qt.rgba(1, 1, 1, 0.92)
        border.width: isPressed ? 2 : isSelected || hotspot.activeFocus ? 1 : 0
        border.color: isPressed ? theme.accent : Qt.rgba(0, 0.83, 0.67, 0.3)

        Behavior on color { ColorAnimation { duration: 200 } }

        AppIcon {
            visible: hotspot.iconName !== ""
            anchors {
                left: parent.left; leftMargin: 10
                verticalCenter: parent.verticalCenter
            }
            width: 18; height: 18
            name: hotspot.iconName
            iconColor: isSelected ? theme.accent : theme.textSecondary
        }

        Column {
            id: labelCol
            anchors {
                left: parent.left; leftMargin: 10 + hotspot.iconRoom
                verticalCenter: parent.verticalCenter
            }
            spacing: 1

            Text {
                id: titleText
                width: hotspot.labelWidth - 20 - hotspot.iconRoom
                elide: Text.ElideRight
                // lm.strings read creates a binding dependency → auto-updates on language change
                text: { var _lang = lm.strings; return lm.trButton(hotspot.label) }
                font { family: uiState.fontFamily; pixelSize: 12; bold: true }
                color: isSelected ? theme.accent : theme.textPrimary
            }

            Text {
                id: sublabelText
                text: { var _lang = lm.strings; return lm.trAction(hotspot.sublabel) }
                font { family: uiState.fontFamily; pixelSize: 10 }
                color: theme.textSecondary
                visible: hotspot.sublabel !== ""
                width: hotspot.labelWidth - 20 - hotspot.iconRoom
                elide: Text.ElideRight
            }
        }

        // Make label clickable too
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: hotspot.triggerSelection()
        }
    }

    // ── Small dot at the end of the line ──────────────────────
    Rectangle {
        z: 1
        x: lineEndX - 3
        y: lineEndY - 3
        width: 6; height: 6; radius: 3
        color: isSelected ? theme.accent : Qt.rgba(0, 0.83, 0.67, 0.5)
    }
}
