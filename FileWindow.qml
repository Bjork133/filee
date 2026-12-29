import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.reusables
import qs.sdk

PluginWindow {
    id: root

    readonly property var main: plugin ? plugin.main : null

    screen: root.main ? root.main.pickerScreen : null
    layer: "overlay"
    exclusiveZone: -1
    mask: Region {
        item: picker
    }
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
    anchors {
        top: true
        bottom: true
        left: true
        right: true
    }

    FilePicker {
        id: picker

        rootObj: root
        titleText: root.plugin.t("pick_title", "Choose a file to convert")
        doneButtonText: root.plugin.t("pick_done", "Add")
        onFileSelected: path => {
            if (root.main) root.main.addFiles([path]);
            root.plugin.popups.open("filee");
            root.close();
        }
        onClosed: root.close()
    }

    Component.onCompleted: picker.openWithOptionalPath("")
}
