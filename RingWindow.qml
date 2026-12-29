import QtQuick
import Quickshell
import qs.sdk

PluginWindow {
    id: root

    mask: Region {
        item: inputArea
    }

    readonly property var main: plugin ? plugin.main : null
    readonly property var allTargets: main ? main.ringTargets : []
    readonly property int groupSize: 7
    readonly property int groupCount: allTargets.length > 0
        ? Math.ceil(allTargets.length / groupSize) : 1
    readonly property var groups: {
        const result = [];
        for (let i = 0; i < allTargets.length; i += groupSize) {
            result.push(allTargets.slice(i, i + groupSize));
        }
        return result.length > 0 ? result : [[]];
    }
    readonly property bool layered: allTargets.length > groupSize
    readonly property string notice: main ? main.ringNotice : ""

    property int selectedGroup: -1
    property real expand: 0
    property bool closing: false
    property int hoverKind: 0
    property int hoverIndex: -1

    readonly property var activeTargets: selectedGroup >= 0 && selectedGroup < groups.length
        ? groups[selectedGroup] : allTargets
    readonly property real stage: selectedGroup >= 0 ? expand : 0
    readonly property real collapsedMid: plugin.s(134)
    readonly property real expandedGroupMid: plugin.s(100)
    readonly property real expandedFormatMid: plugin.s(184)
    readonly property real singleBand: {
        const n = Math.max(1, allTargets.length);
        return Math.min(plugin.s(96), collapsedMid * (Math.PI * 2 / n) * 0.72);
    }
    readonly property real groupRingMid: collapsedMid + (expandedGroupMid - collapsedMid) * stage
    readonly property real groupBand: {
        const n = Math.max(1, groupCount);
        const step = Math.PI * 2 / n;
        const maxBand = plugin.s(96) + (plugin.s(46) - plugin.s(96)) * stage;
        return Math.min(maxBand, groupRingMid * step * 0.72);
    }
    readonly property real formatRingMid: expandedGroupMid + (expandedFormatMid - expandedGroupMid) * stage
    readonly property real formatBand: {
        const n = Math.max(1, activeTargets.length);
        const step = Math.PI * 2 / n;
        return Math.min(plugin.s(64), formatRingMid * step * 0.72);
    }
    readonly property real centerRadius: layered
        ? groupRingMid - groupBand / 2 - plugin.s(14)
        : collapsedMid - singleBand / 2 - plugin.s(14)
    readonly property string themeSignature: [
        plugin.theme.base, plugin.theme.mantle, plugin.theme.crust,
        plugin.theme.surface0, plugin.theme.surface1, plugin.theme.surface2,
        plugin.theme.overlay0, plugin.theme.text, plugin.theme.subtext0,
        plugin.theme.mauve, plugin.theme.peach, plugin.theme.blue,
        plugin.theme.primary, plugin.theme.glassActive
    ].join("|")

    layer: "overlay"
    exclusiveZone: -1
    anchors {
        top: true
        bottom: true
        left: true
        right: true
    }

    function parsePaths(urls, text) {
        const paths = [];
        if (urls && urls.length > 0) {
            for (let i = 0; i < urls.length; i++) {
                const raw = String(urls[i]);
                if (!raw.startsWith("file://")) continue;
                try {
                    paths.push(decodeURIComponent(raw.substring(7)));
                } catch (error) {
                    // Ignore malformed URLs.
                }
            }
        }
        if (paths.length === 0 && text) {
            for (const line of String(text).split("\n")) {
                const trimmed = line.trim();
                if (trimmed.startsWith("/")) paths.push(trimmed);
            }
        }
        return paths;
    }

    function acceptDrag(drag) {
        if (typeof drag.acceptProposedAction === "function") drag.acceptProposedAction();
        else if (typeof drag.accept === "function") drag.accept();
        drag.accepted = true;
    }

    function updateDrag(drag) {
        const paths = parsePaths(drag.urls, drag.text);
        if (paths.length > 0 && root.main) root.main.setRingPaths(paths);
    }

    function groupLabel(index) {
        return plugin.t("group_label", "Group {n}").replace("{n}", index + 1);
    }

    function groupPreview(index) {
        const list = root.groups[index] || [];
        const take = root.groupCount > 4 ? 2 : 3;
        const shown = list.slice(0, take).map(item => item.toUpperCase()).join(" · ");
        return list.length > take ? shown + " +" + (list.length - take) : shown;
    }

    function chooseGroup(index) {
        if (index < 0 || index >= root.groupCount) return;
        if (root.selectedGroup === index && root.expand > 0.5) {
            root.collapse();
            return;
        }
        root.closing = false;
        root.selectedGroup = index;
        root.expand = 0;
        root.hoverKind = 0;
        root.hoverIndex = -1;
        expandAnim.to = 1;
        expandAnim.restart();
        ringCanvas.requestPaint();
    }

    function collapse() {
        if (root.selectedGroup < 0) return;
        root.closing = true;
        expandAnim.to = 0;
        expandAnim.restart();
    }

    function hitTest(x, y) {
        const cx = root.width / 2;
        const cy = root.height / 2;
        const dx = x - cx;
        const dy = y - cy;
        const dist = Math.sqrt(dx * dx + dy * dy);
        if (allTargets.length === 0 || dist <= root.centerRadius) {
            return { "kind": 0, "index": -1 };
        }
        let angle = Math.atan2(dy, dx) + Math.PI / 2;
        if (angle < 0) angle += Math.PI * 2;

        if (!root.layered) {
            const n = Math.max(1, allTargets.length);
            const step = Math.PI * 2 / n;
            const inner = root.collapsedMid - root.singleBand / 2;
            const outer = root.collapsedMid + root.singleBand / 2;
            if (dist < inner || dist > outer) return { "kind": 0, "index": -1 };
            return {
                "kind": 2,
                "index": n === 1 ? 0 : Math.floor(angle / step) % n
            };
        }

        if (root.selectedGroup >= 0 && root.expand > 0.35) {
            const n = Math.max(1, root.activeTargets.length);
            const step = Math.PI * 2 / n;
            const inner = root.formatRingMid - root.formatBand / 2;
            const outer = root.formatRingMid + root.formatBand / 2;
            if (root.expand > 0.65 && dist >= inner && dist <= outer) {
                return {
                    "kind": 2,
                    "index": n === 1 ? 0 : Math.floor(angle / step) % n
                };
            }
        }

        const groupStep = Math.PI * 2 / root.groupCount;
        const groupInner = root.groupRingMid - root.groupBand / 2;
        const groupOuter = root.groupRingMid + root.groupBand / 2;
        if (dist >= groupInner && dist <= groupOuter) {
            return {
                "kind": 1,
                "index": Math.floor(angle / groupStep) % root.groupCount
            };
        }
        return { "kind": 0, "index": -1 };
    }

    function updateHover(x, y) {
        const hit = root.hitTest(x, y);
        if (hit.kind !== root.hoverKind || hit.index !== root.hoverIndex) {
            root.hoverKind = hit.kind;
            root.hoverIndex = hit.index;
        }
    }

    function formatMidAngle(index) {
        const n = Math.max(1, allTargets.length);
        return -Math.PI / 2 + (index + 0.5) * (Math.PI * 2 / n);
    }

    function wrappedFormatAngle(index) {
        const n = Math.max(1, root.activeTargets.length);
        return -Math.PI / 2 + (index + 0.5) * (Math.PI * 2 / n);
    }

    function formatDisplayAngle(index) {
        if (!root.layered) return root.formatMidAngle(index);
        const groupStep = Math.PI * 2 / root.groupCount;
        const origin = -Math.PI / 2 + (Math.max(0, root.selectedGroup) + 0.5) * groupStep;
        return origin + (root.wrappedFormatAngle(index) - origin) * root.expand;
    }

    function displayLabelAngle(angle) {
        let degrees = angle * 180 / Math.PI;
        if (degrees > 90) degrees -= 180;
        if (degrees < -90) degrees += 180;
        return degrees;
    }

    readonly property string centerTitle: {
        if (allTargets.length === 0) return "";
        if (!layered) {
            if (hoverKind === 2 && hoverIndex >= 0 && hoverIndex < allTargets.length) {
                return allTargets[hoverIndex].toUpperCase();
            }
        } else {
            if (hoverKind === 2 && selectedGroup >= 0 && hoverIndex >= 0 && hoverIndex < activeTargets.length) {
                return activeTargets[hoverIndex].toUpperCase();
            }
            if (hoverKind === 1 && hoverIndex >= 0 && hoverIndex < groupCount) {
                return groupLabel(hoverIndex);
            }
            if (selectedGroup >= 0 && selectedGroup < groupCount) {
                return groupLabel(selectedGroup);
            }
        }
        const count = main ? main.ringPaths.length : 0;
        if (count === 0) return "";
        return count === 1
            ? plugin.t("one_file", "1 file")
            : plugin.t("n_files", "{n} files").replace("{n}", count);
    }

    readonly property string centerSubtitle: {
        if (notice !== "") return notice;
        if (allTargets.length === 0) return "";
        if (!layered) {
            if (hoverKind === 2 && hoverIndex >= 0) return plugin.t("click_to_convert", "Click to convert");
            return plugin.t("pick_format", "Pick a format");
        }
        if (hoverKind === 2) return plugin.t("click_to_convert", "Click to convert");
        if (hoverKind === 1) {
            if (selectedGroup >= 0 && hoverIndex === selectedGroup) {
                return plugin.t("collapse_hint", "Click again to go back to groups");
            }
            return plugin.t("group_hint", "Click to open this group");
        }
        if (selectedGroup >= 0) {
            return plugin.t("n_formats", "{n} formats").replace("{n}", activeTargets.length);
        }
        return plugin.t("pick_group", "Pick a group");
    }

    NumberAnimation {
        id: expandAnim
        target: root
        property: "expand"
        duration: 280
        easing.type: Easing.OutCubic
        onFinished: {
            if (root.closing && root.expand <= 0.001) {
                root.selectedGroup = -1;
                root.closing = false;
                root.hoverKind = 0;
                root.hoverIndex = -1;
                ringCanvas.requestPaint();
            }
        }
    }

    onAllTargetsChanged: {
        expandAnim.stop();
        selectedGroup = -1;
        expand = 0;
        closing = false;
        hoverKind = 0;
        hoverIndex = -1;
        ringCanvas.requestPaint();
    }
    onSelectedGroupChanged: ringCanvas.requestPaint()
    onExpandChanged: ringCanvas.requestPaint()
    onHoverKindChanged: ringCanvas.requestPaint()
    onHoverIndexChanged: ringCanvas.requestPaint()
    onThemeSignatureChanged: ringCanvas.requestPaint()
    onWidthChanged: ringCanvas.requestPaint()
    onHeightChanged: ringCanvas.requestPaint()

    Item {
        id: surface

        anchors.fill: parent

        Canvas {
            id: ringCanvas

            anchors.fill: parent
            onPaint: {
                const ctx = getContext("2d");
                ctx.clearRect(0, 0, width, height);
                const cx = width / 2;
                const cy = height / 2;

                function band(midRadius, thickness, midAngle, span, color) {
                    const inner = midRadius - thickness / 2;
                    const outer = midRadius + thickness / 2;
                    ctx.fillStyle = color;
                    if (span >= Math.PI * 2 - 0.0001) {
                        ctx.beginPath();
                        ctx.arc(cx, cy, outer, 0, Math.PI * 2);
                        ctx.arc(cx, cy, inner, Math.PI * 2, 0, true);
                        ctx.fill();
                        return;
                    }
                    const gap = plugin.s(4) / midRadius;
                    const a0 = midAngle - span / 2 + gap / 2;
                    const a1 = midAngle + span / 2 - gap / 2;
                    const corner = Math.min(plugin.s(6), thickness * 0.32, outer * (a1 - a0) * 0.25);
                    if (corner < 0.6) {
                        ctx.beginPath();
                        ctx.arc(cx, cy, outer, a0, a1);
                        ctx.arc(cx, cy, inner, a1, a0, true);
                        ctx.closePath();
                        ctx.fill();
                        return;
                    }
                    const ao = corner / outer;
                    const ai = corner / inner;
                    const px = (r, a) => cx + r * Math.cos(a);
                    const py = (r, a) => cy + r * Math.sin(a);
                    ctx.beginPath();
                    ctx.arc(cx, cy, outer, a0 + ao, a1 - ao);
                    ctx.quadraticCurveTo(px(outer, a1), py(outer, a1), px(outer - corner, a1), py(outer - corner, a1));
                    ctx.lineTo(px(inner + corner, a1), py(inner + corner, a1));
                    ctx.quadraticCurveTo(px(inner, a1), py(inner, a1), px(inner, a1 - ai), py(inner, a1 - ai));
                    ctx.arc(cx, cy, inner, a1 - ai, a0 + ai, true);
                    ctx.quadraticCurveTo(px(inner, a0), py(inner, a0), px(inner + corner, a0), py(inner + corner, a0));
                    ctx.lineTo(px(outer - corner, a0), py(outer - corner, a0));
                    ctx.quadraticCurveTo(px(outer, a0), py(outer, a0), px(outer, a0 + ao), py(outer, a0 + ao));
                    ctx.closePath();
                    ctx.fill();
                }

                if (!root.layered) {
                    const n = Math.max(1, root.allTargets.length);
                    const step = Math.PI * 2 / n;
                    for (let i = 0; i < n; i++) {
                        const angle = -Math.PI / 2 + (i + 0.5) * step;
                        const hot = root.hoverKind === 2 && root.hoverIndex === i;
                        band(root.collapsedMid, root.singleBand, angle, step,
                            hot ? plugin.theme.mauve : plugin.theme.surface0);
                    }
                } else {
                    const groupStep = Math.PI * 2 / root.groupCount;
                    for (let i = 0; i < root.groupCount; i++) {
                        const angle = -Math.PI / 2 + (i + 0.5) * groupStep;
                        const selected = root.selectedGroup === i;
                        const hot = root.hoverKind === 1 && root.hoverIndex === i;
                        let color = plugin.theme.surface0;
                        if (selected) color = plugin.theme.mauve;
                        else if (hot) color = root.selectedGroup >= 0 ? plugin.theme.peach : plugin.theme.mauve;
                        band(root.groupRingMid, root.groupBand, angle, groupStep, color);
                    }
                    if (root.selectedGroup >= 0 && root.expand > 0.001) {
                        const n = Math.max(1, root.activeTargets.length);
                        const step = Math.PI * 2 / n;
                        const origin = -Math.PI / 2 + (root.selectedGroup + 0.5) * groupStep;
                        ctx.save();
                        ctx.globalAlpha = Math.min(1, root.expand);
                        for (let i = 0; i < n; i++) {
                            const finalAngle = -Math.PI / 2 + (i + 0.5) * step;
                            const angle = origin + (finalAngle - origin) * root.expand;
                            const hot = root.hoverKind === 2 && root.hoverIndex === i;
                            const thickness = root.formatBand * (0.5 + 0.5 * root.expand);
                            band(root.formatRingMid, thickness, angle, step,
                                hot ? plugin.theme.mauve : plugin.theme.surface1);
                        }
                        ctx.restore();
                    }
                }

                ctx.beginPath();
                ctx.arc(cx, cy, root.centerRadius, 0, Math.PI * 2);
                ctx.fillStyle = plugin.theme.base;
                ctx.fill();
            }
        }

        Repeater {
            model: root.layered ? [] : root.allTargets

            delegate: PluginText {
                required property string modelData
                required property int index

                readonly property real angle: root.formatMidAngle(index)
                readonly property bool hot: root.hoverKind === 2 && root.hoverIndex === index
                readonly property int labelSize: root.allTargets.length <= 12
                    ? Math.round(plugin.s(11))
                    : (root.allTargets.length <= 24 ? Math.round(plugin.s(9)) : Math.max(7, Math.round(plugin.s(8))))

                visible: root.allTargets.length > 0
                width: implicitWidth
                height: implicitHeight
                x: root.width / 2 + root.collapsedMid * Math.cos(angle) - width / 2
                y: root.height / 2 + root.collapsedMid * Math.sin(angle) - height / 2
                transformOrigin: Item.Center
                rotation: root.displayLabelAngle(angle)
                text: modelData.toUpperCase()
                textFormat: Text.PlainText
                font.pixelSize: labelSize
                font.bold: true
                color: hot ? plugin.theme.base : plugin.theme.text
            }
        }

        Repeater {
            model: root.layered ? root.groups : []

            delegate: Item {
                id: groupItem

                required property var modelData
                required property int index

                readonly property real angle: -Math.PI / 2 + (index + 0.5) * (Math.PI * 2 / root.groupCount)
                readonly property bool selected: root.selectedGroup === index
                readonly property bool hot: root.hoverKind === 1 && root.hoverIndex === index
                readonly property bool active: selected || hot

                width: root.selectedGroup >= 0 ? plugin.s(70) : plugin.s(104)
                height: labelColumn.implicitHeight
                x: root.width / 2 + root.groupRingMid * Math.cos(angle) - width / 2
                y: root.height / 2 + root.groupRingMid * Math.sin(angle) - height / 2

                Column {
                    id: labelColumn

                    width: parent.width
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: plugin.s(1)

                    PluginText {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: root.groupLabel(groupItem.index)
                        textFormat: Text.PlainText
                        font.pixelSize: root.selectedGroup >= 0 ? plugin.s(12) : plugin.s(14)
                        font.bold: true
                        color: parent.parent.active ? plugin.theme.base : plugin.theme.text
                    }

                    PluginText {
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        visible: root.expand < 0.2
                        opacity: 1 - root.expand / 0.2
                        text: root.groupPreview(groupItem.index)
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        font.pixelSize: root.groupCount > 4 ? plugin.s(8) : plugin.s(9)
                        color: parent.parent.active ? plugin.theme.base : plugin.theme.subtext0
                    }
                }
            }
        }

        Repeater {
            model: root.layered && root.selectedGroup >= 0 ? root.activeTargets : []

            delegate: PluginText {
                required property string modelData
                required property int index

                readonly property real angle: root.formatDisplayAngle(index)
                readonly property bool hot: root.hoverKind === 2 && root.hoverIndex === index
                readonly property int count: Math.max(1, root.activeTargets.length)
                readonly property int labelSize: count <= 7
                    ? Math.round(plugin.s(11))
                    : (count <= 14 ? Math.round(plugin.s(9)) : Math.max(7, Math.round(plugin.s(8))))

                visible: root.expand > 0.25
                opacity: Math.max(0, Math.min(1, (root.expand - 0.25) / 0.45))
                width: implicitWidth
                height: implicitHeight
                x: root.width / 2 + root.formatRingMid * Math.cos(angle) - width / 2
                y: root.height / 2 + root.formatRingMid * Math.sin(angle) - height / 2
                transformOrigin: Item.Center
                rotation: root.displayLabelAngle(angle)
                text: modelData.toUpperCase()
                textFormat: Text.PlainText
                font.pixelSize: labelSize
                font.bold: true
                color: hot ? plugin.theme.base : plugin.theme.text
            }
        }

        Column {
            anchors.centerIn: parent
            width: root.centerRadius * 1.7
            spacing: plugin.s(2)
            visible: root.centerTitle !== "" || root.centerSubtitle !== ""

            PluginText {
                anchors.horizontalCenter: parent.horizontalCenter
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                visible: root.centerTitle !== ""
                text: root.centerTitle
                font.pixelSize: plugin.s(14)
                font.bold: true
                color: root.hoverKind !== 0 ? plugin.theme.mauve : plugin.theme.text
            }

            PluginText {
                anchors.horizontalCenter: parent.horizontalCenter
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                visible: root.centerSubtitle !== ""
                text: root.centerSubtitle
                font.pixelSize: plugin.s(10)
                color: plugin.theme.subtext0
            }
        }

        MouseArea {
            id: inputArea
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            cursorShape: root.hoverKind !== 0 ? Qt.PointingHandCursor : Qt.ArrowCursor

            onPositionChanged: function(mouse) {
                root.updateHover(mouse.x, mouse.y);
            }

            onExited: {
                root.hoverKind = 0;
                root.hoverIndex = -1;
            }

            onWheel: function(wheel) {
                if (!root.layered || root.selectedGroup < 0 || root.closing) return;
                const direction = wheel.angleDelta.y > 0 ? -1 : 1;
                root.chooseGroup((root.selectedGroup + direction + root.groupCount) % root.groupCount);
            }

            onClicked: function(mouse) {
                root.updateHover(mouse.x, mouse.y);
                const hit = root.hitTest(mouse.x, mouse.y);
                if (mouse.button === Qt.RightButton) {
                    if (root.layered && root.selectedGroup >= 0) root.collapse();
                    else plugin.windows.close("ring");
                    return;
                }
                if (hit.kind === 1) {
                    root.chooseGroup(hit.index);
                    return;
                }
                if (hit.kind === 2 && hit.index >= 0 && hit.index < root.activeTargets.length
                        && root.main && root.main.ringPaths.length > 0) {
                    root.main.convertRing(root.main.ringPaths.map(entry => entry.path), root.activeTargets[hit.index]);
                    plugin.windows.close("ring");
                    return;
                }
                if (root.layered && root.selectedGroup >= 0) root.collapse();
                else plugin.windows.close("ring");
            }
        }

        DropArea {
            anchors.fill: parent

            onEntered: function(drag) {
                root.updateDrag(drag);
                root.updateHover(drag.x, drag.y);
                root.acceptDrag(drag);
            }

            onPositionChanged: function(drag) {
                root.updateDrag(drag);
                root.updateHover(drag.x, drag.y);
            }

            onExited: {
                root.hoverKind = 0;
                root.hoverIndex = -1;
            }

            onDropped: function(drop) {
                root.updateDrag(drop);
                root.updateHover(drop.x, drop.y);
                const paths = root.parsePaths(drop.urls, drop.text);
                const hit = root.hitTest(drop.x, drop.y);
                if (hit.kind === 1) root.chooseGroup(hit.index);
                else if (hit.kind === 2 && hit.index >= 0 && hit.index < root.activeTargets.length
                        && paths.length > 0 && root.main) {
                    root.main.convertRing(paths, root.activeTargets[hit.index]);
                    plugin.windows.close("ring");
                }
                if (typeof drop.acceptProposedAction === "function") drop.acceptProposedAction();
                else if (typeof drop.accept === "function") drop.accept();
                drop.accepted = true;
            }
        }
    }
}
