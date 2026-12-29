import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts
import "Theme.js" as Theme

/*  Device + Profiles page. Reused for both the mouse and keyboard pages via the
    `deviceFilter` property ("mouse" / "keyboard").
    Left panel  — profile list with add/delete.
    Right panel — interactive device image with hotspot overlay & action picker.
    Selecting a profile switches which mappings are shown / edited.            */

Item {
    id: devicePage
    readonly property var theme: Theme.palette(uiState.darkMode)
    readonly property bool hasBlockingDialog: addAppDialog.visible
                                             || deleteDialog.visible
                                             || keyCaptureDialog.visible
    property string pendingDeleteProfile: ""

    // Which device class this page instance shows ("mouse" or "keyboard").
    // The same page component backs both the Mouse and Keyboard navbar entries.
    property string deviceFilter: "mouse"
    // All info for THIS page's device class, so the Mouse and Keyboard pages
    // each render their own device independently (multiplexer). The deviceTick
    // reference forces re-evaluation when device info changes.
    readonly property var pageDevice:
        (backend.deviceTick, backend.deviceInfoForType(deviceFilter))
    readonly property bool deviceConnectedHere: pageDevice.connected === true
    // Reactive i18n shortcut — all s["key"] bindings update on lm.languageChanged
    property var s: lm.strings

    // Shared delegate for action-picker ComboBoxes: translates every list item.
    Component {
        id: actionComboDelegate
        ItemDelegate {
            width: parent ? parent.width : implicitWidth
            highlighted: ListView.isCurrentItem
            font { family: uiState.fontFamily; pixelSize: 11 }
            contentItem: Text {
                leftPadding: 10; rightPadding: 10
                text: (lm.strings, lm.trAction(modelData ? modelData.label : ""))
                font { family: uiState.fontFamily; pixelSize: 11 }
                color: highlighted ? devicePage.theme.accent : devicePage.theme.textPrimary
                verticalAlignment: Text.AlignVCenter
            }
            background: Rectangle {
                color: highlighted ? Qt.rgba(0, 0.83, 0.67, 0.1) : "transparent"
            }
        }
    }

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
                           ? (s["device.auto_detect"] || lbl)
                           : lbl
                }
                font { family: uiState.fontFamily; pixelSize: 11 }
                color: highlighted ? devicePage.theme.accent : devicePage.theme.textPrimary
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
    // Crown ratchet/smooth feel for the profile currently being edited.
    property bool selectedCrownSmooth: false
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
        var mappings = backend.getProfileMappings(selectedProfile, deviceFilter)
        var mappingState = ({})
        for (var i = 0; i < mappings.length; i++) {
            var mapping = mappings[i]
            mappingState[mapping.key] = mapping
        }
        selectedProfileMappingState = mappingState
        selectedCrownSmooth = backend.crownSmoothForProfile(selectedProfile)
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
        selectedButton = ""
        selectedButtonName = ""
        selectedActionId = ""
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
            return s["device.installed_app"] || "Installed app"
        if (app.path.indexOf("/Applications/") === 0)
            return s["device.applications"] || "Applications"
        if (app.path.indexOf("/System/Applications/") === 0)
            return s["device.system_applications"] || "System Applications"
        if (app.path.indexOf("/System/Library/CoreServices/") === 0)
            return s["device.macos_coreservices"] || "macOS CoreServices"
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

    // ── Button / hotspot state ────────────────────────────────
    property string selectedButton: ""
    property string selectedButtonName: ""
    property string selectedActionId: ""
    readonly property string hscrollLeftActionId: selectedProfileMappingState.hscroll_left
                                             ? selectedProfileMappingState.hscroll_left.actionId
                                             : "none"
    readonly property string hscrollLeftActionLabel: selectedProfileMappingState.hscroll_left
                                                ? selectedProfileMappingState.hscroll_left.actionLabel
                                                : (s["device.do_nothing"] || "Do Nothing")
    readonly property string hscrollRightActionId: selectedProfileMappingState.hscroll_right
                                              ? selectedProfileMappingState.hscroll_right.actionId
                                              : "none"
    readonly property string hscrollRightActionLabel: selectedProfileMappingState.hscroll_right
                                                 ? selectedProfileMappingState.hscroll_right.actionLabel
                                                 : (s["device.do_nothing"] || "Do Nothing")
    // Unified model: every button uses the categorized action picker. Gesture
    // controls no longer get a dedicated always-on swipe editor (isSwipeButton
    // retired); instead any swipe-capable button opts in via the "Gesture
    // Swipe" action, which reveals the tap + swipe sub-editor below.
    readonly property bool isSwipeButton: false
    // A swipe-capable button (thumb gesture, Sense Panel, mode shift, back,
    // forward, middle -- whichever the device advertises) can be put into
    // gesture mode by choosing "Gesture Swipe". isGestureSwipeMode is true once
    // opted in; its keys are "<button>_tap" and "<button>_left/right/up/down".
    readonly property bool isGestureSwipeEligible:
        selectedButton !== ""
        && backend.gestureSwipeButtons.indexOf(selectedButton) !== -1
    readonly property string _selButtonActionId:
        (selectedButton !== "" && selectedProfileMappingState[selectedButton])
        ? selectedProfileMappingState[selectedButton].actionId : "none"
    readonly property bool isGestureSwipeMode:
        isGestureSwipeEligible && _selButtonActionId === "gesture_swipe"
    // The Gesture button can open the Actions Ring on a long press while its tap
    // keeps the action picked below. Not offered when the tap itself is the ring.
    readonly property bool isHoldRingEligible:
        selectedButton === "gesture" && !!selectedProfileMappingState["gesture_hold"]
        && _selButtonActionId !== "gesture_swipe"
        && _selButtonActionId !== "activate_actions_ring"
    readonly property string holdActionId: isHoldRingEligible
        ? selectedProfileMappingState["gesture_hold"].actionId : "none"
    // Tap + direction bindings for a gesture-pad button ("<owner>_tap" and
    // "<owner>_left/right/up/down").
    readonly property var _gsTapMap: isGestureSwipeMode
        ? selectedProfileMappingState[selectedButton + "_tap"] : null
    readonly property string gsTapActionId: _gsTapMap ? _gsTapMap.actionId : "none"
    readonly property var _gsLeftMap: isGestureSwipeMode
        ? selectedProfileMappingState[selectedButton + "_left"] : null
    readonly property string gsLeftActionId: _gsLeftMap ? _gsLeftMap.actionId : "none"
    readonly property var _gsRightMap: isGestureSwipeMode
        ? selectedProfileMappingState[selectedButton + "_right"] : null
    readonly property string gsRightActionId: _gsRightMap ? _gsRightMap.actionId : "none"
    readonly property var _gsUpMap: isGestureSwipeMode
        ? selectedProfileMappingState[selectedButton + "_up"] : null
    readonly property string gsUpActionId: _gsUpMap ? _gsUpMap.actionId : "none"
    readonly property var _gsDownMap: isGestureSwipeMode
        ? selectedProfileMappingState[selectedButton + "_down"] : null
    readonly property string gsDownActionId: _gsDownMap ? _gsDownMap.actionId : "none"
    readonly property var _swipeTapMap: isSwipeButton
        ? selectedProfileMappingState[selectedButton] : null
    readonly property string swipeTapActionId: _swipeTapMap
        ? _swipeTapMap.actionId : "none"
    readonly property string swipeTapActionLabel: _swipeTapMap
        ? _swipeTapMap.actionLabel : (s["device.do_nothing"] || "Do Nothing")
    readonly property var _swipeLeftMap: isSwipeButton
        ? selectedProfileMappingState[selectedButton + "_left"] : null
    readonly property string swipeLeftActionId: _swipeLeftMap
        ? _swipeLeftMap.actionId : "none"
    readonly property var _swipeRightMap: isSwipeButton
        ? selectedProfileMappingState[selectedButton + "_right"] : null
    readonly property string swipeRightActionId: _swipeRightMap
        ? _swipeRightMap.actionId : "none"
    readonly property var _swipeUpMap: isSwipeButton
        ? selectedProfileMappingState[selectedButton + "_up"] : null
    readonly property string swipeUpActionId: _swipeUpMap
        ? _swipeUpMap.actionId : "none"
    readonly property var _swipeDownMap: isSwipeButton
        ? selectedProfileMappingState[selectedButton + "_down"] : null
    readonly property string swipeDownActionId: _swipeDownMap
        ? _swipeDownMap.actionId : "none"

    function selectButton(key) {
        if (selectedButton === key) {
            selectedButton = ""
            selectedButtonName = ""
            selectedActionId = ""
            return
        }
        var mapping = mappingFor(key)
        if (mapping) {
            selectedButton = key
            selectedButtonName = lm.trButton(mapping.name)
            selectedActionId = mapping.actionId
        }
    }

    function selectHScroll() {
        if (selectedButton === "hscroll_left") {
            selectedButton = ""
            selectedButtonName = ""
            selectedActionId = ""
            return
        }
        selectedButton = "hscroll_left"
        selectedButtonName = s["device.horizontal_scroll"] || "Horizontal Scroll"
        var mapping = mappingFor("hscroll_left")
        selectedActionId = mapping ? mapping.actionId : "none"
    }

    Connections {
        id: mappingsConn
        target: backend
        function onMappingsChanged() {
            refreshSelectedProfileMappings()
            if (selectedButton === "") return
            var mapping = mappingFor(selectedButton)
            if (mapping) {
                selectedActionId = mapping.actionId
            }
        }
    }

    function actionFor(key) {
        var mapping = mappingFor(key)
        if (mapping)
            return lm.trAction(mapping.actionLabel)
        return s["device.do_nothing"] || "Do Nothing"
    }

    function actionFor_id(key) {
        var mapping = mappingFor(key)
        if (mapping)
            return mapping.actionId
        return "none"
    }

    function _sentinelIndex(sentinelId) {
        var actions = backend.allActions
        for (var i = 0; i < actions.length; i++)
            if (actions[i].id === sentinelId) return i
        return 0
    }

    function actionIndexForId(actionId) {
        var actions = backend.allActions
        for (var i = 0; i < actions.length; i++)
            if (actions[i].id === actionId) return i
        // Parameterized actions point at their sentinel chip.
        if (actionId.startsWith("custom:")) return _sentinelIndex("__custom__")
        if (actionId.startsWith("open_app:")) return _sentinelIndex("__open_app__")
        return 0
    }

    function customLabel(actionId) {
        if (!actionId.startsWith("custom:") && !actionId.startsWith("open_app:"))
            return ""
        return backend.actionLabelFor(actionId)
    }

    function isCustomAction(actionId) {
        return actionId.startsWith("custom:")
    }

    function isOpenAppAction(actionId) {
        return actionId.startsWith("open_app:")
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
            return s["device.swipes_configured"] || "Swipes configured"
        return actionFor(key)
    }

    function hotspotSublabel(hotspot) {
        if (!hotspot)
            return ""
        if (hotspot.summaryType === "gesture")
            return gestureSummary(hotspot.buttonKey)
        if (hotspot.summaryType === "hscroll")
            return "L: " + lm.trAction(hscrollLeftActionLabel) + " | R: " + lm.trAction(hscrollRightActionLabel)
        return actionFor(hotspot.buttonKey)
    }

    function layoutHasButton(buttonKey) {
        var hotspots = pageDevice.hotspots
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
        return s["device.auto_detect"] || "Auto-detect"
    }

    Connections {
        target: backend
        function onDeviceLayoutChanged() {
            if (selectedButton !== "" && !layoutHasButton(selectedButton)) {
                selectedButton = ""
                selectedButtonName = ""
                selectedActionId = ""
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
            width: 248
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
                                text: s["device.profiles"]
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
                                    text: modelData.label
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
                                          : (s["device.all_applications"] || "All applications")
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
                                    text: s["device.add_app_profile"]
                                    font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                    color: theme.textPrimary
                                }

                                Text {
                                    text: s["device.search_installed_apps"]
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
            width: parent.width - leftPanel.width
            height: parent.height
            contentWidth: availableWidth
            clip: true

            Flickable {
                contentHeight: rightCol.implicitHeight + 32
                boundsBehavior: Flickable.StopAtBounds

                Column {
                    id: rightCol
                    width: parent.width
                    spacing: 0

                    // ── Header ────────────────────────────────
                    Item {
                        id: headerItem
                        width: parent.width; height: 70

                        Row {
                            anchors {
                                left: parent.left; leftMargin: 28
                                right: headerStatusRow.left; rightMargin: 12
                                verticalCenter: parent.verticalCenter
                            }
                            spacing: 12

                            Column {
                                spacing: 3
                                anchors.verticalCenter: parent.verticalCenter

                                Row {
                                    spacing: 8

                                    Text {
                                        text: deviceConnectedHere
                                              ? pageDevice.name
                                              : (deviceFilter === "keyboard"
                                                 ? (s["nav.keyboard"] || "Keyboard")
                                                 : (s["nav.mouse"] || "Mouse"))
                                        font { family: uiState.fontFamily; pixelSize: 20; bold: true }
                                        color: theme.textPrimary
                                        elide: Text.ElideRight
                                        width: Math.min(
                                            implicitWidth,
                                            Math.max(80, headerItem.width
                                                     - headerStatusRow.width - 200))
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
                                            text: selectedProfileLabel
                                            font { family: uiState.fontFamily; pixelSize: 11 }
                                            color: theme.accent
                                        }
                                    }
                                }

                                Text {
                                    text: !deviceConnectedHere
                                          ? (deviceFilter === "keyboard"
                                             ? s["device.turn_on_keyboard"]
                                             : s["device.turn_on_mouse"])
                                          : pageDevice.interactive
                                            ? (deviceFilter === "keyboard"
                                               ? s["device.click_key"]
                                               : s["device.click_dot"])
                                            : s["device.choose_layout"]
                                    font { family: uiState.fontFamily; pixelSize: 12 }
                                    color: theme.textSecondary
                                }
                            }
                        }

                        // Right-side status row: delete button + battery + connection
                        Row {
                            id: headerStatusRow
                            anchors {
                                right: parent.right; rightMargin: 28
                                verticalCenter: parent.verticalCenter
                            }
                            spacing: 8

                            // Copy configuration from another profile
                            Rectangle {
                                visible: selectedProfile !== "" && backend.profiles.length > 1
                                width: copyRow.implicitWidth + 18
                                height: 28
                                radius: 10
                                color: copyMa.containsMouse ? theme.bgCardHover : theme.bgSubtle
                                border.width: 1
                                border.color: theme.border
                                Behavior on color { ColorAnimation { duration: 120 } }
                                anchors.verticalCenter: parent.verticalCenter

                                Row {
                                    id: copyRow
                                    anchors.centerIn: parent
                                    spacing: 6

                                    AppIcon {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: 14; height: 14
                                        name: "sliders-horizontal"
                                        iconColor: theme.textSecondary
                                    }

                                    Text {
                                        text: s["device.copy_profile"] || "Copy from…"
                                        font { family: uiState.fontFamily; pixelSize: 10; bold: true }
                                        color: theme.textPrimary
                                    }
                                }

                                MouseArea {
                                    id: copyMa
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        copyFromDialog.refreshSources()
                                        copyFromDialog.open()
                                    }
                                }
                            }

                            // Delete profile button (not for default)
                            Rectangle {
                                visible: selectedProfile !== ""
                                         && selectedProfile !== "default"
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
                                        text: s["device.delete_profile"]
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
                                visible: deviceConnectedHere && (pageDevice.battery >= 0 || pageDevice.batteryCharging)
                                width: battRow.implicitWidth + 16
                                height: 24; radius: 12
                                anchors.verticalCenter: parent.verticalCenter
                                readonly property int shownLevel:
                                    pageDevice.batteryCharging ? 100 : pageDevice.battery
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
                                        name: pageDevice.batteryCharging ? "battery-charging" : "battery-high"
                                        iconColor: {
                                            var lvl = battBadge.shownLevel
                                            if (lvl <= 20) return "#e05555"
                                            if (lvl <= 40) return "#e09045"
                                            return theme.accent
                                        }
                                    }

                                    Text {
                                        text: {
                                            if (pageDevice.batteryCharging) {
                                                if (pageDevice.battery === 100)
                                                    return s["device.battery_charged"]
                                                if (pageDevice.battery < 0)
                                                    return pageDevice.batteryLastKnown >= 0
                                                        ? s["device.battery_charging_last"].replace(
                                                              "{level}", pageDevice.batteryLastKnown)
                                                        : s["device.battery_charging"]
                                            }
                                            return pageDevice.battery + "%"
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
                                color: deviceConnectedHere
                                       ? Qt.rgba(0, 0.83, 0.67, 0.12)
                                       : Qt.rgba(0.9, 0.3, 0.3, 0.15)

                                Row {
                                    id: statusRow
                                    anchors.centerIn: parent
                                    spacing: 5

                                    Rectangle {
                                        width: 7; height: 7; radius: 4
                                        color: deviceConnectedHere
                                               ? theme.accent : "#e05555"
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                    Text {
                                        text: deviceConnectedHere
                                              ? (s["device.connected"]
                                                 + (pageDevice.transport !== ""
                                                    ? " · " + pageDevice.transport : ""))
                                              : s["device.not_connected"]
                                        font { family: uiState.fontFamily; pixelSize: 11 }
                                        color: deviceConnectedHere
                                               ? theme.accent : "#e05555"
                                    }
                                }
                            }

                            // Layout picker pill (mouse-only: the override
                            // choices are mouse family layouts).
                            Rectangle {
                                visible: deviceConnectedHere && deviceFilter !== "keyboard"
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
                                            return pageDevice.name || "Auto"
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
                                                       ? (s["device.auto_detect"] || lbl)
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
                        id: deviceImageArea
                        width: parent.width
                        // Give the non-interactive control list more vertical
                        // room; interactive keyboard diagrams size to the photo.
                        height: (deviceConnectedHere && !pageDevice.interactive) ? 600
                                : (deviceConnectedHere
                                   && pageDevice.layoutKind === "keyboard")
                                  ? (deviceImg.height + 48) : 420

                        Rectangle {
                            anchors.fill: parent
                            color: theme.bg
                        }

                        Image {
                            id: deviceImg
                            source: pageDevice.image
                            fillMode: Image.PreserveAspectFit
                            // Keyboards are wide: fit the panel width (aspect from
                            // the layout); mice keep their fixed diagram size.
                            readonly property bool isKbd: pageDevice.layoutKind === "keyboard"
                            readonly property real kbdAspect: pageDevice.imageHeight > 0
                                ? pageDevice.imageWidth / pageDevice.imageHeight : 2
                            width: isKbd ? Math.min(parent.width - 32, 760)
                                         : pageDevice.imageWidth
                            height: isKbd ? width / kbdAspect : pageDevice.imageHeight
                            anchors.centerIn: parent
                            visible: deviceConnectedHere
                            smooth: true
                            mipmap: true
                            asynchronous: true
                            cache: true

                            property real offX: (width - paintedWidth) / 2
                            property real offY: (height - paintedHeight) / 2
                        }

                        Rectangle {
                            visible: !deviceConnectedHere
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
                                            text: s["device.waiting_for_connection"]
                                            font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                            color: "#e05555"
                                        }
                                    }
                                }

                                Text {
                                    width: parent.width
                                    text: deviceFilter === "keyboard"
                                          ? s["device.connect_keyboard"]
                                          : s["device.connect_mouse"]
                                    wrapMode: Text.WordWrap
                                    font { family: uiState.fontFamily; pixelSize: 26; bold: true }
                                    color: theme.textPrimary
                                }

                                Text {
                                    width: Math.min(parent.width, 680)
                                    text: deviceFilter === "keyboard"
                                          ? s["device.connect_keyboard_desc"]
                                          : s["device.connect_mouse_desc"]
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
                                            text: s["device.layout_appears_auto"]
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
                                            text: s["device.per_device_settings"]
                                            font { family: uiState.fontFamily; pixelSize: 11 }
                                            color: theme.textSecondary
                                        }
                                    }
                                }
                            }
                        }

                        Repeater {
                            // Mouse hotspot dots (callout style). Keyboards use
                            // the key-region overlay below instead.
                            model: (deviceConnectedHere
                                    && pageDevice.layoutKind !== "keyboard")
                                   ? pageDevice.hotspots : []

                            delegate: HotspotDot {
                                required property int index
                                readonly property var hotspot: pageDevice.hotspots[index]
                                anchors.fill: deviceImageArea
                                imgItem: deviceImg
                                normX: Number(hotspot["normX"] || 0)
                                normY: Number(hotspot["normY"] || 0)
                                buttonKey: String(hotspot["buttonKey"] || "")
                                isHScroll: hotspot["isHScroll"] === true
                                label: String(hotspot["label"] || hotspot["buttonKey"] || "")
                                sublabel: hotspotSublabel(hotspot)
                                labelSide: String(hotspot["labelSide"] || "right")
                                labelOffX: hotspot["labelOffX"] === undefined ? 120 : Number(hotspot["labelOffX"])
                                labelOffY: hotspot["labelOffY"] === undefined ? -30 : Number(hotspot["labelOffY"])
                            }
                        }

                        // Interactive keyboard overlay: clickable key regions.
                        Repeater {
                            model: (deviceConnectedHere
                                    && pageDevice.layoutKind === "keyboard")
                                   ? pageDevice.hotspots : []

                            delegate: KeyHotspot {
                                required property int index
                                readonly property var hotspot: pageDevice.hotspots[index]
                                anchors.fill: deviceImageArea
                                imgItem: deviceImg
                                normX: Number(hotspot["normX"] || 0)
                                normY: Number(hotspot["normY"] || 0)
                                normW: Number(hotspot["normW"] || 0.03)
                                normH: Number(hotspot["normH"] || 0.075)
                                buttonKey: String(hotspot["buttonKey"] || "")
                                label: String(hotspot["label"] || hotspot["buttonKey"] || "")
                            }
                        }

                        // Interactive Crown dial (Craft only).
                        CrownControl {
                            visible: deviceConnectedHere
                                     && pageDevice.layoutKind === "keyboard"
                                     && !!pageDevice.crown
                            anchors.fill: deviceImageArea
                            imgItem: deviceImg
                            crown: pageDevice.crown || ({})
                            crownButtons: {
                                var out = []
                                var bs = pageDevice.buttons
                                for (var i = 0; i < bs.length; i++) {
                                    if (String(bs[i].key).indexOf("crown_") === 0)
                                        out.push(bs[i])
                                }
                                return out
                            }
                        }

                        Rectangle {
                            visible: deviceConnectedHere && !pageDevice.interactive
                            width: Math.min(460, parent.width - 48)
                            // Bound to the image area; a long control list (e.g.
                            // the Craft's crown + keys) scrolls inside the card
                            // instead of overflowing onto the action picker.
                            height: Math.min(76 + (pageDevice.hasCrown ? 36 : 0)
                                             + pageDevice.buttons.length * 44,
                                             parent.height - 16)
                            radius: 16
                            color: theme.bgCard
                            border.width: 1
                            border.color: theme.border
                            anchors.centerIn: parent

                            Item {
                                anchors.fill: parent
                                anchors.margins: 16

                                Column {
                                    id: fallbackHeader
                                    anchors { top: parent.top; left: parent.left; right: parent.right }
                                    spacing: 6

                                    Text {
                                        text: s["device.interactive_layout_coming"]
                                        width: parent.width
                                        font { family: uiState.fontFamily; pixelSize: 15; bold: true }
                                        color: theme.textPrimary
                                    }

                                    Text {
                                        text: pageDevice.note
                                        width: parent.width
                                        wrapMode: Text.WordWrap
                                        font { family: uiState.fontFamily; pixelSize: 12 }
                                        color: theme.textSecondary
                                        visible: text !== ""
                                    }

                                    // Crown feel toggle (Craft keyboards only).
                                    Row {
                                        visible: pageDevice.hasCrown
                                        spacing: 10
                                        topPadding: 2

                                        Text {
                                            text: s["device.crown_rotation"] || "Crown rotation"
                                            anchors.verticalCenter: parent.verticalCenter
                                            font { family: uiState.fontFamily; pixelSize: 12; bold: true }
                                            color: theme.textPrimary
                                        }

                                        Row {
                                            spacing: 0
                                            anchors.verticalCenter: parent.verticalCenter
                                            Repeater {
                                                model: [{ smooth: false }, { smooth: true }]
                                                delegate: Rectangle {
                                                    required property var modelData
                                                    width: 76; height: 26
                                                    radius: 7
                                                    color: backend.crownSmooth === modelData.smooth
                                                           ? theme.accent : "transparent"
                                                    border.width: 1
                                                    border.color: backend.crownSmooth === modelData.smooth
                                                                  ? theme.accent : theme.border
                                                    Text {
                                                        anchors.centerIn: parent
                                                        text: modelData.smooth
                                                              ? (s["device.smooth"] || "Smooth")
                                                              : (s["device.ratchet"] || "Ratchet")
                                                        font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                                        color: backend.crownSmooth === modelData.smooth
                                                               ? theme.bgCard : theme.textSecondary
                                                    }
                                                    MouseArea {
                                                        anchors.fill: parent
                                                        cursorShape: Qt.PointingHandCursor
                                                        onClicked: backend.setCrownSmooth(modelData.smooth)
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }

                                // Scrollable control list for devices without an
                                // interactive overlay (keyboards, generic mice).
                                ListView {
                                    id: fallbackList
                                    anchors {
                                        top: fallbackHeader.bottom; topMargin: 10
                                        left: parent.left; right: parent.right
                                        bottom: parent.bottom
                                    }
                                    clip: true
                                    spacing: 4
                                    model: pageDevice.buttons
                                    boundsBehavior: Flickable.StopAtBounds
                                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                                    delegate: Rectangle {
                                        required property var modelData
                                        width: fallbackList.width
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

                    // ── Separator ─────────────────────────────
                    Rectangle {
                        width: parent.width - 56; height: 1
                        color: theme.border
                        anchors.horizontalCenter: parent.horizontalCenter
                        visible: selectedButton !== ""
                    }

                    // ── Action picker ─────────────────────────
                    Rectangle {
                        id: actionPicker
                        width: parent.width - 56
                        anchors.horizontalCenter: parent.horizontalCenter
                        height: selectedButton !== ""
                                ? pickerCol.implicitHeight + 32 : 0
                        clip: true
                        color: "transparent"
                        visible: height > 0

                        Behavior on height {
                            NumberAnimation { duration: 250; easing.type: Easing.OutQuad }
                        }

                        Column {
                            id: pickerCol
                            anchors {
                                left: parent.left; right: parent.right
                                top: parent.top; topMargin: 16
                            }
                            spacing: 16

                            RowLayout {
                                width: parent.width
                                spacing: 12

                                Rectangle {
                                    width: 6; height: pickerTitleCol.height
                                    radius: 3; color: theme.accent
                                    Layout.alignment: Qt.AlignVCenter
                                }

                                Column {
                                    id: pickerTitleCol
                                    spacing: 2
                                    Layout.fillWidth: true

                                    Text {
                                        text: selectedButtonName
                                              ? selectedButtonName + (s["device.choose_action_suffix"] || " — Choose Action")
                                              : ""
                                        font { family: uiState.fontFamily; pixelSize: 15; bold: true }
                                        color: theme.textPrimary
                                    }
                                    Text {
                                        text: selectedButton === "hscroll_left"
                                              ? s["device.configure_scroll_actions"]
                                              : isSwipeButton
                                                && backend.supportsGestureDirections
                                                ? s["device.configure_gesture"]
                                              : s["device.select_button_action"]
                                        font { family: uiState.fontFamily; pixelSize: 12 }
                                        color: theme.textSecondary
                                        visible: selectedButton !== ""
                                    }
                                }

                            }

                            // Horizontal scroll: left + right rows
                            Column {
                                width: parent.width
                                spacing: 14
                                visible: selectedButton === "hscroll_left"

                                Text {
                                    text: s["device.scroll_left"]
                                    font { family: uiState.fontFamily; pixelSize: 11;
                                           capitalization: Font.AllUppercase; letterSpacing: 1 }
                                    color: theme.textDim
                                }

                                Flow {
                                    width: parent.width; spacing: 8
                                    Repeater {
                                        model: backend.allActions
                                        delegate: ActionChip {
                                            visible: modelData.id !== "activate_actions_ring"
                                            actionId: modelData.id
                                            actionLabel: modelData.id === "__custom__" && isCustomAction(hscrollLeftActionId)
                                                         ? customLabel(hscrollLeftActionId)
                                                         : (lm.strings, lm.trAction(modelData.label))
                                            isCurrent: modelData.id === "__custom__"
                                                       ? isCustomAction(hscrollLeftActionId)
                                                       : modelData.id === hscrollLeftActionId
                                            onPicked: function(aid) {
                                                if (aid === "__custom__") {
                                                    keyCaptureDialog.open(selectedProfile, "hscroll_left")
                                                    return
                                                }
                                                backend.setProfileMapping(
                                                    selectedProfile, "hscroll_left", aid)
                                            }
                                        }
                                    }
                                }

                                Item { width: 1; height: 4 }

                                Text {
                                    text: s["device.scroll_right"]
                                    font { family: uiState.fontFamily; pixelSize: 11;
                                           capitalization: Font.AllUppercase; letterSpacing: 1 }
                                    color: theme.textDim
                                }

                                Flow {
                                    width: parent.width; spacing: 8
                                    Repeater {
                                        model: backend.allActions
                                        delegate: ActionChip {
                                            visible: modelData.id !== "activate_actions_ring"
                                            actionId: modelData.id
                                            actionLabel: modelData.id === "__custom__" && isCustomAction(hscrollRightActionId)
                                                         ? customLabel(hscrollRightActionId)
                                                         : (lm.strings, lm.trAction(modelData.label))
                                            isCurrent: modelData.id === "__custom__"
                                                       ? isCustomAction(hscrollRightActionId)
                                                       : modelData.id === hscrollRightActionId
                                            onPicked: function(aid) {
                                                if (aid === "__custom__") {
                                                    keyCaptureDialog.open(selectedProfile, "hscroll_right")
                                                    return
                                                }
                                                backend.setProfileMapping(
                                                    selectedProfile, "hscroll_right", aid)
                                            }
                                        }
                                    }
                                }
                            }

                            Column {
                                width: parent.width
                                spacing: 14
                                visible: isSwipeButton
                                         && backend.supportsGestureDirections

                                Text {
                                    text: s["device.tap_action"]
                                    font { family: uiState.fontFamily; pixelSize: 11;
                                           capitalization: Font.AllUppercase; letterSpacing: 1 }
                                    color: theme.textDim
                                }

                                ComboBox {
                                    width: parent.width
                                    model: backend.allActions
                                    textRole: "label"
                                    delegate: actionComboDelegate
                                    Material.accent: theme.accent
                                    font { family: uiState.fontFamily; pixelSize: 11 }
                                    currentIndex: actionIndexForId(swipeTapActionId)
                                    displayText: (isCustomAction(swipeTapActionId) || isOpenAppAction(swipeTapActionId))
                                                 ? customLabel(swipeTapActionId)
                                                 : (lm.strings, lm.trAction(currentText))
                                    onActivated: function(index) {
                                        var aid = backend.allActions[index].id
                                        if (aid === "__custom__") {
                                            keyCaptureDialog.open(selectedProfile, selectedButton)
                                            return
                                        }
                                        if (aid === "__open_app__") {
                                            backend.pickAppForMapping(selectedProfile, selectedButton)
                                            return
                                        }
                                        backend.setProfileMapping(selectedProfile, selectedButton, aid)
                                        selectedActionId = aid
                                    }
                                }

                                Rectangle {
                                    visible: swipeTapActionId === "none"
                                    width: parent.width
                                    height: 1
                                    color: theme.border
                                }

                                Row {
                                    visible: swipeTapActionId === "none"
                                    width: parent.width
                                    spacing: 12

                                Text {
                                    text: s["device.threshold"]
                                    font { family: uiState.fontFamily; pixelSize: 12; bold: true }
                                    color: theme.textPrimary
                                }

                                    Text {
                                        text: (
                                            gestureThresholdSlider.pressed
                                            ? Math.round(gestureThresholdSlider.value / 5.0) * 5
                                            : backend.gestureThreshold
                                        ) + " px"
                                        font { family: uiState.fontFamily; pixelSize: 12 }
                                        color: theme.textSecondary
                                    }
                                }

                                WheelSafeSlider {
                                    id: gestureThresholdSlider
                                    visible: swipeTapActionId === "none"
                                    width: parent.width
                                    from: 20
                                    to: 400
                                    stepSize: 5
                                    value: backend.gestureThreshold
                                    accentColor: theme.accent
                                    accentDimColor: theme.accentDim
                                    trackColor: theme.border
                                    onMoved: gestureThresholdSave.restart()
                                    onPressedChanged: {
                                        if (!pressed) {
                                            gestureThresholdSave.stop()
                                            backend.setGestureThreshold(
                                                Math.round(value / 5.0) * 5)
                                        }
                                    }
                                }

                                Timer {
                                    id: gestureThresholdSave
                                    interval: 250
                                    repeat: false
                                    onTriggered: backend.setGestureThreshold(
                                        Math.round(gestureThresholdSlider.value / 5.0) * 5)
                                }

                                Text {
                                    visible: swipeTapActionId === "none"
                                    text: s["device.swipe_actions"]
                                    font { family: uiState.fontFamily; pixelSize: 11;
                                           capitalization: Font.AllUppercase; letterSpacing: 1 }
                                    color: theme.textDim
                                }

                                RowLayout {
                                    visible: swipeTapActionId === "none"
                                    width: parent.width
                                    spacing: 12

                                    Text {
                                        text: s["device.swipe_left"]
                                        Layout.preferredWidth: 100
                                        font { family: uiState.fontFamily; pixelSize: 12 }
                                        color: theme.textPrimary
                                    }

                                    ComboBox {
                                        Layout.fillWidth: true
                                        model: backend.allActions
                                        textRole: "label"
                                        delegate: actionComboDelegate
                                        Material.accent: theme.accent
                                        font { family: uiState.fontFamily; pixelSize: 11 }
                                        currentIndex: actionIndexForId(swipeLeftActionId)
                                        displayText: (isCustomAction(swipeLeftActionId) || isOpenAppAction(swipeLeftActionId))
                                                     ? customLabel(swipeLeftActionId)
                                                     : (lm.strings, lm.trAction(currentText))
                                        onActivated: function(index) {
                                            var aid = backend.allActions[index].id
                                            if (aid === "__custom__") {
                                                keyCaptureDialog.open(selectedProfile, selectedButton + "_left")
                                                return
                                            }
                                            if (aid === "__open_app__") {
                                                backend.pickAppForMapping(selectedProfile, selectedButton + "_left")
                                                return
                                            }
                                            backend.setProfileMapping(
                                                selectedProfile, selectedButton + "_left", aid)
                                        }
                                    }
                                }

                                RowLayout {
                                    visible: swipeTapActionId === "none"
                                    width: parent.width
                                    spacing: 12

                                    Text {
                                        text: s["device.swipe_right"]
                                        Layout.preferredWidth: 100
                                        font { family: uiState.fontFamily; pixelSize: 12 }
                                        color: theme.textPrimary
                                    }

                                    ComboBox {
                                        Layout.fillWidth: true
                                        model: backend.allActions
                                        textRole: "label"
                                        delegate: actionComboDelegate
                                        Material.accent: theme.accent
                                        font { family: uiState.fontFamily; pixelSize: 11 }
                                        currentIndex: actionIndexForId(swipeRightActionId)
                                        displayText: (isCustomAction(swipeRightActionId) || isOpenAppAction(swipeRightActionId))
                                                     ? customLabel(swipeRightActionId)
                                                     : (lm.strings, lm.trAction(currentText))
                                        onActivated: function(index) {
                                            var aid = backend.allActions[index].id
                                            if (aid === "__custom__") {
                                                keyCaptureDialog.open(selectedProfile, selectedButton + "_right")
                                                return
                                            }
                                            if (aid === "__open_app__") {
                                                backend.pickAppForMapping(selectedProfile, selectedButton + "_right")
                                                return
                                            }
                                            backend.setProfileMapping(
                                                selectedProfile, selectedButton + "_right", aid)
                                        }
                                    }
                                }

                                RowLayout {
                                    visible: swipeTapActionId === "none"
                                    width: parent.width
                                    spacing: 12

                                    Text {
                                        text: s["device.swipe_up"]
                                        Layout.preferredWidth: 100
                                        font { family: uiState.fontFamily; pixelSize: 12 }
                                        color: theme.textPrimary
                                    }

                                    ComboBox {
                                        Layout.fillWidth: true
                                        model: backend.allActions
                                        textRole: "label"
                                        delegate: actionComboDelegate
                                        Material.accent: theme.accent
                                        font { family: uiState.fontFamily; pixelSize: 11 }
                                        currentIndex: actionIndexForId(swipeUpActionId)
                                        displayText: (isCustomAction(swipeUpActionId) || isOpenAppAction(swipeUpActionId))
                                                     ? customLabel(swipeUpActionId)
                                                     : (lm.strings, lm.trAction(currentText))
                                        onActivated: function(index) {
                                            var aid = backend.allActions[index].id
                                            if (aid === "__custom__") {
                                                keyCaptureDialog.open(selectedProfile, selectedButton + "_up")
                                                return
                                            }
                                            if (aid === "__open_app__") {
                                                backend.pickAppForMapping(selectedProfile, selectedButton + "_up")
                                                return
                                            }
                                            backend.setProfileMapping(
                                                selectedProfile, selectedButton + "_up", aid)
                                        }
                                    }
                                }

                                RowLayout {
                                    visible: swipeTapActionId === "none"
                                    width: parent.width
                                    spacing: 12

                                    Text {
                                        text: s["device.swipe_down"]
                                        Layout.preferredWidth: 100
                                        font { family: uiState.fontFamily; pixelSize: 12 }
                                        color: theme.textPrimary
                                    }

                                    ComboBox {
                                        Layout.fillWidth: true
                                        model: backend.allActions
                                        textRole: "label"
                                        delegate: actionComboDelegate
                                        Material.accent: theme.accent
                                        font { family: uiState.fontFamily; pixelSize: 11 }
                                        currentIndex: actionIndexForId(swipeDownActionId)
                                        displayText: (isCustomAction(swipeDownActionId) || isOpenAppAction(swipeDownActionId))
                                                     ? customLabel(swipeDownActionId)
                                                     : (lm.strings, lm.trAction(currentText))
                                        onActivated: function(index) {
                                            var aid = backend.allActions[index].id
                                            if (aid === "__custom__") {
                                                keyCaptureDialog.open(selectedProfile, selectedButton + "_down")
                                                return
                                            }
                                            if (aid === "__open_app__") {
                                                backend.pickAppForMapping(selectedProfile, selectedButton + "_down")
                                                return
                                            }
                                            backend.setProfileMapping(
                                                selectedProfile, selectedButton + "_down", aid)
                                        }
                                    }
                                }
                            }

                            // Single button: categorized chips
                            Column {
                                width: parent.width
                                spacing: 14
                                visible: selectedButton !== ""
                                         && selectedButton !== "hscroll_left"
                                         && !(isSwipeButton
                                              && backend.supportsGestureDirections)
                                         && !isGestureSwipeMode

                                // Opt-in: turn an eligible button (back/forward/
                                // middle the device advertises) into a gesture pad.
                                Column {
                                    width: parent.width
                                    spacing: 8
                                    visible: isGestureSwipeEligible
                                             && backend.supportsGestureDirections

                                    Text {
                                        text: s["device.gesture"] || "Gesture"
                                        font { family: uiState.fontFamily; pixelSize: 11;
                                               capitalization: Font.AllUppercase; letterSpacing: 1 }
                                        color: theme.textDim
                                    }

                                    Flow {
                                        width: parent.width; spacing: 8
                                        ActionChip {
                                            actionId: "gesture_swipe"
                                            actionLabel: s["device.gesture_swipe"] || "Gesture Swipe"
                                            isCurrent: selectedActionId === "gesture_swipe"
                                            onPicked: function(aid) {
                                                backend.setProfileMapping(
                                                    selectedProfile, selectedButton, "gesture_swipe")
                                                selectedActionId = "gesture_swipe"
                                            }
                                        }
                                    }
                                }

                                // Long press: open the Actions Ring, tap unchanged.
                                Column {
                                    width: parent.width
                                    spacing: 8
                                    visible: isHoldRingEligible

                                    Text {
                                        text: s["device.press_and_hold"] || "Press and hold"
                                        font { family: uiState.fontFamily; pixelSize: 11;
                                               capitalization: Font.AllUppercase; letterSpacing: 1 }
                                        color: theme.textDim
                                    }

                                    Flow {
                                        width: parent.width; spacing: 8
                                        Repeater {
                                            model: [
                                                { id: "none", label: "Do Nothing" },
                                                { id: "activate_actions_ring", label: "Actions Ring" }
                                            ]
                                            delegate: ActionChip {
                                                actionId: modelData.id
                                                actionLabel: (lm.strings, lm.trAction(modelData.label))
                                                isCurrent: modelData.id === holdActionId
                                                onPicked: function(aid) {
                                                    backend.setProfileMapping(
                                                        selectedProfile, "gesture_hold", aid)
                                                }
                                            }
                                        }
                                    }
                                }

                                Repeater {
                                    model: pageDevice.actionCategories

                                    delegate: Column {
                                        width: parent.width
                                        spacing: 8

                                        Text {
                                            text: { var _lang = lm.strings; return lm.trCategory(modelData.category) }
                                            font { family: uiState.fontFamily; pixelSize: 11;
                                                   capitalization: Font.AllUppercase;
                                                   letterSpacing: 1 }
                                            color: theme.textDim
                                        }

                                        Flow {
                                            width: parent.width; spacing: 8
                                            Repeater {
                                                model: modelData.actions
                                                delegate: ActionChip {
                                                    actionId: modelData.id
                                                    actionLabel: (modelData.id === "__custom__" && isCustomAction(selectedActionId))
                                                                 || (modelData.id === "__open_app__" && isOpenAppAction(selectedActionId))
                                                                 ? customLabel(selectedActionId)
                                                                 : (lm.strings, lm.trAction(modelData.label))
                                                    isCurrent: modelData.id === "__custom__"
                                                               ? isCustomAction(selectedActionId)
                                                               : modelData.id === "__open_app__"
                                                                 ? isOpenAppAction(selectedActionId)
                                                                 : modelData.id === selectedActionId
                                                    onPicked: function(aid) {
                                                        if (aid === "__custom__") {
                                                            keyCaptureDialog.open(selectedProfile, selectedButton)
                                                            return
                                                        }
                                                        if (aid === "__open_app__") {
                                                            backend.pickAppForMapping(selectedProfile, selectedButton)
                                                            return
                                                        }
                                                        backend.setProfileMapping(
                                                            selectedProfile,
                                                            selectedButton, aid)
                                                        selectedActionId = aid
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }

                            // ── Per-button Gesture Swipe editor ──────────────
                            // Shown when an eligible button's action is set to
                            // "Gesture Swipe": a tap action plus four swipe
                            // directions, like the thumb Gesture button. Keys are
                            // "<button>_tap" and "<button>_left/right/up/down".
                            Column {
                                width: parent.width
                                spacing: 14
                                visible: isGestureSwipeMode

                                RowLayout {
                                    width: parent.width
                                    Text {
                                        text: s["device.gesture_swipe"] || "Gesture Swipe"
                                        Layout.fillWidth: true
                                        font { family: uiState.fontFamily; pixelSize: 11;
                                               capitalization: Font.AllUppercase; letterSpacing: 1 }
                                        color: theme.textDim
                                    }
                                    Text {
                                        text: s["device.remove"] || "Remove"
                                        font { family: uiState.fontFamily; pixelSize: 11; underline: true }
                                        color: theme.accent
                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                backend.setProfileMapping(
                                                    selectedProfile, selectedButton, "none")
                                                selectedActionId = "none"
                                            }
                                        }
                                    }
                                }

                                Text {
                                    text: s["device.tap_action"] || "Tap action"
                                    font { family: uiState.fontFamily; pixelSize: 11;
                                           capitalization: Font.AllUppercase; letterSpacing: 1 }
                                    color: theme.textDim
                                }
                                ComboBox {
                                    width: parent.width
                                    model: backend.allActions
                                    textRole: "label"
                                    delegate: actionComboDelegate
                                    Material.accent: theme.accent
                                    font { family: uiState.fontFamily; pixelSize: 11 }
                                    currentIndex: actionIndexForId(gsTapActionId)
                                    displayText: isCustomAction(gsTapActionId)
                                                 ? customLabel(gsTapActionId)
                                                 : (lm.strings, lm.trAction(currentText))
                                    onActivated: function(index) {
                                        var aid = backend.allActions[index].id
                                        if (aid === "__custom__") {
                                            keyCaptureDialog.open(selectedProfile, selectedButton + "_tap")
                                            return
                                        }
                                        backend.setProfileMapping(
                                            selectedProfile, selectedButton + "_tap", aid)
                                    }
                                }

                                Rectangle { width: parent.width; height: 1; color: theme.border }

                                Row {
                                    width: parent.width
                                    spacing: 12
                                    Text {
                                        text: s["device.threshold"] || "Threshold"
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

                                Text {
                                    text: s["device.swipe_actions"] || "Swipe actions"
                                    font { family: uiState.fontFamily; pixelSize: 11;
                                           capitalization: Font.AllUppercase; letterSpacing: 1 }
                                    color: theme.textDim
                                }

                                Repeater {
                                    model: [
                                        { dir: "left",  label: s["device.swipe_left"]  || "Swipe left",  aid: gsLeftActionId },
                                        { dir: "right", label: s["device.swipe_right"] || "Swipe right", aid: gsRightActionId },
                                        { dir: "up",    label: s["device.swipe_up"]    || "Swipe up",    aid: gsUpActionId },
                                        { dir: "down",  label: s["device.swipe_down"]  || "Swipe down",  aid: gsDownActionId }
                                    ]
                                    delegate: RowLayout {
                                        width: parent.width
                                        spacing: 12
                                        Text {
                                            text: modelData.label
                                            Layout.preferredWidth: 100
                                            font { family: uiState.fontFamily; pixelSize: 12 }
                                            color: theme.textPrimary
                                        }
                                        ComboBox {
                                            Layout.fillWidth: true
                                            model: backend.allActions
                                            textRole: "label"
                                            delegate: actionComboDelegate
                                            Material.accent: theme.accent
                                            font { family: uiState.fontFamily; pixelSize: 11 }
                                            currentIndex: actionIndexForId(modelData.aid)
                                            displayText: isCustomAction(modelData.aid)
                                                         ? customLabel(modelData.aid)
                                                         : (lm.strings, lm.trAction(currentText))
                                            onActivated: function(index) {
                                                var aid = backend.allActions[index].id
                                                var key = selectedButton + "_" + modelData.dir
                                                if (aid === "__custom__") {
                                                    keyCaptureDialog.open(selectedProfile, key)
                                                    return
                                                }
                                                backend.setProfileMapping(selectedProfile, key, aid)
                                            }
                                        }
                                    }
                                }
                            }

                            // ── DPI Presets editor (when cycle_dpi is selected)
                            Rectangle {
                                id: dpiPresetsCard
                                property int activeSlot: 0
                                readonly property var slotColors: ["#e8d44d", "#5da5e8", "#e8943a", "#e05daa"]
                                visible: selectedActionId === "cycle_dpi"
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
                                        text: "DPI PRESETS"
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
                                                text: "Slot " + (dpiPresetsCard.activeSlot + 1) + ": "
                                                      + Math.round(dpiPresetSlider.value) + " DPI"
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
                                        text: "Press the button to cycle: "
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

                            Item { width: 1; height: 8 }
                        }
                    }

                    // ── Device info share card ────────────────
                    // Only for not-yet-recognized devices: invites the user to
                    // submit this device's HID++ details so support can be added.
                    Rectangle {
                        visible: deviceConnectedHere && !pageDevice.recognized
                        width: parent.width - 56
                        anchors.horizontalCenter: parent.horizontalCenter
                        height: shareDevRow.implicitHeight + 24
                        radius: 14
                        color: theme.bgCard
                        border.width: 1
                        border.color: theme.border

                        Row {
                            id: shareDevRow
                            anchors.centerIn: parent
                            spacing: 10

                            Text {
                                text: deviceFilter === "keyboard"
                                      ? (s["device.share_device_keyboard"] || "Help us support your keyboard")
                                      : (s["device.share_device_details"] || "Help us support your mouse")
                                font { family: uiState.fontFamily; pixelSize: 12 }
                                color: theme.textSecondary
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            Rectangle {
                                width: shareDevBtnRow.implicitWidth + 20
                                height: 30; radius: 10
                                color: shareDevBtnMa.containsMouse
                                       ? Qt.rgba(0, 0.83, 0.67, 0.22)
                                       : Qt.rgba(0, 0.83, 0.67, 0.12)
                                anchors.verticalCenter: parent.verticalCenter

                                Row {
                                    id: shareDevBtnRow
                                    anchors.centerIn: parent
                                    spacing: 6

                                    Text {
                                        text: "\uD83D\uDCCB"
                                        font.pixelSize: 13
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                    Text {
                                        text: s["device.copy_device_info"] || "Copy device info"
                                        font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                        color: theme.accent
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }

                                MouseArea {
                                    id: shareDevBtnMa
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        var info = backend.dumpDeviceInfo(deviceFilter)
                                        if (info) {
                                            backend.copyToClipboard(info)
                                            backend.statusMessage(
                                                s["device.device_info_copied"] || "Device info copied to clipboard -- paste it into a GitHub issue!")
                                        } else {
                                            backend.statusMessage(
                                                s["device.no_device_connected"] || "No device connected")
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
                                        text: s["device.debug_events"]
                                        font { family: uiState.fontFamily; pixelSize: 14; bold: true }
                                        color: theme.textPrimary
                                    }

                                    Text {
                                        text: s["device.debug_events_desc"]
                                        font { family: uiState.fontFamily; pixelSize: 11 }
                                        color: theme.textSecondary
                                    }
                                }

                                Switch {
                                    checked: backend.debugEventsEnabled
                                    text: checked ? s["device.on"] : s["device.off"]
                                    Material.accent: theme.accent
                                    onToggled: backend.setDebugEventsEnabled(checked)
                                }

                                Switch {
                                    checked: backend.recordMode
                                    text: checked ? s["device.rec"] : s["device.record"]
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
                                        text: s["device.clear"]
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
                                        text: s["device.clear_rec"]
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
                                        text: "Copy device info"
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
                                                backend.statusMessage("Device info copied to clipboard")
                                            } else {
                                                backend.statusMessage("No device connected")
                                            }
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
                                        text: s["device.live_gesture_monitor"]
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
                                                text: backend.gestureActive ? s["device.held"] : s["device.idle"]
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
                                                text: backend.gestureMoveSeen ? s["device.move_seen"] : s["device.no_move"]
                                                font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                                                color: backend.gestureMoveSeen ? theme.accent : theme.textSecondary
                                            }
                                        }
                                    }

                                    Text {
                                        text: "Source: "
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
                                              : s["device.debug_placeholder"]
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
                                              : s["device.gesture_placeholder"]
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
                        text: s["device.add_app_dialog.title"]
                        font { family: uiState.fontFamily; pixelSize: 17; bold: true }
                        color: theme.textPrimary
                    }

                    Text {
                        text: s["device.add_app_dialog.desc"]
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
                        text: s["device.search_placeholder"]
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
                        text: s["device.browse"]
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
                        text: addAppDialog.searching ? s["device.search_results"] : s["device.suggested_apps"]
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
                                  ? s["device.no_matched"]
                                  : s["device.no_suggested"]
                            font { family: uiState.fontFamily; pixelSize: 13; bold: true }
                            color: theme.textPrimary
                            wrapMode: Text.WordWrap
                        }

                        Text {
                            width: parent.width
                            horizontalAlignment: Text.AlignHCenter
                            text: addAppDialog.searching
                                  ? s["device.try_different"]
                                  : s["device.use_search"]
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
                        text: s["device.create_profile"]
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
                        text: s["device.cancel"]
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
        title: s["device.delete_dialog.title"]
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
                      ? (s["device.delete_dialog.confirm_prefix"] || "Delete the profile for ")
                        + selectedProfileLabel
                        + (s["device.delete_dialog.confirm_suffix"] || "?")
                      : ""
                font { family: uiState.fontFamily; pixelSize: 13; bold: true }
                color: theme.textPrimary
                wrapMode: Text.WordWrap
            }

            Text {
                width: parent.width
                text: s["device.delete_dialog.desc"]
                font { family: uiState.fontFamily; pixelSize: 12 }
                color: theme.textSecondary
                wrapMode: Text.WordWrap
            }
        }
    }

    // ── Copy configuration from another profile ──────────────
    Dialog {
        id: copyFromDialog
        parent: Overlay.overlay
        modal: true
        focus: true
        title: s["device.copy_dialog.title"] || "Copy configuration"
        width: 400
        x: Math.round((parent.width - width) / 2)
        y: Math.round((parent.height - height) / 2)
        standardButtons: Dialog.Ok | Dialog.Cancel

        // Profiles that can be a copy source (everything except the target).
        property var sourceProfiles: []
        function refreshSources() {
            var out = []
            var profs = backend.profiles
            for (var i = 0; i < profs.length; i++)
                if (profs[i].name !== selectedProfile)
                    out.push(profs[i])
            sourceProfiles = out
            sourceCombo.currentIndex = out.length > 0 ? 0 : -1
        }

        onAccepted: {
            if (sourceProfiles.length > 0 && sourceCombo.currentIndex >= 0) {
                backend.copyProfileConfig(
                    sourceProfiles[sourceCombo.currentIndex].name, selectedProfile)
                refreshSelectedProfileMappings()
            }
        }

        contentItem: Column {
            width: copyFromDialog.availableWidth
            spacing: 12

            Text {
                width: parent.width
                text: (s["device.copy_dialog.desc"]
                       || "Copy the button mappings and crown feel into ")
                      + selectedProfileLabel + "."
                font { family: uiState.fontFamily; pixelSize: 13 }
                color: theme.textPrimary
                wrapMode: Text.WordWrap
            }

            Text {
                text: s["device.copy_dialog.source"] || "Copy from profile:"
                font { family: uiState.fontFamily; pixelSize: 11; bold: true }
                color: theme.textSecondary
            }

            ComboBox {
                id: sourceCombo
                width: parent.width
                model: copyFromDialog.sourceProfiles
                textRole: "label"
                Material.accent: theme.accent
                font { family: uiState.fontFamily; pixelSize: 12 }
            }

            Text {
                width: parent.width
                text: s["device.copy_dialog.warn"]
                      || "This replaces the current mappings of this profile."
                font { family: uiState.fontFamily; pixelSize: 11 }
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
            refreshSelectedProfileMappings()
            selectedActionId = "custom:" + comboString
        }
    }
}
