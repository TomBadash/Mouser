import QtQuick
import "Theme.js" as Theme

// The Actions Ring as it looks on screen, with a place to click for every slot.
Item {
    id: ring

    readonly property var theme: Theme.palette(uiState.darkMode)
    property int slotCount: 4
    property int selectedSlot: -1
    // Called with a slot index; each returns the text or icon file to show.
    property var nameForSlot: function(slot) { return "" }
    property var iconForSlot: function(slot) { return "" }
    property var directionForSlot: function(slot) { return "" }
    signal slotClicked(int slot)

    readonly property real outerRadius: width / 2 - 2
    readonly property real innerRadius: outerRadius * 0.3
    readonly property real contentRadius:
        innerRadius + (outerRadius - innerRadius) * (slotCount > 4 ? 0.6 : 0.53)
    readonly property int shownSlot: hoveredSlot >= 0 ? hoveredSlot : selectedSlot
    property int hoveredSlot: -1

    implicitWidth: 340
    implicitHeight: 340

    // Slots go clockwise, and the first one is centred on the top.
    function slotAt(x, y) {
        var dx = x - width / 2, dy = y - height / 2
        var distance = Math.sqrt(dx * dx + dy * dy)
        if (distance < innerRadius || distance > outerRadius)
            return -1
        var turn = Math.atan2(dx, -dy) / (2 * Math.PI)
        return (Math.round(turn * slotCount) + slotCount) % slotCount
    }

    onSlotCountChanged: { hoveredSlot = -1; canvas.requestPaint() }
    onHoveredSlotChanged: canvas.requestPaint()
    onSelectedSlotChanged: canvas.requestPaint()
    onThemeChanged: canvas.requestPaint()

    Canvas {
        id: canvas
        anchors.fill: parent

        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            var cx = width / 2, cy = height / 2
            var outer = ring.outerRadius, inner = ring.innerRadius
            var span = 2 * Math.PI / ring.slotCount
            var gap = 3     // pixels, the same along the whole edge
            for (var i = 0; i < ring.slotCount; i++) {
                var middle = i * span - Math.PI / 2
                var start = middle - span / 2, end = middle + span / 2
                var selected = i === ring.selectedSlot
                ctx.beginPath()
                ctx.arc(cx, cy, outer, start + gap / outer, end - gap / outer, false)
                ctx.arc(cx, cy, inner, end - gap / inner, start + gap / inner, true)
                ctx.closePath()
                ctx.fillStyle = selected ? ring.theme.accentDim
                              : i === ring.hoveredSlot ? ring.theme.bgCardHover
                              : ring.theme.bgSubtle
                ctx.fill()
                ctx.lineWidth = selected ? 2 : 1
                ctx.strokeStyle = selected ? ring.theme.accent : ring.theme.border
                ctx.stroke()
            }
        }
    }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: ring.hoveredSlot >= 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
        onPositionChanged: function(mouse) {
            ring.hoveredSlot = ring.slotAt(mouse.x, mouse.y)
        }
        onExited: ring.hoveredSlot = -1
        onClicked: function(mouse) {
            var slot = ring.slotAt(mouse.x, mouse.y)
            if (slot >= 0)
                ring.slotClicked(slot)
        }
    }

    Text {
        anchors.centerIn: parent
        width: ring.innerRadius * 1.6
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        text: ring.shownSlot >= 0 ? ring.directionForSlot(ring.shownSlot) : ""
        font { family: uiState.fontFamily; pixelSize: 13; bold: true }
        color: ring.theme.textSecondary
    }

    Repeater {
        model: ring.slotCount

        delegate: Item {
            id: place
            required property int index
            readonly property real angle: index * 2 * Math.PI / ring.slotCount
            readonly property bool selected: index === ring.selectedSlot
            readonly property string iconName: ring.iconForSlot(index)
            readonly property string actionName: ring.nameForSlot(index)

            width: ring.slotCount > 4 ? 82 : 108
            height: 76
            x: ring.width / 2 + ring.contentRadius * Math.sin(angle) - width / 2
            y: ring.height / 2 - ring.contentRadius * Math.cos(angle) - height / 2

            activeFocusOnTab: true
            Keys.onReturnPressed: ring.slotClicked(index)
            Keys.onEnterPressed: ring.slotClicked(index)
            Keys.onSpacePressed: ring.slotClicked(index)
            Accessible.role: Accessible.Button
            Accessible.name: ring.directionForSlot(index) + ": " + actionName
            Accessible.onPressAction: ring.slotClicked(index)

            Rectangle {
                anchors.fill: parent
                visible: place.activeFocus
                radius: 10
                color: "transparent"
                border { width: 2; color: ring.theme.accent }
            }

            Column {
                anchors.centerIn: parent
                width: parent.width - 6
                spacing: 6

                AppIcon {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: place.iconName !== ""
                    width: 28; height: 28
                    name: place.iconName
                    iconColor: place.selected ? ring.theme.accent
                                              : ring.theme.textPrimary
                }

                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    text: place.actionName
                    wrapMode: Text.Wrap
                    maximumLineCount: place.iconName !== "" ? 2 : 3
                    elide: Text.ElideRight
                    font {
                        family: uiState.fontFamily
                        pixelSize: place.iconName !== "" ? 11 : 13
                        bold: place.iconName === ""
                    }
                    color: place.selected ? ring.theme.accent
                         : place.iconName !== "" ? ring.theme.textSecondary
                                                 : ring.theme.textPrimary
                }
            }
        }
    }
}
