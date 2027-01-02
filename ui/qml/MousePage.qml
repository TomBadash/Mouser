import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts
import QtQuick.Window
import "Theme.js" as Theme

/*  Unified Mouse + Profiles page.
    Left panel  — profile list with add/delete.
    Right panel — interactive mouse image with hotspot overlay & action picker.
    Selecting a profile switches which mappings are shown / edited.            */

Item {
    id: mousePage
    readonly property var theme: Theme.palette(uiState.darkMode)
    readonly property bool hasBlockingDialog: addAppDialog.visible
                                             || deleteDialog.visible
                                             || keyCaptureDialog.visible
    property string pendingDeleteProfile: ""
    // True while the settings window is on screen and in front of other apps.
    // Any running QML animation dirties an item on every frame, and Qt Quick
    // then repaints the whole window: decorative animations must not run while
    // the window is hidden to the tray or sitting behind another app. That
    // alone kept the app rendering at display refresh rate for ~2% of a core
    // with nothing happening on screen. `Window.active` alone is not enough:
    // macOS still reports the window as active after it is hidden or minimized.
    property bool windowInFront: Window.active
                                 && Window.visibility !== Window.Hidden
                                 && Window.visibility !== Window.Minimized
    // Reactive i18n shortcut — all s["key"] bindings update on lm.languageChanged
    property var s: lm.strings

    // Shared delegate for the device-layout override ComboBox (translates "Auto-detect").
    Component {
        id: layoutComboDelegate
        ItemDelegate {
            width: parent ? parent.width : implicitWidth
            highlighted: ListView.isCurrentItem
            font { family: uiState.fontFamily; pixelSize: 11 }
            contentItem: Text {
                leftPadding: 10; rightPadding: 10
                text: {
                    if (!modelData) return ""
                    var lbl = modelData.label || ""
                    return lbl === "Auto-detect"
                           ? (s["mouse.auto_detect"] || lbl)
                           : lbl
                }
                font { family: uiState.fontFamily; pixelSize: 11 }
                color: highlighted ? mousePage.theme.accent : mousePage.theme.textPrimary
                verticalAlignment: Text.AlignVCenter
            }
            background: Rectangle {
                color: highlighted ? Qt.rgba(0, 0.83, 0.67, 0.1) : "transparent"
            }
        }
    }

    // ── Profile state ─────────────────────────────────────────
    property string selectedProfile: backend.activeProfile
    property string selectedProfileLabel: ""
    property var selectedProfileMappingState: ({})
    property string appSearchText: ""
    property var filteredKnownApps: []
    property var suggestedKnownApps: []
    property var selectedKnownApp: null

    Component.onCompleted: {
        selectProfile(backend.activeProfile)
        refreshSuggestedApps()
        refreshAppSearch()
    }

    function refreshSelectedProfileMappings() {
        var mappings = backend.getProfileMappings(selectedProfile)
        var mappingState = ({})
        for (var i = 0; i < mappings.length; i++) {
            var mapping = mappings[i]
            mappingState[mapping.key] = mapping
        }
        selectedProfileMappingState = mappingState
    }

    function mappingFor(key) {
        return selectedProfileMappingState[key] || null
    }

    function selectProfile(name) {
        selectedProfile = name
        selectedProfileLabel = ""
        var profs = backend.profiles
        for (var i = 0; i < profs.length; i++) {
            if (profs[i].name === name) {
                selectedProfileLabel = profs[i].label
                break
            }
        }
        refreshSelectedProfileMappings()
        // Clear hotspot selection when switching profiles
        clearSelection()
    }

    function appMatchesSearch(app, query) {
        if (!query)
            return false
        var lowered = query.toLowerCase()
        if ((app.label || "").toLowerCase().indexOf(lowered) !== -1)
            return true
        if ((app.id || "").toLowerCase().indexOf(lowered) !== -1)
            return true
        var aliases = app.aliases || []
        for (var i = 0; i < aliases.length; i++) {
            if ((aliases[i] || "").toLowerCase().indexOf(lowered) !== -1)
                return true
        }
        return false
    }

    function appIsSystem(app) {
        var path = (app && app.path) ? app.path : ""
        return path.indexOf("/System/") === 0
    }

    function appLocationLabel(app) {
        if (!app || !app.path)
            return s["mouse.installed_app"] || "Installed app"
        if (app.path.indexOf("/Applications/") === 0)
            return s["mouse.applications"] || "Applications"
        if (app.path.indexOf("/System/Applications/") === 0)
            return s["mouse.system_applications"] || "System Applications"
        if (app.path.indexOf("/System/Library/CoreServices/") === 0)
            return s["mouse.macos_coreservices"] || "macOS CoreServices"
        if (app.path.indexOf("/Users/") === 0)
            return app.path
        return app.path
    }

    function isPreferredAppLabel(label) {
        var preferred = [
            "Google Chrome", "Safari", "Arc", "Firefox", "Visual Studio Code",
            "Cursor", "Terminal", "iTerm2", "Warp", "Finder", "Figma",
            "Slack", "Discord", "Spotify", "Notion", "Preview", "Calendar",
            "Messages", "Music", "App Store", "System Settings"
        ]
        return preferred.indexOf(label || "") !== -1
    }

    function preferredAppRank(label) {
        var preferred = [
            "Google Chrome", "Safari", "Arc", "Firefox", "Visual Studio Code",
            "Cursor", "Terminal", "iTerm2", "Warp", "Finder", "Figma",
            "Slack", "Discord", "Spotify", "Notion", "Preview", "Calendar",
            "Messages", "Music", "App Store", "System Settings"
        ]
        var idx = preferred.indexOf(label || "")
        return idx === -1 ? 999 : idx
    }

    function suggestedAppScore(app) {
        var score = preferredAppRank(app.label)
        if (score === 999) {
            if (app.path && app.path.indexOf("/Applications/") === 0)
                score = 200
            else if (app.path && app.path.indexOf("/Users/") === 0)
                score = 260
            else if (appIsSystem(app))
                score = 500
            else
                score = 350
        }

        if (app.path && app.path.indexOf("/System/Library/CoreServices/") === 0)
            score += 100
        return score
    }

    function shouldSuggestApp(app) {
        if (!app || !app.label)
            return false
        if (isPreferredAppLabel(app.label))
            return true
        if (app.path && app.path.indexOf("/Applications/") === 0)
            return true
        if (app.path && app.path.indexOf("/Users/") === 0)
            return true
        return false
    }

    function refreshSuggestedApps() {
        var apps = backend.knownApps || []
        var matches = []
        for (var i = 0; i < apps.length; i++) {
            if (!shouldSuggestApp(apps[i]))
                continue
            matches.push({
                app: apps[i],
                score: suggestedAppScore(apps[i])
            })
        }

        matches.sort(function(a, b) {
            if (a.score !== b.score)
                return a.score - b.score
            return (a.app.label || "").localeCompare(b.app.label || "")
        })

        var results = []
        for (var j = 0; j < matches.length && j < 14; j++)
            results.push(matches[j].app)
        suggestedKnownApps = results
    }

    function appResultScore(app, query) {
        var lowered = query.toLowerCase()
        var label = (app.label || "").toLowerCase()
        var score = 50

        if (label === lowered)
            score = 0
        else if (label.indexOf(lowered) === 0)
            score = 1
        else if (label.indexOf(lowered) !== -1)
            score = 2

        var aliases = app.aliases || []
        for (var i = 0; i < aliases.length; i++) {
            var alias = (aliases[i] || "").toLowerCase()
            if (alias === lowered)
                score = Math.min(score, 3)
            else if (alias.indexOf(lowered) === 0)
                score = Math.min(score, 4)
            else if (alias.indexOf(lowered) !== -1)
                score = Math.min(score, 5)
        }

        if (appIsSystem(app))
            score += 10
        return score
    }

    function refreshAppSearch() {
        var query = (appSearchText || "").trim()
        var apps = backend.knownApps || []
        var matches = []

        if (query.length === 0) {
            filteredKnownApps = []
            return
        }

        for (var i = 0; i < apps.length; i++) {
            if (appMatchesSearch(apps[i], query)) {
                matches.push({
                    app: apps[i],
                    score: appResultScore(apps[i], query)
                })
            }
        }

        matches.sort(function(a, b) {
            if (a.score !== b.score)
                return a.score - b.score
            return (a.app.label || "").localeCompare(b.app.label || "")
        })

        var results = []
        for (var j = 0; j < matches.length && j < 12; j++)
            results.push(matches[j].app)

        filteredKnownApps = results
    }

    function selectKnownApp(app) {
        selectedKnownApp = app
    }

    function syncSelectedKnownApp() {
        if (!selectedKnownApp || !selectedKnownApp.id)
            return
        var apps = backend.knownApps || []
        for (var i = 0; i < apps.length; i++) {
            if (apps[i].id === selectedKnownApp.id) {
                selectedKnownApp = apps[i]
                return
            }
        }
        selectedKnownApp = null
    }

    function openAddProfileDialog() {
        selectedKnownApp = null
        appSearchText = ""
        filteredKnownApps = []
        refreshSuggestedApps()
        if (appSearchInput)
            appSearchInput.text = ""
        addAppDialog.open()
    }

    Connections {
        target: backend
        function onProfilesChanged() {
            // Refresh label/apps if current profile still exists
            var profs = backend.profiles
            for (var i = 0; i < profs.length; i++) {
                if (profs[i].name === selectedProfile) {
                    selectedProfileLabel = profs[i].label
                    return
                }
            }
            // Profile deleted — fall back to active
            selectProfile(backend.activeProfile)
        }
        function onActiveProfileChanged() {
            // Auto-select when engine switches profile
            selectProfile(backend.activeProfile)
        }
    }

    // ── Presses on the real mouse ─────────────────────────────
    // Lights up the button on the picture while it is held.
    property var pressedButtons: ({})
    readonly property bool wantsPresses:
        visible && backend.mouseConnected
        && Window.visibility !== Window.Hidden
        && Window.visibility !== Window.Minimized
    onWantsPressesChanged: {
        backend.setButtonActivityWanted(wantsPresses)
        pressedButtons = ({})
    }

    function showPress(button, down) {
        var pressed = Object.assign({}, pressedButtons)
        if (button === "hscroll_left" || button === "hscroll_right") {
            // Both directions of the side wheel are one dot.
            button = "hscroll_left"
            if (down)
                wheelRelease.restart()
        }
        if (down)
            pressed[button] = true
        else
            delete pressed[button]
        pressedButtons = pressed
        lostRelease.restart()
    }

    // The wheel reports turns, not a release.
    Timer {
        id: wheelRelease
        interval: 250
        onTriggered: showPress("hscroll_left", false)
    }
    // A release can get lost, for example when the mouse goes to sleep.
    Timer {
        id: lostRelease
        interval: 5000
        onTriggered: pressedButtons = ({})
    }

    Connections {
        target: backend
        function onButtonActivity(button, down) { showPress(button, down) }
    }

    // ── Button / hotspot state ────────────────────────────────
    property string selectedButton: ""
    property string selectedButtonName: ""
    // A swipe-capable button (thumb gesture, Sense Panel, mode shift, back,
    // forward, middle -- whichever the device advertises) can be put into
    // gesture mode by mapping it to "gesture_swipe". Its actions are then kept
    // under "<button>_tap" and "<button>_left/right/up/down".
    readonly property bool isGestureSwipeEligible:
        selectedButton !== ""
        && !selectedIsHScroll
        && backend.supportsGestureDirections
        && backend.gestureSwipeButtons.indexOf(selectedButton) !== -1
    readonly property bool isGestureSwipeMode:
        selectedButton !== "" && !selectedIsHScroll
        && actionFor_id(selectedButton) === "gesture_swipe"
    readonly property bool selectedIsHScroll: selectedButtonIsHScroll()

    // The mappings the open button holds: one, one for each direction, or
    // (for the wheel's middle button) the click plus the two vertical scroll
    // directions. The button's own key stays first so editKey defaults to the
    // middle button itself and Gesture Swipe keeps working as before.
    readonly property var editKeys: {
        if (selectedButton === "")
            return []
        if (selectedIsHScroll)
            return ["hscroll_left", "hscroll_right"]
        var keys = isGestureSwipeMode
            ? ["_tap", "_left", "_right", "_up", "_down"].map(
                  function(d) { return selectedButton + d })
            : [selectedButton]
        if (selectedButton === "middle" && mappingFor("vscroll_up"))
            return keys.concat(["vscroll_up", "vscroll_down"])
        return keys
    }
    // The one the action panel changes.
    property string pickedKey: ""
    readonly property string editKey:
        editKeys.indexOf(pickedKey) >= 0 ? pickedKey : (editKeys[0] || "")
    readonly property string editActionId: actionFor_id(editKey)

    readonly property var panelTargets: {
        if (editKeys.length < 2)
            return []
        if (selectedIsHScroll) {
            var hNames = [s["mouse.scroll_left"], s["mouse.scroll_right"]]
            return editKeys.map(function(key, i) {
                return { key: key, label: hNames[i], actionName: shortActionFor(key),
                         icon: actionIcon(actionFor_id(key)) }
            })
        }
        return editKeys.map(function(key) {
            return { key: key, label: targetLabelFor(key),
                     actionName: shortActionFor(key),
                     icon: actionIcon(actionFor_id(key)) }
        })
    }

    function targetLabelFor(key) {
        if (key === "vscroll_up")
            return s["mouse.scroll_up"] || "Scroll up"
        if (key === "vscroll_down")
            return s["mouse.scroll_down"] || "Scroll down"
        if (key === "middle" && !isGestureSwipeMode)
            return s["mouse.middle_click"] || "Middle click"
        if (isGestureSwipeMode) {
            var names = [
                [selectedButton + "_tap", s["mouse.tap_action"]],
                [selectedButton + "_left", s["mouse.swipe_left"]],
                [selectedButton + "_right", s["mouse.swipe_right"]],
                [selectedButton + "_up", s["mouse.swipe_up"]],
                [selectedButton + "_down", s["mouse.swipe_down"]]
            ]
            for (var i = 0; i < names.length; i++)
                if (names[i][0] === key)
                    return names[i][1]
        }
        var mapping = mappingFor(key)
        return mapping && mapping.name ? lm.trButton(mapping.name) : key
    }

    readonly property bool panelOpen: selectedButton !== ""

    function clearSelection() {
        selectedButton = ""
        selectedButtonName = ""
        pickedKey = ""
    }

    // Returns whether there was a panel to close.
    function closePanel() {
        var wasOpen = selectedButton !== ""
        clearSelection()
        return wasOpen
    }

    function pickAction(actionId) {
        if (actionId === "__custom__")
            keyCaptureDialog.open(selectedProfile, editKey)
        else
            backend.setProfileMapping(selectedProfile, editKey, actionId)
    }

    function setGestureSwipe(on) {
        pickedKey = ""
        backend.setProfileMapping(
            selectedProfile, selectedButton, on ? "gesture_swipe" : "none")
    }

    function actionIcon(actionId) {
        if (actionId === "gesture_swipe")
            return "hand-swipe-right"
        return backend.ringIconFor(actionId) || "ring/keyboard"
    }

    function selectButton(key) {
        if (selectedButton === key) {
            clearSelection()
            return
        }
        var mapping = mappingFor(key)
        if (mapping) {
            pickedKey = ""
            selectedButton = key
            selectedButtonName = mapping.name
            actionPanel.revealCurrent()
        }
    }

    function selectHScroll() {
        if (selectedButton === "hscroll_left") {
            clearSelection()
            return
        }
        pickedKey = ""
        selectedButton = "hscroll_left"
        selectedButtonName = ""
        actionPanel.revealCurrent()
    }

    function selectedButtonIsHScroll() {
        var hotspots = backend.deviceHotspots
        for (var i = 0; i < hotspots.length; i++) {
            if (hotspots[i].buttonKey === selectedButton) {
                return hotspots[i].isHScroll === true
            }
        }
        return false
    }

    Connections {
        id: mappingsConn
        target: backend
        function onMappingsChanged() { refreshSelectedProfileMappings() }
    }

    function actionFor(key) {
        var mapping = mappingFor(key)
        if (mapping)
            return lm.trAction(mapping.actionLabel)
        return s["mouse.do_nothing"] || "Do Nothing"
    }

    // Without the shortcut or note in brackets, for places with little room.
    function shortActionFor(key) {
        return actionFor(key).replace(/\s*[(\uff08].*$/, "") || actionFor(key)
    }

    function actionFor_id(key) {
        var mapping = mappingFor(key)
        if (mapping)
            return mapping.actionId
        return "none"
    }

    function gestureSummary(key) {
        // Per-button summary: tap action, or "Swipes configured" when the tap
        // is Do Nothing but at least one swipe direction is mapped.
        if (!backend.supportsGestureDirections)
            return actionFor(key)
        var tapId = actionFor_id(key)
        var hasSwipe = actionFor_id(key + "_left") !== "none"
                    || actionFor_id(key + "_right") !== "none"
                    || actionFor_id(key + "_up") !== "none"
                    || actionFor_id(key + "_down") !== "none"
        if (tapId === "none" && hasSwipe)
            return s["mouse.swipes_configured"] || "Swipes configured"
        return actionFor(key)
    }

    function hotspotSublabel(hotspot) {
        if (!hotspot)
            return ""
        if (hotspot.summaryType === "gesture")
            return gestureSummary(hotspot.buttonKey)
        if (hotspot.summaryType === "hscroll") {
            if (actionFor_id("hscroll_left") === actionFor_id("hscroll_right"))
                return actionFor("hscroll_left")
            return s["mouse.horizontal_summary"].arg(shortActionFor("hscroll_left"))
                                                .arg(shortActionFor("hscroll_right"))
        }
        return actionFor(hotspot.buttonKey)
    }

    function hotspotIcon(hotspot) {
        if (!hotspot)
            return ""
        if (hotspot.summaryType === "hscroll"
                && actionFor_id("hscroll_left") !== actionFor_id("hscroll_right"))
            return "ring/mouse-scroll"
        return actionIcon(actionFor_id(hotspot.buttonKey))
    }

    function layoutHasButton(buttonKey) {
        var hotspots = backend.deviceHotspots
        for (var i = 0; i < hotspots.length; i++) {
            if (hotspots[i].buttonKey === buttonKey)
                return true
        }
        return false
    }

    function manualLayoutChoiceIndex(layoutKey) {
        var choices = backend.manualLayoutChoices
        for (var i = 0; i < choices.length; i++) {
            if (choices[i].key === layoutKey)
                return i
        }
        return 0
    }

    function currentLayoutChoiceLabel() {
        var idx = manualLayoutChoiceIndex(backend.deviceLayoutOverrideKey)
        var choices = backend.manualLayoutChoices
        if (idx >= 0 && idx < choices.length)
            return choices[idx].label
        return s["mouse.auto_detect"] || "Auto-detect"
    }

    Connections {
        target: backend
        function onDeviceLayoutChanged() {
            if (selectedButton !== "" && !layoutHasButton(selectedButton)) {
                clearSelection()
            }
        }
    }

    // ── Main two-column layout ────────────────────────────────
    Row {
        anchors.fill: parent
        spacing: 0

        // ══════════════════════════════════════════════════════
        // ── Left panel: profile list ─────────────────────────
        // ══════════════════════════════════════════════════════
        Rectangle {
            id: leftPanel
            // Makes room for the action panel in a narrow window.
            width: mousePage.panelOpen && mousePage.width < 1290 ? 0 : 248
            visible: width > 0
            clip: true
            Behavior on width {
                NumberAnimation { duration: 160; easing.type: Easing.OutCubic }
            }
            height: parent.height
            color: theme.bgCard
            border.width: 1; border.color: theme.border

            Column {
                anchors.fill: parent
                spacing: 0

                // Title bar
                Item {
                    width: parent.width; height: 52

                    Text {
                        anchors {
                            left: parent.left; leftMargin: 16
                            verticalCenter: parent.verticalCenter
                        }
                                text: s["mouse.profiles"]
                                font { family: uiState.fontFamily; pixelSize: 14; bold: true }
                                color: theme.textPrimary
                    }
                }

                Rectangle { width: parent.width; height: 1; color: theme.border }

                // Profile items
                ListView {
                    id: profileList
                    width: parent.width
                    height: parent.height - 54 - addProfileSection.height
                    model: backend.profiles
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds

                    delegate: Rectangle {
                        width: profileList.width
                        height: 58
                        color: selectedProfile === modelData.name
                               ? Qt.rgba(0, 0.83, 0.67, 0.08)
                               : profItemMa.containsMouse
                                 ? Qt.rgba(1, 1, 1, 0.03)
                                 : "transparent"
                        Behavior on color { ColorAnimation { duration: 120 } }

                        Row {
                            anchors {
                                fill: parent
                                leftMargin: 6; rightMargin: 10
                            }
                            spacing: 8

                            // Active indicator
                            Rectangle {
                                width: 3; height: 28; radius: 2
                                color: modelData.isActive
                                       ? theme.accent : "transparent"
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            // App icons
                            Row {
                                spacing: -4
                                anchors.verticalCenter: parent.verticalCenter
                                visible: modelData.appIcons !== undefined
                                         && modelData.appIcons.length > 0

                                Repeater {
                                    model: modelData.appIcons
                                    delegate: Image {
                                        source: modelData || ""
                                        width: 24; height: 24
                                        sourceSize { width: 24; height: 24 }
                                        fillMode: Image.PreserveAspectFit
                                        visible: source !== ""
                                        smooth: true; mipmap: true
                                        asynchronous: true
                                        cache: true
                                    }
                                }
                            }

                            Column {
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 2

                                Text {
                                    text: (lm.strings, lm.trProfile(modelData.name, modelData.label))
                                    font {
                                        family: uiState.fontFamily
                                        pixelSize: 12; bold: true
                                    }
                                    color: selectedProfile === modelData.name
                                           ? theme.accent : theme.textPrimary
                                    elide: Text.ElideRight
                                    width: leftPanel.width - 70
                                }
                                Text {
                                    text: modelData.displayApps.length
                                          ? modelData.displayApps.join(", ")
                                          : (s["mouse.all_applications"] || "All applications")
                                    font { family: uiState.fontFamily; pixelSize: 9 }
                                    color: theme.textSecondary
                                    elide: Text.ElideRight
                                    width: leftPanel.width - 70
                                }
                            }
                        }

                        MouseArea {
                            id: profItemMa
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: selectProfile(modelData.name)
                        }
                    }
                }

                Rectangle { width: parent.width; height: 1; color: theme.border }

                // Add profile controls
                Item {
                    id: addProfileSection
                    width: parent.width
                    height: 88

                    Rectangle {
                        anchors {
                            fill: parent
                            leftMargin: 8
                            rightMargin: 8
                            topMargin: 10
                            bottomMargin: 10
                        }
                        radius: 14
                        color: theme.bgSubtle
                        border.width: 1
                        border.color: theme.border

                        Row {
                            anchors.fill: parent
                            anchors.leftMargin: 12
                            anchors.rightMargin: 12
                            spacing: 10

                            Rectangle {
                                width: 30
                                height: 30
                                radius: 10
                                anchors.verticalCenter: parent.verticalCenter
                                color: Qt.rgba(0, 0.83, 0.67, uiState.darkMode ? 0.16 : 0.14)

                                Text {
                                    anchors.centerIn: parent
                                    text: "+"
                                    font { family: uiState.fontFamily; pixelSize: 16; bold: true }
                                    color: theme.accent
                                }
                            }

                            Column {
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 2

                                Text {
                                    text: s["mouse.add_app_profile"]
                                    font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                    color: theme.textPrimary
                                }

                                Text {
                                    text: s["mouse.search_installed_apps"]
                                    font { family: uiState.fontFamily; pixelSize: 9 }
                                    color: theme.textSecondary
                                    elide: Text.ElideRight
                                    width: leftPanel.width - 110
                                }
                            }
                        }

                        MouseArea {
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: openAddProfileDialog()
                        }
                    }
                }
            }
        }

        // ══════════════════════════════════════════════════════
        // ── Right panel: mouse image + hotspots + picker ─────
        // ══════════════════════════════════════════════════════
        ScrollView {
            id: mouseView
            width: parent.width - leftPanel.width - actionPanelHolder.width
            height: parent.height
            contentWidth: availableWidth
            clip: true
            readonly property bool headerIsNarrow: mousePage.panelOpen && width < 640

            Flickable {
                contentHeight: rightCol.implicitHeight + 32
                boundsBehavior: Flickable.StopAtBounds

                Column {
                    id: rightCol
                    width: parent.width
                    spacing: 0

                    // ── Header ────────────────────────────────
                    Item {
                        width: parent.width; height: 70

                        Row {
                            anchors {
                                left: parent.left; leftMargin: 28
                                verticalCenter: parent.verticalCenter
                            }
                            spacing: 12

                            Column {
                                spacing: 3
                                anchors.verticalCenter: parent.verticalCenter

                                Row {
                                    spacing: 8

                                    Text {
                                        text: backend.deviceDisplayName
                                        font { family: uiState.fontFamily; pixelSize: 20; bold: true }
                                        color: theme.textPrimary
                                    }

                                    // Profile badge
                                    Rectangle {
                                        visible: selectedProfileLabel !== ""
                                        width: profBadgeText.implicitWidth + 16
                                        height: 22; radius: 11
                                        color: Qt.rgba(0, 0.83, 0.67, 0.12)
                                        anchors.verticalCenter: parent.verticalCenter

                                        Text {
                                            id: profBadgeText
                                            anchors.centerIn: parent
                                            text: (lm.strings, lm.trProfile(selectedProfile, selectedProfileLabel))
                                            font { family: uiState.fontFamily; pixelSize: 11 }
                                            color: theme.accent
                                        }
                                    }
                                }

                                Text {
                                    text: !backend.mouseConnected
                                          ? s["mouse.turn_on_mouse"]
                                          : backend.hasInteractiveDeviceLayout
                                            ? s["mouse.click_dot"]
                                            : s["mouse.choose_layout"]
                                    font { family: uiState.fontFamily; pixelSize: 12 }
                                    color: theme.textSecondary
                                }
                            }
                        }

                        // Right-side status row: delete button + battery + connection
                        Row {
                            anchors {
                                right: parent.right; rightMargin: 28
                                verticalCenter: parent.verticalCenter
                            }
                            spacing: 8

                            // Delete profile button (not for default)
                            Rectangle {
                                visible: selectedProfile !== ""
                                         && selectedProfile !== "default"
                                         && !mouseView.headerIsNarrow
                                width: delRow.implicitWidth + 18
                                height: 28
                                radius: 10
                                color: delMa.containsMouse ? theme.danger : theme.dangerBg
                                Behavior on color { ColorAnimation { duration: 120 } }
                                anchors.verticalCenter: parent.verticalCenter

                                Row {
                                    id: delRow
                                    anchors.centerIn: parent
                                    spacing: 6

                                    AppIcon {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: 14
                                        height: 14
                                        name: "trash"
                                        iconColor: uiState.darkMode ? theme.textPrimary : theme.danger
                                    }

                                    Text {
                                        text: s["mouse.delete_profile"]
                                        font { family: uiState.fontFamily; pixelSize: 10; bold: true }
                                        color: uiState.darkMode ? theme.textPrimary : theme.danger
                                    }
                                }

                                MouseArea {
                                    id: delMa
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        pendingDeleteProfile = selectedProfile
                                        deleteDialog.open()
                                    }
                                }
                            }

                            // Battery badge
                            Rectangle {
                                id: battBadge
                                visible: backend.batteryLevel >= 0 || backend.batteryCharging
                                width: battRow.implicitWidth + 16
                                height: 24; radius: 12
                                anchors.verticalCenter: parent.verticalCenter
                                readonly property int shownLevel:
                                    backend.batteryCharging ? 100 : backend.batteryLevel
                                color: {
                                    var lvl = shownLevel
                                    if (lvl <= 20) return Qt.rgba(0.88, 0.2, 0.2, 0.18)
                                    if (lvl <= 40) return Qt.rgba(0.9, 0.56, 0.1, 0.18)
                                    return Qt.rgba(0, 0.83, 0.67, uiState.darkMode ? 0.12 : 0.16)
                                }

                                Row {
                                    id: battRow
                                    anchors.centerIn: parent
                                    spacing: 6

                                    AppIcon {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: 14
                                        height: 14
                                        name: backend.batteryCharging ? "battery-charging" : "battery-high"
                                        iconColor: {
                                            var lvl = battBadge.shownLevel
                                            if (lvl <= 20) return "#e05555"
                                            if (lvl <= 40) return "#e09045"
                                            return theme.accent
                                        }
                                    }

                                    Text {
                                        text: {
                                            if (backend.batteryCharging) {
                                                if (backend.batteryLevel === 100)
                                                    return s["mouse.battery_charged"]
                                                if (backend.batteryLevel < 0)
                                                    return backend.batteryLastKnownLevel >= 0
                                                        ? s["mouse.battery_charging_last"].replace(
                                                              "{level}", backend.batteryLastKnownLevel)
                                                        : s["mouse.battery_charging"]
                                            }
                                            return backend.batteryLevel + "%"
                                        }
                                        font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                        color: {
                                            var lvl = battBadge.shownLevel
                                            if (lvl <= 20) return "#e05555"
                                            if (lvl <= 40) return "#e09045"
                                            return theme.accent
                                        }
                                    }
                                }
                            }

                            // Connection status badge
                            Rectangle {
                                width: statusRow.implicitWidth + 16
                                height: 24; radius: 12
                                anchors.verticalCenter: parent.verticalCenter
                                color: backend.mouseConnected
                                       ? Qt.rgba(0, 0.83, 0.67, 0.12)
                                       : Qt.rgba(0.9, 0.3, 0.3, 0.15)

                                Row {
                                    id: statusRow
                                    anchors.centerIn: parent
                                    spacing: 5

                                    Rectangle {
                                        width: 7; height: 7; radius: 4
                                        color: backend.mouseConnected
                                               ? theme.accent : "#e05555"
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                    Text {
                                        text: backend.mouseConnected
                                              ? (s["mouse.connected"]
                                                 + (backend.connectionType !== ""
                                                    ? " · " + backend.connectionType : ""))
                                              : s["mouse.not_connected"]
                                        font { family: uiState.fontFamily; pixelSize: 11 }
                                        color: backend.mouseConnected
                                               ? theme.accent : "#e05555"
                                    }
                                }
                            }

                            // Layout picker pill
                            Rectangle {
                                visible: backend.mouseConnected && !mouseView.headerIsNarrow
                                width: layoutPillRow.implicitWidth + 16
                                height: 24; radius: 12
                                anchors.verticalCenter: parent.verticalCenter
                                color: layoutPillMa.containsMouse
                                       ? Qt.rgba(0.5, 0.5, 0.5, 0.18)
                                       : (backend.deviceLayoutOverrideKey !== ""
                                          ? Qt.rgba(0.95, 0.7, 0.2, 0.18)
                                          : Qt.rgba(0.5, 0.5, 0.5, 0.10))

                                Row {
                                    id: layoutPillRow
                                    anchors.centerIn: parent
                                    spacing: 4

                                    Text {
                                        text: {
                                            if (backend.deviceLayoutOverrideKey !== "")
                                                return currentLayoutChoiceLabel()
                                            return backend.deviceDisplayName || "Auto"
                                        }
                                        font { family: uiState.fontFamily; pixelSize: 10 }
                                        color: backend.deviceLayoutOverrideKey !== ""
                                               ? "#d4a017" : theme.textSecondary
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                    Text {
                                        text: "\u25BE"
                                        font.pixelSize: 9
                                        color: theme.textSecondary
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }

                                MouseArea {
                                    id: layoutPillMa
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: layoutMenu.open()
                                }

                                Menu {
                                    id: layoutMenu
                                    y: parent.height + 4

                                    Repeater {
                                        model: backend.manualLayoutChoices
                                        MenuItem {
                                            text: {
                                                var lbl = modelData.label || ""
                                                return lbl === "Auto-detect"
                                                       ? (s["mouse.auto_detect"] || lbl)
                                                       : lbl
                                            }
                                            font { family: uiState.fontFamily; pixelSize: 11 }
                                            highlighted: modelData.key === backend.deviceLayoutOverrideKey
                                                         || (modelData.key === "" && backend.deviceLayoutOverrideKey === "")
                                            onTriggered: backend.setDeviceLayoutOverride(modelData.key)
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Rectangle {
                        width: parent.width - 56; height: 1
                        color: theme.border
                        anchors.horizontalCenter: parent.horizontalCenter
                    }

                    // ── Mouse image with hotspots ─────────────
                    Item {
                        id: mouseImageArea
                        width: parent.width
                        height: 420

                        Rectangle {
                            anchors.fill: parent
                            color: theme.bg
                        }

                        Image {
                            id: mouseImg
                            source: backend.deviceImageSource
                            fillMode: Image.PreserveAspectFit
                            width: backend.deviceImageWidth
                            height: backend.deviceImageHeight
                            anchors.centerIn: parent
                            visible: backend.mouseConnected
                            smooth: true
                            mipmap: true
                            asynchronous: true
                            cache: true

                            property real offX: (width - paintedWidth) / 2
                            property real offY: (height - paintedHeight) / 2
                        }

                        Rectangle {
                            visible: !backend.mouseConnected
                            width: Math.min(parent.width - 120, 760)
                            height: emptyStateCol.implicitHeight + 52
                            radius: 24
                            anchors.centerIn: parent
                            color: theme.bgCard
                            border.width: 1
                            border.color: theme.border

                            Column {
                                id: emptyStateCol
                                anchors.fill: parent
                                anchors.margins: 26
                                spacing: 14

                                Rectangle {
                                    width: waitingRow.implicitWidth + 16
                                    height: 28
                                    radius: 14
                                    color: Qt.rgba(0.9, 0.3, 0.3, uiState.darkMode ? 0.18 : 0.10)

                                    Row {
                                        id: waitingRow
                                        anchors.centerIn: parent
                                        spacing: 8

                                        Rectangle {
                                            width: 8
                                            height: 8
                                            radius: 4
                                            color: "#e05555"
                                            anchors.verticalCenter: parent.verticalCenter
                                        }

                                        Text {
                                            text: s["mouse.waiting_for_connection"]
                                            font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                            color: "#e05555"
                                        }
                                    }
                                }

                                Text {
                                    width: parent.width
                                    text: s["mouse.connect_mouse"]
                                    wrapMode: Text.WordWrap
                                    font { family: uiState.fontFamily; pixelSize: 26; bold: true }
                                    color: theme.textPrimary
                                }

                                Text {
                                    width: Math.min(parent.width, 680)
                                    text: s["mouse.connect_mouse_desc"]
                                    wrapMode: Text.WordWrap
                                    font { family: uiState.fontFamily; pixelSize: 13 }
                                    color: theme.textSecondary
                                }

                                Flow {
                                    width: parent.width
                                    spacing: 10

                                    Rectangle {
                                        width: firstHint.implicitWidth + 20
                                        height: 30
                                        radius: 15
                                        color: theme.bgSubtle
                                        border.width: 1
                                        border.color: theme.border

                                        Text {
                                            id: firstHint
                                            anchors.centerIn: parent
                                            text: s["mouse.layout_appears_auto"]
                                            font { family: uiState.fontFamily; pixelSize: 11 }
                                            color: theme.textSecondary
                                        }
                                    }

                                    Rectangle {
                                        width: secondHint.implicitWidth + 20
                                        height: 30
                                        radius: 15
                                        color: theme.bgSubtle
                                        border.width: 1
                                        border.color: theme.border

                                        Text {
                                            id: secondHint
                                            anchors.centerIn: parent
                                            text: s["mouse.per_device_settings"]
                                            font { family: uiState.fontFamily; pixelSize: 11 }
                                            color: theme.textSecondary
                                        }
                                    }
                                }
                            }
                        }

                        Repeater {
                            model: backend.deviceHotspots

                            delegate: HotspotDot {
                                required property int index
                                readonly property var hotspot: backend.deviceHotspots[index]
                                anchors.fill: mouseImageArea
                                imgItem: mouseImg
                                normX: Number(hotspot["normX"] || 0)
                                normY: Number(hotspot["normY"] || 0)
                                buttonKey: String(hotspot["buttonKey"] || "")
                                isHScroll: hotspot["isHScroll"] === true
                                label: String(hotspot["label"] || hotspot["buttonKey"] || "")
                                sublabel: hotspotSublabel(hotspot)
                                isPressed: pressedButtons[buttonKey] === true
                                iconName: hotspotIcon(hotspot)
                                labelSide: String(hotspot["labelSide"] || "right")
                                labelOffX: hotspot["labelOffX"] === undefined ? 120 : Number(hotspot["labelOffX"])
                                labelOffY: hotspot["labelOffY"] === undefined ? -30 : Number(hotspot["labelOffY"])
                            }
                        }

                        Rectangle {
                            visible: backend.mouseConnected && !backend.hasInteractiveDeviceLayout
                            width: Math.min(420, parent.width - 48)
                            height: fallbackCol.implicitHeight + 32
                            radius: 16
                            color: theme.bgCard
                            border.width: 1
                            border.color: theme.border
                            anchors.centerIn: parent

                            Column {
                                id: fallbackCol
                                anchors.fill: parent
                                anchors.margins: 16
                                spacing: 10

                                Text {
                                    text: s["mouse.interactive_layout_coming"]
                                    width: parent.width
                                    font { family: uiState.fontFamily; pixelSize: 15; bold: true }
                                    color: theme.textPrimary
                                }

                                Text {
                                    text: backend.deviceLayoutNote
                                    width: parent.width
                                    wrapMode: Text.WordWrap
                                    font { family: uiState.fontFamily; pixelSize: 12 }
                                    color: theme.textSecondary
                                    visible: text !== ""
                                }

                                // Clickable button list for devices without an interactive overlay
                                Repeater {
                                    model: backend.buttons
                                    delegate: Rectangle {
                                        required property var modelData
                                        width: fallbackCol.width
                                        height: 40
                                        radius: 10
                                        color: selectedButton === modelData.key
                                               ? Qt.rgba(theme.accent.r, theme.accent.g, theme.accent.b, 0.12)
                                               : fbBtnArea.containsMouse
                                                 ? Qt.rgba(theme.textPrimary.r, theme.textPrimary.g, theme.textPrimary.b, 0.06)
                                                 : "transparent"
                                        border.width: selectedButton === modelData.key ? 1 : 0
                                        border.color: theme.accent

                                        Row {
                                            anchors.fill: parent
                                            anchors.leftMargin: 12
                                            anchors.rightMargin: 12
                                            spacing: 8

                                            Text {
                                                text: lm.trButton(modelData.name)
                                                width: parent.width * 0.45
                                                anchors.verticalCenter: parent.verticalCenter
                                                font { family: uiState.fontFamily; pixelSize: 13; bold: true }
                                                color: selectedButton === modelData.key
                                                       ? theme.accent : theme.textPrimary
                                                elide: Text.ElideRight
                                            }

                                            Text {
                                                text: lm.trAction(modelData.actionLabel)
                                                width: parent.width * 0.55 - 8
                                                anchors.verticalCenter: parent.verticalCenter
                                                horizontalAlignment: Text.AlignRight
                                                font { family: uiState.fontFamily; pixelSize: 12 }
                                                color: theme.textSecondary
                                                elide: Text.ElideRight
                                            }
                                        }

                                        MouseArea {
                                            id: fbBtnArea
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: selectButton(modelData.key)
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // ── Settings of the chosen action ─────────
                    Column {
                        id: actionSettings
                        width: parent.width - 56
                        anchors.horizontalCenter: parent.horizontalCenter
                        bottomPadding: visible ? 16 : 0
                        spacing: 12
                        visible: isGestureSwipeMode || editActionId === "cycle_dpi"

                        Rectangle {
                            visible: isGestureSwipeMode
                            width: parent.width
                            height: thresholdCol.implicitHeight + 28
                            radius: 12
                            color: theme.bgCard
                            border.width: 1
                            border.color: theme.border

                            Column {
                                id: thresholdCol
                                anchors {
                                    left: parent.left; right: parent.right
                                    top: parent.top; margins: 14
                                }
                                spacing: 6

                                Row {
                                    spacing: 12
                                    Text {
                                        text: s["mouse.threshold"]
                                        font { family: uiState.fontFamily; pixelSize: 12; bold: true }
                                        color: theme.textPrimary
                                    }
                                    Text {
                                        text: (gsThreshold.pressed
                                               ? Math.round(gsThreshold.value / 5.0) * 5
                                               : backend.gestureThreshold) + " px"
                                        font { family: uiState.fontFamily; pixelSize: 12 }
                                        color: theme.textSecondary
                                    }
                                }
                                WheelSafeSlider {
                                    id: gsThreshold
                                    width: parent.width
                                    from: 20; to: 400; stepSize: 5
                                    value: backend.gestureThreshold
                                    accentColor: theme.accent
                                    accentDimColor: theme.accentDim
                                    trackColor: theme.border
                                    onPressedChanged: {
                                        if (!pressed)
                                            backend.setGestureThreshold(Math.round(value / 5.0) * 5)
                                    }
                                }
                            }
                        }

                        // ── DPI Presets editor (when cycle_dpi is selected)
                        Rectangle {
                            id: dpiPresetsCard
                            property int activeSlot: 0
                            readonly property var slotColors: ["#e8d44d", "#5da5e8", "#e8943a", "#e05daa"]
                            visible: editActionId === "cycle_dpi"
                            width: parent.width
                            height: dpiPresetsCol.implicitHeight + 28
                            radius: 12
                            color: Qt.rgba(0.5, 0.5, 0.5, 0.06)
                            border.width: 1
                            border.color: theme.border

                            Column {
                                id: dpiPresetsCol
                                anchors {
                                    left: parent.left; right: parent.right
                                    top: parent.top; margins: 14
                                }
                                spacing: 14

                                Text {
                                    text: s["mouse.dpi_presets"]
                                    font { family: uiState.fontFamily; pixelSize: 11;
                                           capitalization: Font.AllUppercase; letterSpacing: 1 }
                                    color: theme.textDim
                                }

                                // Slot pills row
                                Row {
                                    spacing: 10
                                    Repeater {
                                        model: 4
                                        Rectangle {
                                            width: slotVal.implicitWidth + 24
                                            height: 32; radius: 8
                                            color: dpiPresetsCard.activeSlot === index
                                                   ? Qt.rgba(0.5, 0.5, 0.5, 0.14)
                                                   : "transparent"
                                            border.width: dpiPresetsCard.activeSlot === index ? 2 : 1
                                            border.color: dpiPresetsCard.slotColors[index]

                                            Text {
                                                id: slotVal
                                                anchors.centerIn: parent
                                                text: {
                                                    var presets = backend.dpiPresets
                                                    return presets[index] !== undefined ? presets[index] : "---"
                                                }
                                                font { family: uiState.fontFamily; pixelSize: 13; bold: true }
                                                color: dpiPresetsCard.slotColors[index]
                                            }

                                            // Active indicator dot
                                            Rectangle {
                                                width: 5; height: 5; radius: 3
                                                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 2 }
                                                color: dpiPresetsCard.slotColors[index]
                                                visible: {
                                                    var presets = backend.dpiPresets
                                                    return presets[index] !== undefined && presets[index] === backend.dpi
                                                }
                                            }

                                            MouseArea {
                                                anchors.fill: parent
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: {
                                                    dpiPresetsCard.activeSlot = index
                                                    var presets = backend.dpiPresets
                                                    if (presets[index] !== undefined)
                                                        dpiPresetSlider.value = presets[index]
                                                }
                                            }
                                        }
                                    }
                                }

                                // Slider for active slot
                                Column {
                                    width: parent.width
                                    spacing: 6

                                    Row {
                                        spacing: 8
                                        Rectangle {
                                            width: 10; height: 10; radius: 5
                                            color: dpiPresetsCard.slotColors[dpiPresetsCard.activeSlot]
                                            anchors.verticalCenter: parent.verticalCenter
                                        }
                                        Text {
                                            text: s["mouse.dpi_slot"].arg(dpiPresetsCard.activeSlot + 1)
                                                                     .arg(Math.round(dpiPresetSlider.value))
                                            font { family: uiState.fontFamily; pixelSize: 12; bold: true }
                                            color: dpiPresetsCard.slotColors[dpiPresetsCard.activeSlot]
                                        }
                                    }

                                    WheelSafeSlider {
                                        id: dpiPresetSlider
                                        width: parent.width
                                        from: backend.deviceDpiMin
                                        to: backend.deviceDpiMax
                                        stepSize: 50
                                        value: {
                                            var presets = backend.dpiPresets
                                            var idx = dpiPresetsCard.activeSlot
                                            return presets[idx] !== undefined ? presets[idx] : 1000
                                        }
                                        accentColor: dpiPresetsCard.slotColors[dpiPresetsCard.activeSlot]
                                        accentDimColor: Qt.rgba(0.5, 0.5, 0.5, 0.12)
                                        trackColor: theme.border
                                        onMoved: {
                                            backend.setDpiPreset(dpiPresetsCard.activeSlot, Math.round(value))
                                        }
                                    }

                                    Row {
                                        width: parent.width
                                        Text {
                                            text: backend.deviceDpiMin
                                            font { family: uiState.fontFamily; pixelSize: 10 }
                                            color: theme.textDim
                                        }
                                        Item { width: parent.width - minDpiLabel.implicitWidth - maxDpiLabel.implicitWidth; height: 1 }
                                        Text {
                                            id: maxDpiLabel
                                            text: backend.deviceDpiMax
                                            font { family: uiState.fontFamily; pixelSize: 10 }
                                            color: theme.textDim
                                        }
                                        Text {
                                            id: minDpiLabel
                                            visible: false
                                            text: backend.deviceDpiMin
                                        }
                                    }
                                }

                                Text {
                                    width: parent.width
                                    wrapMode: Text.WordWrap
                                    text: s["mouse.cycle_presets"]
                                          + (function() {
                                              var p = backend.dpiPresets
                                              var parts = []
                                              for (var i = 0; i < p.length; i++)
                                                  parts.push(p[i])
                                              return parts.join(" \u2192 ")
                                          })()
                                    font { family: uiState.fontFamily; pixelSize: 11 }
                                    color: theme.textSecondary
                                }
                            }
                        }
                    }

                    // ── Device info: asks for help with a mouse we do not
                    //    recognise, and is only a small button for the others
                    Rectangle {
                        id: shareDevCard
                        readonly property bool mouseRecognised:
                            backend.hasInteractiveDeviceLayout
                            && backend.deviceLayoutOverrideKey === ""
                        visible: backend.mouseConnected
                        width: parent.width - 56
                        anchors.horizontalCenter: parent.horizontalCenter
                        height: shareDevRow.implicitHeight + 24
                        radius: 14
                        color: mouseRecognised ? "transparent" : theme.bgCard
                        border.width: mouseRecognised ? 0 : 1
                        border.color: theme.border

                        Row {
                            id: shareDevRow
                            anchors.centerIn: parent
                            spacing: 10

                            Text {
                                visible: !shareDevCard.mouseRecognised
                                text: s["mouse.share_device_details"] || "Help us support your mouse"
                                font { family: uiState.fontFamily; pixelSize: 12 }
                                color: theme.textSecondary
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            Rectangle {
                                width: shareDevBtnRow.implicitWidth + 20
                                height: 30; radius: 10
                                color: shareDevBtnMa.containsMouse
                                       ? Qt.rgba(0, 0.83, 0.67, 0.22)
                                       : shareDevCard.mouseRecognised
                                         ? "transparent"
                                         : Qt.rgba(0, 0.83, 0.67, 0.12)
                                anchors.verticalCenter: parent.verticalCenter

                                Row {
                                    id: shareDevBtnRow
                                    anchors.centerIn: parent
                                    spacing: 6

                                    AppIcon {
                                        width: 14; height: 14
                                        name: "ring/clipboard-text"
                                        iconColor: shareDevCard.mouseRecognised
                                                   ? theme.textDim : theme.accent
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                    Text {
                                        text: s["mouse.copy_device_info"] || "Copy device info"
                                        font { family: uiState.fontFamily; pixelSize: 11;
                                               bold: !shareDevCard.mouseRecognised }
                                        color: shareDevCard.mouseRecognised
                                               ? theme.textDim : theme.accent
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }

                                MouseArea {
                                    id: shareDevBtnMa
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        var info = backend.dumpDeviceInfo()
                                        if (info) {
                                            backend.copyToClipboard(info)
                                            backend.statusMessage(
                                                s["mouse.device_info_copied"] || "Device info copied to clipboard -- paste it into a GitHub issue!")
                                        } else {
                                            backend.statusMessage(
                                                s["mouse.no_device_connected"] || "No device connected")
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Rectangle {
                        width: parent.width - 56
                        anchors.horizontalCenter: parent.horizontalCenter
                        height: debugCol.implicitHeight + 24
                        radius: 14
                        color: theme.bgCard
                        border.width: 1
                        border.color: theme.border
                        visible: backend.debugMode

                        Column {
                            id: debugCol
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 12

                            RowLayout {
                                width: parent.width
                                spacing: 12

                                Column {
                                    Layout.fillWidth: true
                                    spacing: 3

                                    Text {
                                        text: s["mouse.debug_events"]
                                        font { family: uiState.fontFamily; pixelSize: 14; bold: true }
                                        color: theme.textPrimary
                                    }

                                    Text {
                                        text: s["mouse.debug_events_desc"]
                                        font { family: uiState.fontFamily; pixelSize: 11 }
                                        color: theme.textSecondary
                                    }
                                }

                                Switch {
                                    checked: backend.debugEventsEnabled
                                    text: checked ? s["mouse.on"] : s["mouse.off"]
                                    Material.accent: theme.accent
                                    onToggled: backend.setDebugEventsEnabled(checked)
                                }

                                Switch {
                                    checked: backend.recordMode
                                    text: checked ? s["mouse.rec"] : s["mouse.record"]
                                    Material.accent: "#e46f4e"
                                    onToggled: backend.setRecordMode(checked)
                                }

                                Rectangle {
                                    Layout.preferredWidth: clearText.implicitWidth + 20
                                    Layout.preferredHeight: 28
                                    radius: 8
                                    color: clearMa.containsMouse
                                           ? Qt.rgba(1, 1, 1, 0.08)
                                           : Qt.rgba(1, 1, 1, 0.04)

                                    Text {
                                        id: clearText
                                        anchors.centerIn: parent
                                        text: s["mouse.clear"]
                                        font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                        color: theme.textPrimary
                                    }

                                    MouseArea {
                                        id: clearMa
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: backend.clearDebugLog()
                                    }
                                }

                                Rectangle {
                                    Layout.preferredWidth: clearRecText.implicitWidth + 20
                                    Layout.preferredHeight: 28
                                    radius: 8
                                    color: clearRecMa.containsMouse
                                           ? Qt.rgba(1, 1, 1, 0.08)
                                           : Qt.rgba(1, 1, 1, 0.04)

                                    Text {
                                        id: clearRecText
                                        anchors.centerIn: parent
                                        text: s["mouse.clear_rec"]
                                        font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                        color: theme.textPrimary
                                    }

                                    MouseArea {
                                        id: clearRecMa
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: backend.clearGestureRecords()
                                    }
                                }

                                Rectangle {
                                    Layout.preferredWidth: copyDevInfoText.implicitWidth + 20
                                    Layout.preferredHeight: 28
                                    radius: 8
                                    color: copyDevInfoMa.containsMouse
                                           ? Qt.rgba(1, 1, 1, 0.08)
                                           : Qt.rgba(1, 1, 1, 0.04)

                                    Text {
                                        id: copyDevInfoText
                                        anchors.centerIn: parent
                                        text: s["mouse.copy_device_info"]
                                        font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                        color: theme.textPrimary
                                    }

                                    MouseArea {
                                        id: copyDevInfoMa
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            var info = backend.dumpDeviceInfo()
                                            if (info) {
                                                backend.copyToClipboard(info)
                                                backend.statusMessage(s["mouse.device_info_clipboard"])
                                            } else {
                                                backend.statusMessage(s["mouse.no_device_connected"])
                                            }
                                        }
                                    }
                                }
                            }

                            Rectangle {
                                width: parent.width
                                height: activeProfileRow.implicitHeight + 16
                                radius: 10
                                color: Qt.rgba(0.89, 0.45, 0.25, 0.10)
                                border.width: 1
                                border.color: Qt.rgba(0.89, 0.45, 0.25, 0.35)

                                Row {
                                    id: activeProfileRow
                                    anchors.fill: parent
                                    anchors.margins: 10
                                    spacing: 10

                                    Text {
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: s["mouse.debug_active_profile"]
                                        font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                        color: theme.textSecondary
                                    }

                                    Rectangle {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: activeProfileName.implicitWidth + 16
                                        height: 24
                                        radius: 12
                                        color: theme.accent

                                        Text {
                                            id: activeProfileName
                                            anchors.centerIn: parent
                                            text: backend.activeProfile
                                            font { family: uiState.fontFamily; pixelSize: 12; bold: true }
                                            color: "#ffffff"
                                        }
                                    }
                                }
                            }

                            Rectangle {
                                width: parent.width
                                radius: 10
                                color: Qt.rgba(1, 1, 1, 0.03)
                                border.width: 1
                                border.color: theme.border
                                height: monitorCol.implicitHeight + 20

                                Column {
                                    id: monitorCol
                                    anchors.fill: parent
                                    anchors.margins: 10
                                    spacing: 8

                                    Text {
                                        text: s["mouse.live_gesture_monitor"]
                                        font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                        color: theme.textPrimary
                                    }

                                    Row {
                                        spacing: 8

                                        Rectangle {
                                            width: activeText.implicitWidth + 16
                                            height: 24
                                            radius: 12
                                            color: backend.gestureActive
                                                   ? Qt.rgba(0.89, 0.45, 0.25, 0.18)
                                                   : Qt.rgba(1, 1, 1, 0.05)

                                            Text {
                                                id: activeText
                                                anchors.centerIn: parent
                                                text: backend.gestureActive ? s["mouse.held"] : s["mouse.idle"]
                                                font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                                color: backend.gestureActive ? "#f39c6b" : theme.textSecondary
                                            }
                                        }

                                        Rectangle {
                                            width: moveText.implicitWidth + 16
                                            height: 24
                                            radius: 12
                                            color: backend.gestureMoveSeen
                                                   ? Qt.rgba(0, 0.83, 0.67, 0.12)
                                                   : Qt.rgba(1, 1, 1, 0.05)

                                            Text {
                                                id: moveText
                                                anchors.centerIn: parent
                                                text: backend.gestureMoveSeen ? s["mouse.move_seen"] : s["mouse.no_move"]
                                                font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                                color: backend.gestureMoveSeen ? theme.accent : theme.textSecondary
                                            }
                                        }
                                    }

                                    Text {
                                        text: s["mouse.debug_source"]
                                              + (backend.gestureMoveSource ? backend.gestureMoveSource : "n/a")
                                              + " | dx: " + backend.gestureMoveDx
                                              + " | dy: " + backend.gestureMoveDy
                                        font { family: "Menlo"; pixelSize: 11 }
                                        color: theme.textSecondary
                                    }

                                    Text {
                                        text: backend.gestureStatus
                                        font { family: uiState.fontFamily; pixelSize: 11 }
                                        color: theme.textPrimary
                                        wrapMode: Text.Wrap
                                    }
                                }
                            }

                            Rectangle {
                                width: parent.width
                                height: 160
                                radius: 10
                                color: Qt.rgba(0, 0, 0, 0.18)
                                border.width: 1
                                border.color: theme.border

                                ScrollView {
                                    anchors.fill: parent
                                    anchors.margins: 1
                                    clip: true

                                    TextArea {
                                        id: debugLogArea
                                        text: backend.debugLog.length
                                              ? backend.debugLog
                                              : s["mouse.debug_placeholder"]
                                        readOnly: true
                                        wrapMode: TextEdit.NoWrap
                                        selectByMouse: true
                                        color: backend.debugLog.length
                                               ? theme.textPrimary
                                               : theme.textSecondary
                                        font.pixelSize: 11
                                        font.family: "Menlo"
                                        background: null
                                        padding: 10

                                        onTextChanged: {
                                            cursorPosition = length
                                        }
                                    }
                                }
                            }

                            Rectangle {
                                width: parent.width
                                height: 180
                                radius: 10
                                color: Qt.rgba(0, 0, 0, 0.18)
                                border.width: 1
                                border.color: theme.border

                                ScrollView {
                                    anchors.fill: parent
                                    anchors.margins: 1
                                    clip: true

                                    TextArea {
                                        text: backend.gestureRecords.length
                                              ? backend.gestureRecords
                                              : s["mouse.gesture_placeholder"]
                                        readOnly: true
                                        wrapMode: TextEdit.Wrap
                                        selectByMouse: true
                                        color: backend.gestureRecords.length
                                               ? theme.textPrimary
                                               : theme.textSecondary
                                        font.pixelSize: 11
                                        font.family: "Menlo"
                                        background: null
                                        padding: 10
                                    }
                                }
                            }
                        }
                    }

                    Item { width: 1; height: 24 }
                }
            }
        }

        // ── Action panel, on the right side of the window ────────
        Item {
            id: actionPanelHolder
            width: mousePage.panelOpen ? actionPanel.width : 0
            height: parent.height
            visible: width > 0
            clip: true
            Behavior on width {
                NumberAnimation { duration: 160; easing.type: Easing.OutCubic }
            }

            ActionPanel {
                id: actionPanel
                width: 340
                height: parent.height
                heading: selectedIsHScroll
                         ? s["mouse.horizontal_scroll"]
                         : (lm.strings, lm.trButton(selectedButtonName))
                currentAction: editActionId
                currentLabel: actionFor(editKey)
                hiddenActions: selectedIsHScroll ? ["activate_actions_ring"] : []
                targets: panelTargets
                currentTarget: editKey
                gestureOffered: isGestureSwipeEligible
                gestureOn: isGestureSwipeMode
                onTargetPicked: function(key) {
                    pickedKey = key
                    revealCurrent()
                }
                onGestureToggled: function(on) {
                    setGestureSwipe(on)
                    revealCurrent()
                }
                onActionPicked: function(actionId) { pickAction(actionId) }
                onCloseRequested: clearSelection()
            }
        }
    }

    Dialog {
        id: addAppDialog
        parent: Overlay.overlay
        modal: true
        focus: true
        title: ""
        width: 720
        height: 520
        x: Math.round((parent.width - width) / 2)
        y: Math.round((parent.height - height) / 2)
        padding: 0
        property bool searching: appSearchText.trim().length > 0
        property var visibleApps: searching ? filteredKnownApps : suggestedKnownApps

        function ensureSelection() {
            var apps = visibleApps || []
            if (!apps.length) {
                selectedKnownApp = null
                return
            }

            if (!selectedKnownApp || !selectedKnownApp.id) {
                selectedKnownApp = apps[0]
                return
            }

            for (var i = 0; i < apps.length; i++) {
                if (apps[i].id === selectedKnownApp.id)
                    return
            }

            selectedKnownApp = apps[0]
        }

        function selectedIndex() {
            var apps = visibleApps || []
            if (!selectedKnownApp || !selectedKnownApp.id)
                return -1
            for (var i = 0; i < apps.length; i++) {
                if (apps[i].id === selectedKnownApp.id)
                    return i
            }
            return -1
        }

        function moveSelection(delta) {
            var apps = visibleApps || []
            if (!apps.length)
                return

            var current = selectedIndex()
            if (current === -1)
                current = 0

            var next = current + delta
            if (next < 0)
                next = 0
            if (next >= apps.length)
                next = apps.length - 1

            selectedKnownApp = apps[next]
            if (appResultsList)
                appResultsList.positionViewAtIndex(next, ListView.Contain)
        }

        onOpened: {
            if (appSearchInput) {
                appSearchInput.text = ""
                appSearchInput.forceActiveFocus()
            }
            refreshSuggestedApps()
            refreshAppSearch()
            ensureSelection()
            backend.refreshKnownAppsSilently()
        }
        onVisibleAppsChanged: ensureSelection()

        background: Rectangle {
            radius: 24
            color: theme.bgElevated
            border.width: 1
            border.color: theme.border
        }

        contentItem: Item {
            width: addAppDialog.width
            height: addAppDialog.height

            Item {
                id: addDialogHeader
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.topMargin: 14
                anchors.leftMargin: 24
                anchors.rightMargin: 24
                height: 42

                Column {
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 3

                    Text {
                        text: s["mouse.add_app_dialog.title"]
                        font { family: uiState.fontFamily; pixelSize: 17; bold: true }
                        color: theme.textPrimary
                    }

                    Text {
                        text: s["mouse.add_app_dialog.desc"]
                        font { family: uiState.fontFamily; pixelSize: 11 }
                        color: theme.textSecondary
                    }
                }

                Rectangle {
                    width: 34
                    height: 34
                    radius: 12
                    anchors.right: parent.right
                    anchors.rightMargin: 0
                    anchors.verticalCenter: parent.verticalCenter
                    color: closeAddDialogMa.containsMouse
                           ? Qt.rgba(1, 1, 1, uiState.darkMode ? 0.08 : 0.65)
                           : "transparent"

                    AppIcon {
                        anchors.centerIn: parent
                        width: 14
                        height: 14
                        name: "x"
                        iconColor: theme.textSecondary
                    }

                    MouseArea {
                        id: closeAddDialogMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: addAppDialog.close()
                    }
                }
            }

            Rectangle {
                id: searchField
                anchors.top: addDialogHeader.bottom
                anchors.topMargin: 12
                anchors.left: parent.left
                anchors.leftMargin: 24
                anchors.right: browseButton.left
                anchors.rightMargin: 12
                height: 46
                radius: 16
                color: theme.bgSubtle
                border.width: 1
                border.color: appSearchInput.activeFocus ? theme.accent : theme.border

                TextInput {
                    id: appSearchInput
                    anchors.fill: parent
                    anchors.leftMargin: 16
                    anchors.rightMargin: 16
                    color: theme.textPrimary
                    font { family: uiState.fontFamily; pixelSize: 12 }
                    verticalAlignment: TextInput.AlignVCenter
                    selectByMouse: true
                    clip: true

                    onTextChanged: {
                        appSearchText = text
                        refreshAppSearch()
                        addAppDialog.ensureSelection()
                    }

                    Keys.onPressed: function(event) {
                        if (event.key === Qt.Key_Down) {
                            addAppDialog.moveSelection(1)
                            event.accepted = true
                        } else if (event.key === Qt.Key_Up) {
                            addAppDialog.moveSelection(-1)
                            event.accepted = true
                        } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                            if (selectedKnownApp) {
                                backend.addProfile(selectedKnownApp.id)
                                addAppDialog.close()
                            }
                            event.accepted = true
                        }
                    }
                }

                    Text {
                        anchors.left: parent.left
                        anchors.leftMargin: 16
                        anchors.verticalCenter: parent.verticalCenter
                        text: s["mouse.search_placeholder"]
                        font { family: uiState.fontFamily; pixelSize: 12 }
                        color: theme.textDim
                        visible: !appSearchInput.text.length
                    }
            }

            Rectangle {
                id: browseButton
                anchors.top: searchField.top
                anchors.right: parent.right
                anchors.rightMargin: 24
                width: 112
                height: 46
                radius: 16
                color: browseDialogMa.containsMouse
                       ? Qt.rgba(1, 1, 1, uiState.darkMode ? 0.08 : 0.55)
                       : theme.bgSubtle
                border.width: 1
                border.color: theme.border

                    Text {
                        anchors.centerIn: parent
                        text: s["mouse.browse"]
                        font { family: uiState.fontFamily; pixelSize: 12; bold: true }
                        color: theme.textPrimary
                    }

                MouseArea {
                    id: browseDialogMa
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        addAppDialog.close()
                        backend.browseForAppProfile()
                    }
                }
            }

            Item {
                id: resultsBlock
                anchors.top: searchField.bottom
                anchors.topMargin: 18
                anchors.left: parent.left
                anchors.leftMargin: 24
                anchors.right: parent.right
                anchors.rightMargin: 24
                anchors.bottom: footerRow.top
                anchors.bottomMargin: 20

                Row {
                    id: resultsHeader
                    anchors.top: parent.top
                    anchors.left: parent.left
                    height: 22
                    spacing: 10

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: addAppDialog.searching ? s["mouse.search_results"] : s["mouse.suggested_apps"]
                        font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                        color: theme.textPrimary
                    }

                    Rectangle {
                        width: resultCountText.implicitWidth + 16
                        height: 22
                        radius: 11
                        color: Qt.rgba(0, 0.83, 0.67, uiState.darkMode ? 0.12 : 0.14)

                        Text {
                            id: resultCountText
                            anchors.centerIn: parent
                            text: addAppDialog.visibleApps.length
                            font { family: uiState.fontFamily; pixelSize: 10; bold: true }
                            color: theme.accent
                        }
                    }
                }

                Rectangle {
                    anchors.top: resultsHeader.bottom
                    anchors.topMargin: 12
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    radius: 20
                    color: theme.bg
                    border.width: 1
                    border.color: theme.border

                    ListView {
                        id: appResultsList
                        anchors.fill: parent
                        anchors.margins: 10
                        clip: true
                        model: addAppDialog.visibleApps
                        spacing: 6
                        visible: addAppDialog.visibleApps.length > 0
                        boundsBehavior: Flickable.StopAtBounds

                        delegate: Rectangle {
                            width: ListView.view.width
                            height: 58
                            radius: 15
                            color: selectedKnownApp && selectedKnownApp.id === modelData.id
                                   ? Qt.rgba(0, 0.83, 0.67, uiState.darkMode ? 0.16 : 0.12)
                                   : appRowMa.containsMouse
                                     ? Qt.rgba(1, 1, 1, uiState.darkMode ? 0.06 : 0.6)
                                     : "transparent"
                            border.width: selectedKnownApp && selectedKnownApp.id === modelData.id ? 1 : 0
                            border.color: theme.accent

                            Row {
                                anchors.fill: parent
                                anchors.leftMargin: 14
                                anchors.rightMargin: 14
                                spacing: 12

                                Image {
                                    anchors.verticalCenter: parent.verticalCenter
                                    source: modelData.iconSource || ""
                                    width: 24
                                    height: 24
                                    sourceSize.width: 24
                                    sourceSize.height: 24
                                    fillMode: Image.PreserveAspectFit
                                    smooth: true
                                    visible: source !== ""
                                }

                                Column {
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: 2

                                    Text {
                                        text: modelData.label || ""
                                        font { family: uiState.fontFamily; pixelSize: 13; bold: true }
                                        color: theme.textPrimary
                                        elide: Text.ElideRight
                                        width: 470
                                    }

                                    Text {
                                        text: appLocationLabel(modelData)
                                        font { family: uiState.fontFamily; pixelSize: 10 }
                                        color: theme.textSecondary
                                        elide: Text.ElideRight
                                        width: 470
                                    }
                                }

                                Item {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 1
                                    height: 1
                                }
                            }

                            MouseArea {
                                id: appRowMa
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: selectedKnownApp = modelData
                                onDoubleClicked: {
                                    selectedKnownApp = modelData
                                    backend.addProfile(modelData.id)
                                    addAppDialog.close()
                                }
                            }
                        }
                    }

                    Column {
                        width: parent.width - 48
                        anchors.centerIn: parent
                        spacing: 8
                        visible: addAppDialog.visibleApps.length === 0

                        Text {
                            width: parent.width
                            horizontalAlignment: Text.AlignHCenter
                            text: addAppDialog.searching
                                  ? s["mouse.no_matched"]
                                  : s["mouse.no_suggested"]
                            font { family: uiState.fontFamily; pixelSize: 13; bold: true }
                            color: theme.textPrimary
                            wrapMode: Text.WordWrap
                        }

                        Text {
                            width: parent.width
                            horizontalAlignment: Text.AlignHCenter
                            text: addAppDialog.searching
                                  ? s["mouse.try_different"]
                                  : s["mouse.use_search"]
                            font { family: uiState.fontFamily; pixelSize: 11 }
                            color: theme.textSecondary
                            wrapMode: Text.WordWrap
                        }
                    }
                }
            }

            Item {
                id: footerRow
                anchors.left: parent.left
                anchors.leftMargin: 24
                anchors.right: parent.right
                anchors.rightMargin: 24
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 24
                height: 48

                Rectangle {
                    id: createButton
                    anchors.right: parent.right
                    width: 160
                    height: parent.height
                    radius: 16
                    color: selectedKnownApp
                           ? (createDialogMa.containsMouse ? theme.accentHover : theme.accent)
                           : Qt.rgba(0, 0.83, 0.67, 0.22)

                    Text {
                        anchors.centerIn: parent
                        text: s["mouse.create_profile"]
                        font { family: uiState.fontFamily; pixelSize: 12; bold: true }
                        color: selectedKnownApp ? theme.bgSidebar : theme.textSecondary
                    }

                    MouseArea {
                        id: createDialogMa
                        anchors.fill: parent
                        enabled: !!selectedKnownApp
                        hoverEnabled: enabled
                        cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                        onClicked: {
                            if (selectedKnownApp) {
                                backend.addProfile(selectedKnownApp.id)
                                addAppDialog.close()
                            }
                        }
                    }
                }

                Rectangle {
                    anchors.right: createButton.left
                    anchors.rightMargin: 10
                    width: 108
                    height: parent.height
                    radius: 16
                    color: cancelDialogMa.containsMouse
                           ? Qt.rgba(1, 1, 1, uiState.darkMode ? 0.08 : 0.55)
                           : theme.bgSubtle
                    border.width: 1
                    border.color: theme.border

                    Text {
                        anchors.centerIn: parent
                        text: s["mouse.cancel"]
                        font { family: uiState.fontFamily; pixelSize: 12; bold: true }
                        color: theme.textPrimary
                    }

                    MouseArea {
                        id: cancelDialogMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: addAppDialog.close()
                    }
                }
            }
        }
    }

    Dialog {
        id: deleteDialog
        parent: Overlay.overlay
        modal: true
        focus: true
        title: s["mouse.delete_dialog.title"]
        width: 380
        x: Math.round((parent.width - width) / 2)
        y: Math.round((parent.height - height) / 2)
        standardButtons: Dialog.Ok | Dialog.Cancel

        function confirmDelete() {
            if (pendingDeleteProfile && pendingDeleteProfile !== "default") {
                backend.deleteProfile(pendingDeleteProfile)
                selectProfile(backend.activeProfile)
            }
            pendingDeleteProfile = ""
        }

        function cancelDelete() {
            pendingDeleteProfile = ""
        }

        onAccepted: confirmDelete()
        onRejected: cancelDelete()

        contentItem: Column {
            width: deleteDialog.availableWidth
            spacing: 10

            Text {
                width: parent.width
                text: pendingDeleteProfile
                      ? (s["mouse.delete_dialog.confirm_prefix"] || "Delete the profile for ")
                        + selectedProfileLabel
                        + (s["mouse.delete_dialog.confirm_suffix"] || "?")
                      : ""
                font { family: uiState.fontFamily; pixelSize: 13; bold: true }
                color: theme.textPrimary
                wrapMode: Text.WordWrap
            }

            Text {
                width: parent.width
                text: s["mouse.delete_dialog.desc"]
                font { family: uiState.fontFamily; pixelSize: 12 }
                color: theme.textSecondary
                wrapMode: Text.WordWrap
            }
        }
    }

    // ── Key capture dialog for custom shortcuts ──────────────
    KeyCaptureDialog {
        id: keyCaptureDialog
        onCaptured: function(comboString) {
            backend.setProfileMapping(
                keyCaptureDialog.targetProfile,
                keyCaptureDialog.targetButton,
                "custom:" + comboString)
        }
    }
}
