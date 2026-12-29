import QtQuick
import qs.sdk

BarFace {
    id: root

    readonly property var main: plugin ? plugin.main : null
    readonly property bool busy: main !== null && main.busy

    tooltip: plugin.t("tooltip", "Convert files")

    onClicked: root.togglePopup("filee")

    Rectangle {
        width: root.s(26)
        height: root.s(26)
        radius: root.s(8)
        color: root.busy ? plugin.theme.mauve : plugin.theme.surface0

        PluginIcon {
            anchors.centerIn: parent
            text: "󰈔"
            font.pixelSize: root.s(15)
            color: root.busy ? plugin.theme.base : plugin.theme.text
        }
    }
}
