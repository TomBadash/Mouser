import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import "Theme.js" as Theme

// Side panel that picks an action, grouped by category. Used for the slots of
// the Actions Ring and for the buttons of the mouse.
Rectangle {
    id: panel

    readonly property var theme: Theme.palette(uiState.darkMode)
    property string heading: ""
    property string currentAction: "none"
    property string currentLabel: ""
    property string openCategory: ""
    property var hiddenActions: []

    // A button can hold several actions, one for each direction. They are
    // listed above the categories: [{ key, label, actionName, icon }].
    property var targets: []
    property string currentTarget: ""
    signal targetPicked(string key)

    // Row that turns Gesture Swipe on and off.
    property bool gestureOffered: false
    property bool gestureOn: false
    signal gestureToggled(bool on)

    signal actionPicked(string actionId)
    signal closeRequested()

    color: theme.bgElevated

    function isCurrent(actionId) {
        return actionId === "__custom__" ? currentAction.startsWith("custom:")
                                         : actionId === currentAction
    }

    // Opens the category of the current action and brings it into view.
    function revealCurrent() {
        var categories = backend.ringActionCategories
        openCategory = ""
        for (var i = 0; i < categories.length; i++)
            if (categories[i].actions.some(function(a) { return isCurrent(a.id) }))
                openCategory = categories[i].category
        Qt.callLater(scrollToOpenCategory)
    }

    function scrollToOpenCategory() {
        for (var i = 0; i < sections.count; i++) {
            var section = sections.itemAt(i)
            if (section && section.open) {
                categoryColumn.forceLayout()
                list.contentY = Math.max(0, Math.min(
                    section.y, categoryColumn.height - list.height))
                return
            }
        }
    }

    Rectangle {
        width: 1
        height: parent.height
        color: panel.theme.border
    }

    Item {
        id: header
        width: parent.width
        height: 84

        Column {
            anchors {
                left: parent.left; leftMargin: 20
                right: closeButton.left; rightMargin: 8
                verticalCenter: parent.verticalCenter
            }
            spacing: 3

            Text {
                width: parent.width
                text: panel.heading
                elide: Text.ElideRight
                font { family: uiState.fontFamily; pixelSize: 18; bold: true }
                color: panel.theme.textPrimary
            }
            Text {
                width: parent.width
                text: lm.strings["ring.pick_action"]
                elide: Text.ElideRight
                font { family: uiState.fontFamily; pixelSize: 12 }
                color: panel.theme.textSecondary
            }
        }

        Rectangle {
            id: closeButton
            anchors {
                right: parent.right; rightMargin: 16
                verticalCenter: parent.verticalCenter
            }
            width: 34; height: 34; radius: 10
            color: closeMouse.containsMouse ? panel.theme.bgCardHover : "transparent"
            border { width: activeFocus ? 2 : 0; color: panel.theme.accent }
            activeFocusOnTab: true
            Keys.onReturnPressed: panel.closeRequested()
            Keys.onSpacePressed: panel.closeRequested()
            Accessible.role: Accessible.Button
            Accessible.name: lm.strings["ring.close_picker"]
            Accessible.onPressAction: panel.closeRequested()

            AppIcon {
                anchors.centerIn: parent
                width: 16; height: 16
                name: "x"
                iconColor: panel.theme.textSecondary
            }
            MouseArea {
                id: closeMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: panel.closeRequested()
            }
        }
    }

    Rectangle {
        anchors.bottom: header.bottom
        width: parent.width
        height: 1
        color: panel.theme.border
    }

    Column {
        id: targetColumn
        anchors {
            top: header.bottom
            left: parent.left; right: parent.right
            leftMargin: 1
        }
        topPadding: visible ? 8 : 0
        bottomPadding: visible ? 8 : 0
        visible: panel.gestureOffered || panel.targets.length > 0
        height: visible ? implicitHeight : 0

        PanelRow {
            width: parent.width
            visible: panel.gestureOffered
            iconName: "hand-swipe-right"
            label: lm.strings["mouse.gesture_swipe"]
            detail: lm.strings["mouse.gesture_swipe_desc"]
            bold: true
            tint: panel.gestureOn ? panel.theme.accent : panel.theme.textPrimary
            Accessible.role: Accessible.CheckBox
            Accessible.checkable: true
            Accessible.checked: panel.gestureOn
            onPicked: panel.gestureToggled(!panel.gestureOn)

            Rectangle {
                anchors {
                    right: parent.right; rightMargin: 18
                    verticalCenter: parent.verticalCenter
                }
                width: 34; height: 20; radius: 10
                color: panel.gestureOn ? panel.theme.accent : "transparent"
                border {
                    width: panel.gestureOn ? 0 : 1
                    color: panel.theme.textDim
                }
                Rectangle {
                    y: 4
                    x: panel.gestureOn ? parent.width - width - 4 : 4
                    width: 12; height: 12; radius: 6
                    color: panel.gestureOn ? panel.theme.bgSidebar
                                           : panel.theme.textDim
                    Behavior on x { NumberAnimation { duration: 120 } }
                }
            }
        }

        Repeater {
            model: panel.targets.length
            delegate: PanelRow {
                required property int index
                readonly property var target: panel.targets[index]
                            || ({ key: "", label: "", actionName: "", icon: "" })
                width: targetColumn.width
                minHeight: 38
                iconName: target.icon
                label: target.label
                trailing: target.actionName
                current: target.key === panel.currentTarget
                tint: current ? panel.theme.accent : panel.theme.textPrimary
                onPicked: panel.targetPicked(target.key)
            }
        }
    }

    Rectangle {
        anchors.top: targetColumn.bottom
        width: parent.width
        height: 1
        visible: targetColumn.visible
        color: panel.theme.border
    }

    Flickable {
        id: list
        anchors {
            top: targetColumn.bottom; topMargin: 1; bottom: parent.bottom
            left: parent.left; right: parent.right
            leftMargin: 1
        }
        clip: true
        contentWidth: width
        contentHeight: categoryColumn.height
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}

        Column {
            id: categoryColumn
            width: list.width
            topPadding: 8
            bottomPadding: 16

            Repeater {
                id: sections
                model: backend.ringActionCategories

                delegate: Column {
                    id: section
                    required property var modelData
                    readonly property bool open:
                        panel.openCategory === modelData.category
                    readonly property var shownActions:
                        modelData.actions.filter(function(a) {
                            return panel.hiddenActions.indexOf(a.id) < 0
                        })
                    readonly property bool holdsCurrent:
                        modelData.actions.some(function(a) {
                            return panel.isCurrent(a.id)
                        })
                    width: categoryColumn.width
                    visible: shownActions.length > 0

                    PanelRow {
                        width: parent.width
                        minHeight: 46
                        iconName: section.modelData.icon
                        label: (lm.strings, lm.trCategory(section.modelData.category))
                        bold: true
                        tint: section.holdsCurrent ? panel.theme.accent
                                                   : panel.theme.textPrimary
                        onPicked: panel.openCategory =
                            section.open ? "" : section.modelData.category

                        AppIcon {
                            anchors {
                                right: parent.right; rightMargin: 20
                                verticalCenter: parent.verticalCenter
                            }
                            width: 14; height: 14
                            name: "ring/caret-down"
                            iconColor: panel.theme.textDim
                            rotation: section.open ? 180 : 0
                            Behavior on rotation { NumberAnimation { duration: 120 } }
                        }
                    }

                    Repeater {
                        model: section.open ? section.shownActions : []

                        delegate: PanelRow {
                            required property var modelData
                            readonly property bool isCustom:
                                modelData.id === "__custom__"
                            current: panel.isCurrent(modelData.id)
                            width: section.width
                            indent: 20
                            iconName: modelData.icon
                            label: (lm.strings, lm.trAction(modelData.label))
                            detail: isCustom && current ? panel.currentLabel : ""
                            tint: current ? panel.theme.accent
                                          : panel.theme.textPrimary
                            onPicked: panel.actionPicked(modelData.id)
                        }
                    }
                }
            }
        }
    }

    // One line: an icon, and the name to its right.
    component PanelRow: Item {
        id: row
        property string iconName: ""
        property string label: ""
        property string detail: ""
        property string trailing: ""
        property bool bold: false
        property bool current: false
        property int indent: 0
        property int minHeight: 42
        property color tint: panel.theme.textPrimary
        signal picked()

        height: Math.max(minHeight, rowText.height + 20)
        activeFocusOnTab: true
        Keys.onReturnPressed: picked()
        Keys.onEnterPressed: picked()
        Keys.onSpacePressed: picked()
        Accessible.role: Accessible.Button
        Accessible.name: trailing ? label + ": " + trailing : label
        Accessible.onPressAction: picked()

        Rectangle {
            anchors {
                fill: parent
                leftMargin: 8 + row.indent; rightMargin: 8
                topMargin: 1; bottomMargin: 1
            }
            radius: 8
            color: row.current ? panel.theme.accentDim
                 : rowMouse.containsMouse ? panel.theme.bgCardHover
                                          : "transparent"
            border {
                width: row.activeFocus ? 2 : 0
                color: panel.theme.accent
            }
        }

        AppIcon {
            id: rowIcon
            anchors {
                left: parent.left; leftMargin: 20 + row.indent
                verticalCenter: parent.verticalCenter
            }
            width: 20; height: 20
            name: row.iconName
            iconColor: row.tint
        }

        Column {
            id: rowText
            anchors {
                left: rowIcon.right; leftMargin: 12
                right: parent.right;
                rightMargin: row.bold ? 60 : row.trailing ? row.width * 0.52 : 16
                verticalCenter: parent.verticalCenter
            }
            spacing: 2

            Text {
                width: parent.width
                text: row.label
                wrapMode: Text.WordWrap
                maximumLineCount: 2
                elide: Text.ElideRight
                font {
                    family: uiState.fontFamily
                    pixelSize: 13
                    bold: row.bold
                }
                color: row.tint
            }
            Text {
                width: parent.width
                visible: row.detail !== ""
                text: row.detail
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font { family: uiState.fontFamily; pixelSize: 11 }
                color: panel.theme.textSecondary
            }
        }

        Text {
            anchors {
                right: parent.right; rightMargin: 20
                verticalCenter: parent.verticalCenter
            }
            width: row.width * 0.52 - 28
            visible: row.trailing !== ""
            text: row.trailing
            textFormat: Text.PlainText
            horizontalAlignment: Text.AlignRight
            elide: Text.ElideRight
            font { family: uiState.fontFamily; pixelSize: 12 }
            color: panel.theme.textSecondary
        }

        MouseArea {
            id: rowMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: row.picked()
        }
    }
}
