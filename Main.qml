import QtQuick
import qs.sdk

PluginMain {
    id: root

    readonly property string script: plugin ? plugin.path + "/convert.py" : ""
    readonly property bool allowed: plugin !== null && plugin.permissions.has("exec")
    readonly property var errorFallbacks: ({
        "no_python": "python3 is not installed",
        "driver": "The converter could not be started",
        "blocked": "Allow this plugin to run programs in its settings",
        "missing_tool": "Install {tool} to convert",
        "unsupported": "Unsupported file type",
        "bad_target": "Unsupported format",
        "missing_file": "The file no longer exists",
        "unreadable": "The file cannot be read",
        "no_output": "The converter produced no file",
        "failed": "Conversion failed"
    })
    readonly property var extAliases: ({
        "jpeg": "jpg", "jpe": "jpg", "jfif": "jpg", "jif": "jpg", "insp": "jpg",
        "tif": "tiff",
        "heif": "heic", "hif": "heic",
        "j2k": "jp2", "jpf": "jp2", "jpx": "jp2",
        "htm": "html", "xhtml": "html",
        "aif": "aiff", "aifc": "aiff",
        "oga": "ogg",
        "qt": "mov", "quicktime": "mov",
        "mpg4": "mp4", "mpeg": "mpg", "mpe": "mpg",
        "3gpp": "3gp",
        "264": "h264", "265": "h265", "hevc": "h265"
    })

    property bool ready: false
    property bool probing: false
    property string probeError: ""
    property var catalog: ({ "kinds": {}, "targets": {}, "targetsByExt": {}, "engines": {}, "labels": {} })

    property var ringPaths: []
    property var ringTargets: []
    property string ringNotice: ""
    property string ringSignature: ""

    property var jobs: []
    property var queue: []
    property int nextJob: 0
    property bool busy: false
    property int jobSerial: 0
    property int batchSerial: 0
    property int probeSerial: 0
    property int selectionSerial: 0

    property bool hyprHookInstalled: false
    property bool hyprHookPending: false
    property bool hyprHookReinstall: false
    property int hyprHookSerial: 0

    readonly property var savedSettings: plugin ? plugin.settings : ({})
    readonly property bool doubleTapEnabled: {
        root.savedSettings;
        return plugin ? plugin.setting("double_tap", true) === true : true;
    }
    readonly property bool superAltCEnabled: {
        root.savedSettings;
        return plugin ? plugin.setting("super_alt_c", false) === true : false;
    }

    function own(map, key) {
        return map !== null && map !== undefined && Object.prototype.hasOwnProperty.call(map, key);
    }

    function fallbackFor(code) {
        return root.own(root.errorFallbacks, code) ? root.errorFallbacks[code] : root.errorFallbacks.failed;
    }

    function probe() {
        if (!root.allowed || root.probing) return;
        root.probing = true;
        root.probeError = "";
        root.refreshRingTargets();
        const serial = ++root.probeSerial;
        const started = plugin.exec(["python3", "-I", root.script, "catalog"], (code, out, err) => {
            if (serial !== root.probeSerial || !root.allowed) return;
            if (code !== 0) {
                root.probing = false;
                root.ready = false;
                root.probeError = code === -1 ? "no_python" : "driver";
                if (err) plugin.log.warn("catalog: " + String(err).trim());
                root.refreshRingTargets();
                return;
            }
            try {
                const data = JSON.parse(out);
                if (!data || typeof data !== "object" || !data.kinds || !data.targets) {
                    throw new Error("bad catalog");
                }
                root.catalog = data;
                root.ready = true;
                root.probeError = "";
            } catch (error) {
                root.ready = false;
                root.probeError = "driver";
                plugin.log.warn("catalog parse: " + error);
            }
            root.probing = false;
            root.refreshRingTargets();
        });
        if (started === false && serial === root.probeSerial) {
            root.probing = false;
            root.probeError = "blocked";
            root.refreshRingTargets();
        }
    }

    function extensionOf(name) {
        const lower = String(name).toLowerCase();
        for (const pair of [[".tar.gz", "tgz"], [".tar.bz2", "tbz2"], [".tar.xz", "txz"], [".tar.zst", "tzst"]]) {
            if (lower.endsWith(pair[0])) return pair[1];
        }
        const dot = lower.lastIndexOf(".");
        return dot > 0 ? lower.slice(dot + 1) : "";
    }

    function canonicalExt(ext) {
        return root.own(root.extAliases, ext) ? root.extAliases[ext] : ext;
    }

    function parseEntries(paths) {
        const entries = [];
        const seen = Object.create(null);
        let rejected = 0;
        for (const raw of paths) {
            if (raw === "") continue;
            if (typeof raw !== "string" || raw.charAt(0) !== "/") {
                rejected++;
                continue;
            }
            if (seen[raw]) continue;
            seen[raw] = true;
            const name = raw.substring(raw.lastIndexOf("/") + 1);
            const ext = root.extensionOf(name);
            const kind = root.own(root.catalog.kinds, ext) ? root.catalog.kinds[ext] : "text";
            entries.push({ "path": raw, "name": name, "ext": ext, "kind": kind });
        }
        return { "entries": entries, "rejected": rejected };
    }

    function computeTargets(entries) {
        if (!root.ready || entries.length === 0) return { "targets": [], "notice": "" };
        const kinds = [];
        for (const file of entries) {
            if (kinds.indexOf(file.kind) < 0) kinds.push(file.kind);
        }
        let common = null;
        for (const file of entries) {
            const list = root.own(root.catalog.targetsByExt, file.ext)
                ? root.catalog.targetsByExt[file.ext]
                : (root.own(root.catalog.targets, file.kind) ? root.catalog.targets[file.kind] : []);
            const ids = [];
            for (const entry of list) {
                if (!entry || typeof entry.to !== "string") continue;
                if (!root.catalog.engines || !root.own(root.catalog.engines, entry.engine)
                        || !root.catalog.engines[entry.engine]) continue;
                if (ids.indexOf(entry.to) < 0) ids.push(entry.to);
            }
            common = common === null ? ids : common.filter(id => ids.indexOf(id) >= 0);
        }
        const targets = (common || []).filter(
            to => !entries.every(file => root.canonicalExt(file.ext) === root.canonicalExt(to))
        );
        if (targets.length > 0) return { "targets": targets, "notice": "" };
        if (kinds.length > 1) {
            return { "targets": [], "notice": plugin.t("mixed_kinds", "Select files of the same type to convert together") };
        }
        const missing = [];
        const list = root.own(root.catalog.targets, kinds[0]) ? root.catalog.targets[kinds[0]] : [];
        for (const entry of list) {
            if (root.catalog.engines && root.own(root.catalog.engines, entry.engine)
                    && root.catalog.engines[entry.engine]) continue;
            const label = root.own(root.catalog.labels, entry.engine) ? root.catalog.labels[entry.engine] : entry.engine;
            if (missing.indexOf(label) < 0) missing.push(label);
        }
        return {
            "targets": [],
            "notice": missing.length > 0
                ? plugin.t("need_engine", "Install {engine} to convert these files").replace("{engine}", missing.join(", "))
                : plugin.t("no_targets", "No format this file can be converted to")
        };
    }

    function probeErrorText() {
        const code = root.probeError || "driver";
        return plugin.t("error_" + code, root.fallbackFor(code));
    }

    function refreshRingTargets() {
        if (root.ringPaths.length === 0) {
            root.ringTargets = [];
            root.ringNotice = "";
            return;
        }
        if (!root.allowed) {
            root.ringTargets = [];
            root.ringNotice = plugin.t("error_blocked", root.errorFallbacks.blocked);
            return;
        }
        if (!root.ready) {
            root.ringTargets = [];
            root.ringNotice = root.probing
                ? plugin.t("loading_title", "Preparing converter")
                : root.probeErrorText();
            return;
        }
        const result = root.computeTargets(root.ringPaths);
        root.ringTargets = result.targets;
        root.ringNotice = result.notice;
    }

    function parseFileUris(text) {
        const paths = [];
        for (const line of String(text || "").split("\n")) {
            const trimmed = line.trim();
            if (trimmed === "" || trimmed.charAt(0) === "#") continue;
            let path = "";
            if (trimmed.startsWith("file://")) {
                try {
                    path = decodeURIComponent(trimmed.substring(7));
                } catch (error) {
                    continue;
                }
            } else if (trimmed.startsWith("/")) {
                path = trimmed;
            }
            if (path !== "" && path.charAt(0) === "/" && paths.indexOf(path) < 0) paths.push(path);
        }
        return paths;
    }

    function ringFromSelection() {
        if (!plugin) return false;
        if (!root.allowed) {
            plugin.notify(plugin.t("title", "Filee"), plugin.t("error_blocked", root.errorFallbacks.blocked));
            return false;
        }
        if (!plugin.permissions.has("clipboard")) {
            plugin.notify(plugin.t("title", "Filee"), plugin.t("error_clipboard", "Allow this plugin to read the clipboard in its settings"));
            return false;
        }
        const serial = ++root.selectionSerial;
        const types = ["text/uri-list", "x-special/gnome-copied-files", "text/plain"];
        const read = (index) => {
            if (serial !== root.selectionSerial) return;
            if (!root.allowed || !plugin.permissions.has("clipboard")) return;
            if (index >= types.length) {
                plugin.notify(plugin.t("title", "Filee"), plugin.t("error_no_selection", "Select files in a file manager first"));
                return;
            }
            const started = plugin.exec(["wl-paste", "--no-newline", "--type", types[index]], (code, out) => {
                if (serial !== root.selectionSerial) return;
                if (!root.allowed || !plugin.permissions.has("clipboard")) return;
                if (code === -1) {
                    plugin.notify(
                        plugin.t("title", "Filee"),
                        plugin.t("error_missing_tool", root.errorFallbacks.missing_tool).replace("{tool}", "wl-clipboard")
                    );
                    return;
                }
                const paths = code === 0 ? root.parseFileUris(out) : [];
                if (paths.length > 0) {
                    root.setRingPaths(paths);
                    if (!root.ready && !root.probing) root.probe();
                    plugin.windows.open("ring");
                } else {
                    read(index + 1);
                }
            });
            if (started === false && serial === root.selectionSerial
                    && root.allowed && plugin.permissions.has("clipboard")) {
                plugin.notify(plugin.t("title", "Filee"), plugin.t("error_driver", root.errorFallbacks.driver));
            }
        };
        read(0);
        return true;
    }

    function setRingPaths(paths) {
        const parsed = root.parseEntries(Array.isArray(paths) ? paths : []);
        if (parsed.entries.length === 0) {
            root.ringSignature = "";
            root.ringPaths = [];
            root.ringTargets = [];
            root.ringNotice = parsed.rejected > 0 ? plugin.t("unsupported", "Unsupported file type") : "";
            return false;
        }
        const signature = parsed.entries.map(entry => entry.path).join("\n");
        if (signature !== root.ringSignature) {
            root.ringSignature = signature;
            root.ringPaths = parsed.entries;
        }
        root.refreshRingTargets();
        return true;
    }

    function updateJob(index, patch) {
        root.jobs = root.jobs.map((job, i) => i === index ? Object.assign({}, job, patch) : job);
    }

    function startConversion(entries, target) {
        if (!root.allowed || !root.ready || root.busy || entries.length === 0) return false;
        const calc = root.computeTargets(entries);
        if (calc.targets.indexOf(target) < 0) return false;
        const serial = ++root.batchSerial;
        root.jobSerial++;
        const stamp = root.jobSerial;
        root.jobs = entries.map((file, i) => ({
            "id": stamp + "-" + i,
            "path": file.path,
            "name": file.name,
            "target": target,
            "status": "waiting",
            "error": "",
            "tool": "",
            "detail": "",
            "outputs": []
        }));
        root.queue = root.jobs.slice();
        root.nextJob = 0;
        root.busy = true;
        root.runNext(serial);
        return true;
    }

    function convertRing(paths, target) {
        const parsed = root.parseEntries(Array.isArray(paths) ? paths : []);
        if (parsed.entries.length === 0) return false;
        return root.startConversion(parsed.entries, target);
    }

    function runNext(serial) {
        if (!root.busy || serial !== root.batchSerial) return;
        if (root.nextJob >= root.queue.length) {
            root.finishJobs(serial);
            return;
        }
        const index = root.nextJob;
        const job = root.queue[index];
        root.updateJob(index, { "status": "running" });
        const started = plugin.exec(["python3", "-I", root.script, "convert", job.path, job.target], (code, out, err) => {
            if (!root.busy || serial !== root.batchSerial) return;
            let result = null;
            try {
                result = JSON.parse((out || "").trim());
            } catch (error) {
                result = null;
            }
            if (result && result.ok === true && code === 0) {
                root.updateJob(index, {
                    "status": "done",
                    "outputs": Array.isArray(result.outputs) ? result.outputs : []
                });
            } else {
                const error = result && typeof result.error === "string"
                    ? result.error
                    : (code === -1 ? "no_python" : "failed");
                root.updateJob(index, {
                    "status": "error",
                    "error": error,
                    "tool": result && result.tool ? String(result.tool) : "",
                    "detail": result && result.detail ? String(result.detail) : ""
                });
                if (err) plugin.log.warn(job.name + ": " + String(err).trim());
                if (result && result.detail) plugin.log.warn(job.name + ": " + String(result.detail));
            }
            root.nextJob++;
            root.runNext(serial);
        });
        if (started === false) {
            if (!root.busy || serial !== root.batchSerial) return;
            root.updateJob(index, { "status": "error", "error": "blocked" });
            root.nextJob++;
            Qt.callLater(() => root.runNext(serial));
        }
    }

    function finishJobs(serial) {
        if (serial !== root.batchSerial) return;
        root.busy = false;
        root.queue = [];
        root.nextJob = 0;
        const done = root.jobs.filter(job => job.status === "done").length;
        const failed = root.jobs.length - done;
        if (done > 0) {
            let body = failed > 0
                ? plugin.t("done_mixed", "{done} converted, {failed} failed")
                    .replace("{done}", done).replace("{failed}", failed)
                : (done === 1
                    ? plugin.t("done_one", "1 file saved next to the source")
                    : plugin.t("done_many", "{n} files saved next to the sources").replace("{n}", done));
            const outputs = root.jobs.reduce((all, job) => all.concat(job.outputs || []), []);
            if (failed === 0 && outputs.length === 1) {
                body = plugin.t("saved_to", "Saved: {path}").replace("{path}", outputs[0]);
            }
            plugin.notify(plugin.t("done_title", "Converted"), body);
        } else if (failed > 0) {
            plugin.notify(plugin.t("failed_title", "Conversion failed"), root.errorText(root.jobs[0]));
        }
        root.jobs = [];
    }

    function abortJobs() {
        root.batchSerial++;
        root.queue = [];
        root.nextJob = 0;
        root.busy = false;
        root.jobs = [];
    }

    function errorText(job) {
        if (!job || !job.error) return "";
        const key = "error_" + job.error;
        return plugin.t(key, root.fallbackFor(job.error)).replace("{tool}", job.tool || "");
    }

    function hyprInstallScript() {
        const id = plugin ? plugin.id : "";
        const lines = [
            'local function cmd(m) hl.exec_cmd("serpantinum plugin ipc ' + id + ' " .. m) end',
            'if _filee_ring then',
            '  if _filee_ring.keySub then _filee_ring.keySub:remove() end',
            '  if _filee_ring.keybind then _filee_ring.keybind:remove() end',
            '  if _filee_ring.copyTimer then _filee_ring.copyTimer:set_enabled(false) end',
            'end',
            '_filee_ring = {}',
            'local function is_file_manager()',
            '  local w = hl.get_active_window()',
            '  if not w then return false end',
            '  local cls = string.lower(tostring(w.class or ""))',
            '  for _, name in ipairs({ "nautilus", "dolphin", "thunar", "nemo", "pcmanfm", "caja", "krusader", "doublecmd", "spacefm", "io.elementary.files", "ski-file-manager" }) do',
            '    if cls:find(name, 1, true) then return true end',
            '  end',
            '  return false',
            'end',
            'local function trigger()',
            '  if not is_file_manager() then return end',
            '  if _filee_ring.copyTimer then _filee_ring.copyTimer:set_enabled(false) end',
            '  _filee_ring.copyTimer = hl.timer(function()',
            '    _filee_ring.copyTimer = nil',
            '    hl.dispatch(hl.dsp.send_shortcut({ mods = "CTRL", key = "code:54" }))',
            '    _filee_ring.copyTimer = hl.timer(function()',
            '      _filee_ring.copyTimer = nil',
            '      cmd("ringSelection")',
            '    end, { timeout = 200, type = "oneshot" })',
            '  end, { timeout = 80, type = "oneshot" })',
            'end'
        ];
        if (root.doubleTapEnabled) {
            lines.push(
                '_filee_ring.keySub = hl.on("input.keyboard.key", function(keycode, time, state)',
                '  if keycode ~= 37 and keycode ~= 105 then',
                '    if state == 1 then _filee_ring.lastCtrl = 0 end',
                '    return',
                '  end',
                '  if state ~= 1 then return end',
                '  if _filee_ring.lastCtrl and time - _filee_ring.lastCtrl <= 350 then',
                '    _filee_ring.lastCtrl = 0',
                '    trigger()',
                '  else',
                '    _filee_ring.lastCtrl = time',
                '  end',
                'end)'
            );
        }
        if (root.superAltCEnabled) {
            lines.push('_filee_ring.keybind = hl.bind("SUPER + ALT + C", trigger)');
        }
        lines.push('return "ok"');
        return lines.join("\n");
    }

    function hyprCleanupScript() {
        return [
            'if _filee_ring then',
            '  if _filee_ring.keySub then _filee_ring.keySub:remove() end',
            '  if _filee_ring.keybind then _filee_ring.keybind:remove() end',
            '  if _filee_ring.copyTimer then _filee_ring.copyTimer:set_enabled(false) end',
            '  _filee_ring = nil',
            'end',
            'return "ok"'
        ].join("\n");
    }

    function runHyprCleanup() {
        if (!plugin) return;
        const started = plugin.exec(["hyprctl", "repl", root.hyprCleanupScript()], (code, out, err) => {
            if (code !== 0 && code !== -1) {
                plugin.log.warn("hyprctl hook cleanup: " + String(err || out || "").trim());
            }
        });
        if (started === false) plugin.log.warn("hyprctl hook cleanup is blocked by permissions");
    }

    function installHyprlandHook() {
        if (!root.allowed || root.hyprHookInstalled || root.hyprHookPending || !plugin) return;
        const serial = ++root.hyprHookSerial;
        root.hyprHookPending = true;
        const started = plugin.exec(["hyprctl", "repl", root.hyprInstallScript()], (code, out, err) => {
            if (serial !== root.hyprHookSerial) {
                if (code === 0) root.runHyprCleanup();
                return;
            }
            root.hyprHookPending = false;
            if (code !== 0) {
                root.hyprHookInstalled = false;
                plugin.log.warn("hyprctl ring hook: " + String(err || out || "").trim());
                return;
            }
            root.hyprHookInstalled = true;
            if (!root.allowed) {
                root.hyprHookReinstall = false;
                root.hyprHookSerial++;
                root.hyprHookInstalled = false;
                root.runHyprCleanup();
            } else if (root.hyprHookReinstall) {
                root.hyprHookReinstall = false;
                root.hyprHookInstalled = false;
                root.installHyprlandHook();
            }
        });
        if (started === false && serial === root.hyprHookSerial) {
            root.hyprHookPending = false;
            root.hyprHookInstalled = false;
        }
    }

    function removeHyprlandHook() {
        const active = root.hyprHookInstalled || root.hyprHookPending;
        root.hyprHookSerial++;
        root.hyprHookInstalled = false;
        root.hyprHookPending = false;
        root.hyprHookReinstall = false;
        if (active) root.runHyprCleanup();
    }

    function refreshHyprlandHook() {
        if (!root.allowed || !plugin) return;
        if (root.hyprHookPending) {
            root.hyprHookReinstall = true;
            return;
        }
        root.hyprHookInstalled = false;
        root.installHyprlandHook();
    }

    Ipc {
        function ringOpen(path) {
            root.setRingPaths(path !== undefined ? [String(path)] : []);
            plugin.windows.open("ring");
            return true;
        }

        function ringFromClipboard() {
            return root.ringFromSelection();
        }

        function ringSelection() {
            return root.ringFromSelection();
        }

        function ringRelease() {
            plugin.windows.close("ring");
        }

        function ringClose() {
            plugin.windows.close("ring");
        }
    }

    onLoaded: {
        if (root.allowed) {
            root.probe();
            root.installHyprlandHook();
        }
    }
    onUnloading: {
        root.selectionSerial++;
        root.probeSerial++;
        root.probing = false;
        root.abortJobs();
        root.removeHyprlandHook();
    }
    onAllowedChanged: {
        if (root.allowed) {
            root.probe();
            root.installHyprlandHook();
        } else {
            root.probeSerial++;
            root.selectionSerial++;
            root.probing = false;
            root.ready = false;
            root.probeError = "";
            root.catalog = ({ "kinds": {}, "targets": {}, "engines": {}, "labels": {} });
            root.abortJobs();
            root.removeHyprlandHook();
            root.refreshRingTargets();
        }
    }
    onCatalogChanged: root.refreshRingTargets()
    onReadyChanged: root.refreshRingTargets()
    onDoubleTapEnabledChanged: root.refreshHyprlandHook()
    onSuperAltCEnabledChanged: root.refreshHyprlandHook()
}
