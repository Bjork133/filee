import QtQuick
import QtQuick.Layouts
import Quickshell
import qs as Shell
import qs.sdk

Popup {
    id: root

    readonly property var main: plugin ? plugin.main : null
    readonly property bool blocked: main === null || !main.allowed
    readonly property string failedProbe: main ? main.probeError : ""
    readonly property bool active: main !== null && main.allowed && main.ready && main.probeError === ""
    readonly property var targets: main ? main.availableTargets : []
    readonly property string targetNotice: main ? main.targetNotice : ""
    readonly property real progress: {
        if (!main || main.jobs.length === 0) return 0;
        let finished = 0;
        for (const job of main.jobs) if (job.status === "done" || job.status === "error") finished++;
        return finished / main.jobs.length;
    }
    readonly property string busyLabel: {
        if (!main || !main.busy) return "";
        const total = main.jobs.length;
        let current = 0;
        for (let i = 0; i < total; i++) {
            if (main.jobs[i].status === "running") {
                current = i + 1;
                break;
            }
        }
        if (current === 0) {
            let finished = 0;
            for (const job of main.jobs) if (job.status === "done" || job.status === "error") finished++;
            current = Math.min(total, finished + 1);
        }
        return plugin.t("converting", "Converting {done} of {total}")
            .replace("{done}", current)
            .replace("{total}", total);
    }

    property bool dragOver: false
    property real introMain: 0

    function pickFiles() {
        if (!root.main || root.main.busy) return;
        root.main.pickerScreen = root.QsWindow.window.screen;
        plugin.windows.open("picker");
        root.close();
    }

    function kindIcon(kind) {
        switch (kind) {
        case "image": return "󰋩";
        case "audio": return "󰝚";
        case "video": return "󰕧";
        default: return "󰈙";
        }
    }

    function baseName(path) {
        const text = String(path);
        const cut = text.lastIndexOf("/");
        return cut >= 0 ? text.slice(cut + 1) : text;
    }

    function acceptDrag(drag) {
        if (typeof drag.acceptProposedAction === "function") drag.acceptProposedAction();
        else if (typeof drag.accept === "function") drag.accept();
        drag.accepted = true;
    }

    function handleDrop(drop) {
        if (!root.main) return;
        const paths = [];
        if (drop.hasUrls && drop.urls) {
            for (let i = 0; i < drop.urls.length; i++) {
                const raw = String(drop.urls[i]);
                if (!raw.startsWith("file://")) continue;
                try {
                    paths.push(decodeURIComponent(raw.substring(7)));
                } catch (error) {
                    // Ignore malformed URLs.
                }
            }
        }
        if (paths.length === 0 && drop.hasText && drop.text) {
            for (const line of String(drop.text).split("\n")) {
                const trimmed = line.trim();
                if (trimmed.startsWith("/")) paths.push(trimmed);
            }
        }
        if (paths.length > 0) root.main.addFiles(paths);
    }

    function statusTitle() {
        if (!root.main || !root.main.allowed) return plugin.t("blocked_title", "Permission needed");
        if (root.failedProbe === "no_python") return plugin.t("error_no_python", "python3 is not installed");
        if (root.failedProbe !== "") return plugin.t("error_driver", "The converter could not be started");
        return plugin.t("loading_title", "Preparing converter");
    }

    function statusText() {
        if (!root.main || !root.main.allowed) {
            return plugin.t("blocked_text", "Allow this plugin to run programs in its settings to convert files");
        }
        if (root.failedProbe !== "") return plugin.t("probe_text", "Check the plugin log for details");
        return "";
    }

    onVisibleChanged: {
        introAnim.stop();
        introMain = 0;
        if (visible) introAnim.restart();
    }

    ParallelAnimation {
        id: introAnim

        NumberAnimation { target: root; property: "introMain"; to: 1; duration: 400; easing.type: Easing.OutExpo }
    }

    PluginCard {
        anchors.fill: parent
        radius: plugin.theme.borderRadius
        baseColor: plugin.theme.base
        opacity: root.introMain
        scale: 0.97 + 0.03 * root.introMain
        transform: Translate { y: plugin.s(10) * (1 - root.introMain) }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: plugin.s(16)
            spacing: plugin.s(12)

            RowLayout {
                Layout.fillWidth: true
                spacing: plugin.s(12)

                Rectangle {
                    Layout.preferredWidth: plugin.s(40)
                    Layout.preferredHeight: plugin.s(40)
                    radius: plugin.theme.borderRadius
                    color: plugin.theme.surface0

                    PluginIcon {
                        anchors.centerIn: parent
                        text: "󰈔"
                        font.pixelSize: plugin.s(21)
                        color: plugin.theme.mauve
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: plugin.s(2)

                    PluginText {
                        Layout.fillWidth: true
                        text: plugin.t("title", "Filee")
                        font.pixelSize: plugin.s(19)
                        font.weight: Font.Black
                        elide: Text.ElideRight
                    }

                    PluginText {
                        Layout.fillWidth: true
                        text: plugin.t("subtitle", "Offline file converter")
                        color: plugin.theme.subtext0
                        font.pixelSize: plugin.s(11)
                        elide: Text.ElideRight
                    }
                }

                PluginButton {
                                    cornerRadius: plugin.theme.borderRadius
                    visible: root.active && root.main !== null && root.main.files.length > 0
                    enabled: root.main !== null && !root.main.busy
                    text: plugin.t("clear", "Clear")
                    implicitHeight: Math.round(plugin.s(28))
                    horizontalPadding: Math.round(plugin.s(11))
                    textFontSize: Math.round(plugin.s(11))
                    onClicked: if (root.main) root.main.reset()
                }
            }

            Rectangle {
                visible: root.active && root.main !== null && root.main.notice !== ""
                Layout.fillWidth: true
                implicitHeight: noticeText.implicitHeight + plugin.s(16)
                radius: plugin.theme.borderRadius
                color: plugin.theme.surface0

                PluginText {
                    id: noticeText
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: plugin.s(12)
                    anchors.rightMargin: plugin.s(12)
                    text: root.main ? root.main.notice : ""
                    textFormat: Text.PlainText
                    color: plugin.theme.red
                    font.pixelSize: plugin.s(11)
                    wrapMode: Text.Wrap
                }
            }

            PluginCard {
                radius: plugin.theme.borderRadius
                visible: !root.active
                Layout.fillWidth: true
                Layout.fillHeight: true
                baseColor: plugin.theme.surface0

                ColumnLayout {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - plugin.s(40), plugin.s(330))
                    spacing: plugin.s(10)

                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.preferredWidth: plugin.s(64)
                        Layout.preferredHeight: plugin.s(64)
                        radius: plugin.theme.borderRadius

                        color: plugin.theme.surface1

                        PluginIcon {
                            anchors.centerIn: parent
                            text: root.blocked ? "󰌾" : (root.failedProbe !== "" ? "󰅚" : "󰔟")
                            font.pixelSize: plugin.s(30)
                            color: root.blocked || root.failedProbe !== "" ? plugin.theme.red : plugin.theme.mauve
                        }
                    }

                    PluginText {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        text: root.statusTitle()
                        font.pixelSize: plugin.s(15)
                        font.bold: true
                    }

                    PluginText {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        visible: text !== ""
                        text: root.statusText()
                        color: plugin.theme.subtext0
                        font.pixelSize: plugin.s(11)
                    }

                    PluginButton {
                                    cornerRadius: plugin.theme.borderRadius
                        Layout.alignment: Qt.AlignHCenter
                        visible: root.main !== null && root.main.allowed && root.failedProbe !== ""
                        text: plugin.t("retry", "Try again")
                        onClicked: if (root.main) root.main.probe()
                    }
                }
            }

            PluginCard {
                radius: plugin.theme.borderRadius
                visible: root.active && root.main !== null && root.main.files.length === 0
                Layout.fillWidth: true
                Layout.fillHeight: true
                baseColor: root.dragOver ? plugin.theme.surface1 : plugin.theme.surface0

                ColumnLayout {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - plugin.s(48), plugin.s(310))
                    spacing: plugin.s(12)

                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.preferredWidth: plugin.s(68)
                        Layout.preferredHeight: plugin.s(68)
                        radius: plugin.theme.borderRadius
                        color: plugin.theme.surface1

                        PluginIcon {
                            anchors.centerIn: parent
                            text: "󰈔"
                            font.pixelSize: plugin.s(32)
                            color: plugin.theme.mauve
                        }
                    }

                    PluginText {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        text: plugin.t("drop_title", "Drop files here")
                        font.pixelSize: plugin.s(16)
                        font.bold: true
                    }

                    PluginText {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        text: plugin.t("drop_text", "or choose files from your computer")
                        color: plugin.theme.subtext0
                        font.pixelSize: plugin.s(11)
                    }

                    PluginButton {
                                    cornerRadius: plugin.theme.borderRadius
                        Layout.alignment: Qt.AlignHCenter
                        text: plugin.t("choose", "Choose files")
                        icon: "󰉋"
                        accentColor: plugin.theme.mauve
                        textColor: plugin.theme.base
                        onClicked: root.pickFiles()
                    }

                    PluginText {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        visible: plugin.t("ring_tip", "") !== ""
                        text: plugin.t("ring_tip", "Select files and double-tap Ctrl to open the format ring")
                        color: plugin.theme.subtext0
                        font.pixelSize: plugin.s(10)
                    }
                }
            }

            PluginCard {
                radius: plugin.theme.borderRadius
                visible: root.active && root.main !== null && root.main.files.length > 0
                Layout.fillWidth: true
                implicitHeight: filesCol.implicitHeight + plugin.s(24)
                baseColor: root.dragOver ? plugin.theme.surface1 : plugin.theme.surface0

                ColumnLayout {
                    id: filesCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: plugin.s(12)
                    spacing: plugin.s(8)

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: plugin.s(8)

                        PluginText {
                            Layout.fillWidth: true
                            text: root.main.files.length === 1
                                ? plugin.t("one_file", "1 file")
                                : plugin.t("n_files", "{n} files").replace("{n}", root.main.files.length)
                            font.pixelSize: plugin.s(12)
                            font.bold: true
                            elide: Text.ElideRight
                        }

                        PluginButton {
                                    cornerRadius: plugin.theme.borderRadius
                            text: plugin.t("add_files", "Add files")
                            icon: "󰐙"
                            enabled: !root.main.busy
                            implicitHeight: Math.round(plugin.s(28))
                            horizontalPadding: Math.round(plugin.s(11))
                            textFontSize: Math.round(plugin.s(11))
                            onClicked: root.pickFiles()
                        }
                    }

                    ListView {
                        Layout.fillWidth: true
                        Layout.preferredHeight: Math.min(contentHeight, plugin.s(140))
                        clip: true
                        spacing: plugin.s(4)
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.main.files

                        delegate: Rectangle {
                            required property var modelData
                            required property int index

                            width: ListView.view.width
                            height: plugin.s(38)
                            radius: plugin.theme.borderRadius
                            color: plugin.theme.surface1

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: plugin.s(8)
                                anchors.rightMargin: plugin.s(6)
                                spacing: plugin.s(8)

                                Rectangle {
                                    Layout.preferredWidth: plugin.s(24)
                                    Layout.preferredHeight: plugin.s(24)
                                    radius: plugin.theme.borderRadius
                                    color: plugin.theme.surface0

                                    PluginIcon {
                                        anchors.centerIn: parent
                                        text: root.kindIcon(modelData.kind)
                                        font.pixelSize: plugin.s(13)
                                        color: plugin.theme.subtext0
                                    }
                                }

                                PluginText {
                                    Layout.fillWidth: true
                                    text: modelData.name
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    font.pixelSize: plugin.s(12)
                                }

                                PluginText {
                                    text: modelData.ext.toUpperCase()
                                    textFormat: Text.PlainText
                                    color: plugin.theme.subtext0
                                    font.pixelSize: plugin.s(10)
                                }

                                PluginIconButton {
                                    cornerRadius: plugin.theme.borderRadius
                                    icon: "󰅖"
                                    size: Math.round(plugin.s(24))
                                    iconFontSize: Math.round(plugin.s(11))
                                    accentColor: plugin.theme.surface0
                                    textColor: plugin.theme.subtext0
                                    enabled: !root.main.busy
                                    onClicked: root.main.removeFile(index)
                                }
                            }
                        }
                    }
                }
            }

            PluginCard {
                radius: plugin.theme.borderRadius
                visible: root.active && root.main !== null && root.main.files.length > 0
                Layout.fillWidth: true
                implicitHeight: formatsCol.implicitHeight + plugin.s(24)
                baseColor: plugin.theme.surface0

                ColumnLayout {
                    id: formatsCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: plugin.s(12)
                    spacing: plugin.s(10)

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: plugin.s(8)

                        PluginText {
                            Layout.fillWidth: true
                            text: plugin.t("convert_to", "Convert to")
                            font.pixelSize: plugin.s(12)
                            font.bold: true
                            elide: Text.ElideRight
                        }

                        PluginText {
                            visible: root.main.busy
                            text: root.busyLabel
                            color: plugin.theme.subtext0
                            font.pixelSize: plugin.s(11)
                        }
                    }

                    Flickable {
                        id: formatsFlick

                        visible: root.targets.length > 0
                        Layout.fillWidth: true
                        Layout.preferredHeight: Math.min(formatFlow.implicitHeight, plugin.s(150))
                        contentWidth: width
                        contentHeight: formatFlow.implicitHeight
                        clip: true
                        interactive: formatFlow.implicitHeight > plugin.s(150)
                        boundsBehavior: Flickable.StopAtBounds

                        Flow {
                            id: formatFlow

                            width: formatsFlick.width
                            spacing: plugin.s(8)

                            Repeater {
                                model: root.targets

                                delegate: PluginButton {
                                    cornerRadius: plugin.theme.borderRadius
                                    required property string modelData
                                    text: modelData.toUpperCase()
                                    enabled: !root.main.busy
                                    opacity: root.main.busy ? 0.55 : 1.0
                                    implicitHeight: Math.round(plugin.s(30))
                                    horizontalPadding: Math.round(plugin.s(12))
                                    textFontSize: Math.round(plugin.s(11))
                                    onClicked: root.main.convert(modelData)
                                }
                            }
                        }
                    }

                    PluginText {
                        Layout.fillWidth: true
                        visible: root.targets.length === 0
                        text: root.targetNotice
                        color: plugin.theme.subtext0
                        font.pixelSize: plugin.s(11)
                        wrapMode: Text.Wrap
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: plugin.s(5)
                        visible: root.main.busy
                        radius: height / 2
                        color: plugin.theme.surface1

                        Rectangle {
                            width: parent.width * root.progress
                            height: parent.height
                            radius: parent.radius
                            color: plugin.theme.mauve
                            Behavior on width { NumberAnimation { duration: 180 } }
                        }
                    }
                }
            }

            PluginCard {
                radius: plugin.theme.borderRadius
                visible: root.main !== null && root.main.jobs.length > 0
                Layout.fillWidth: true
                Layout.fillHeight: true
                baseColor: plugin.theme.surface0

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: plugin.s(12)
                    spacing: plugin.s(8)

                    PluginText {
                        Layout.fillWidth: true
                        text: plugin.t("results", "Results")
                        font.pixelSize: plugin.s(12)
                        font.bold: true
                        elide: Text.ElideRight
                    }

                    ListView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: plugin.s(6)
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.main.jobs

                        delegate: Rectangle {
                            required property var modelData
                            required property int index

                            width: ListView.view.width
                            height: Math.max(plugin.s(52), jobRow.implicitHeight + plugin.s(14))
                            radius: plugin.theme.borderRadius
                            color: plugin.theme.surface1

                            RowLayout {
                                id: jobRow
                                anchors.fill: parent
                                anchors.leftMargin: plugin.s(8)
                                anchors.rightMargin: plugin.s(8)
                                spacing: plugin.s(8)

                                Rectangle {
                                    Layout.preferredWidth: plugin.s(28)
                                    Layout.preferredHeight: plugin.s(28)
                                    radius: plugin.theme.borderRadius
                                    color: plugin.theme.surface0

                                    PluginIcon {
                                        anchors.centerIn: parent
                                        text: modelData.status === "done"
                                            ? "󰄬"
                                            : (modelData.status === "error"
                                                ? "󰅚"
                                                : (modelData.status === "running" ? "󰑮" : "󰄱"))
                                        font.pixelSize: plugin.s(14)
                                        color: modelData.status === "done"
                                            ? plugin.theme.green
                                            : (modelData.status === "error" ? plugin.theme.red : plugin.theme.subtext0)
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: plugin.s(1)

                                    PluginText {
                                        Layout.fillWidth: true
                                        text: modelData.name + " → " + modelData.target.toUpperCase()
                                        textFormat: Text.PlainText
                                        elide: Text.ElideRight
                                        font.pixelSize: plugin.s(12)
                                    }

                                    PluginText {
                                        Layout.fillWidth: true
                                        text: {
                                            if (modelData.status === "done") {
                                                if (modelData.outputs.length === 1) return root.baseName(modelData.outputs[0]);
                                                return plugin.t("outputs_count", "{n} files").replace("{n}", modelData.outputs.length);
                                            }
                                            if (modelData.status === "error") return root.main ? root.main.errorText(modelData) : "";
                                            if (modelData.status === "running") return plugin.t("working", "Converting…");
                                            return plugin.t("waiting", "Waiting");
                                        }
                                        textFormat: Text.PlainText
                                        color: modelData.status === "error" ? plugin.theme.red : plugin.theme.subtext0
                                        font.pixelSize: plugin.s(10)
                                        elide: Text.ElideRight
                                    }
                                }

                                PluginButton {
                                    cornerRadius: plugin.theme.borderRadius
                                    visible: modelData.status === "done" && modelData.outputs.length > 0
                                    text: modelData.outputs.length > 1
                                        ? plugin.t("folder", "Folder")
                                        : plugin.t("open", "Open")
                                    implicitHeight: Math.round(plugin.s(26))
                                    horizontalPadding: Math.round(plugin.s(10))
                                    textFontSize: Math.round(plugin.s(11))
                                    onClicked: {
                                        if (modelData.outputs.length > 1) root.main.openFolder(modelData.outputs[0]);
                                        else root.main.openOutput(modelData.outputs[0]);
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        DropArea {
            anchors.fill: parent
            z: 100

            onEntered: function(drag) {
                root.dragOver = drag.hasUrls || drag.hasText;
                if (drag.hasUrls) root.acceptDrag(drag);
            }

            onExited: root.dragOver = false

            onDropped: function(drop) {
                root.dragOver = false;
                root.handleDrop(drop);
                if (typeof drop.accept === "function") drop.accept(Qt.CopyAction);
                else if (typeof drop.acceptProposedAction === "function") drop.acceptProposedAction();
            }
        }
    }
}
