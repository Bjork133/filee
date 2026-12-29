import QtQuick
import qs.sdk

PluginMain {
    id: root

    readonly property string script: plugin ? plugin.path + "/convert.py" : ""
    readonly property bool allowed: plugin !== null && plugin.permissions.has("exec")

    property bool ready: false
    property bool probing: false
    property string probeError: ""
    property var catalog: ({ "kinds": {}, "targets": {}, "engines": {}, "labels": {} })

    property var files: []
    property var pendingPaths: []
    property string notice: ""

    property var availableTargets: []
    property string targetNotice: ""

    property var ringPaths: []
    property var ringTargets: []
    property string ringNotice: ""
    property string ringSignature: ""

    property var jobs: []
    property var queue: []
    property int nextJob: 0
    property bool busy: false
    property int jobSerial: 0
    property bool popupShown: false
    property var pickerScreen: null
    property bool hyprHookInstalled: false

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

    function probe() {
        if (!allowed || probing) return;
        probing = true;
        probeError = "";
        const started = plugin.exec(["python3", "-I", script, "catalog"], (code, out, err) => {
            probing = false;
            if (code !== 0) {
                ready = false;
                probeError = code === -1 ? "no_python" : "driver";
                if (err) plugin.log.warn("catalog: " + err.trim());
                return;
            }
            try {
                const data = JSON.parse(out);
                if (!data || typeof data !== "object" || !data.kinds || !data.targets) {
                    throw new Error("bad catalog");
                }
                catalog = data;
                ready = true;
                probeError = "";
            } catch (error) {
                ready = false;
                probeError = "driver";
                plugin.log.warn("catalog parse: " + error);
                return;
            }
            if (pendingPaths.length > 0) {
                const pending = pendingPaths;
                pendingPaths = [];
                addFiles(pending);
            }
        });
        if (started === false) {
            probing = false;
            probeError = "blocked";
        }
    }

    function extensionOf(name) {
        const lower = name.toLowerCase();
        for (const pair of [[".tar.gz", "tgz"], [".tar.bz2", "tbz2"], [".tar.xz", "txz"], [".tar.zst", "tzst"]]) {
            if (lower.endsWith(pair[0])) return pair[1];
        }
        const dot = name.lastIndexOf(".");
        return dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
    }

    function canonicalExt(ext) {
        return ({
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
        })[ext] || ext;
    }

    function parseEntries(paths) {
        const entries = [];
        const seen = {};
        let rejected = 0;
        for (const raw of paths) {
            if (typeof raw !== "string" || raw === "" || raw.charAt(0) !== "/") continue;
            if (seen[raw]) continue;
            seen[raw] = true;
            const name = raw.substring(raw.lastIndexOf("/") + 1);
            const ext = extensionOf(name);
            const kind = (catalog.kinds ? catalog.kinds[ext] : "") || "text";
            entries.push({ "path": raw, "name": name, "ext": ext, "kind": kind });
        }
        return { "entries": entries, "rejected": rejected };
    }

    function computeTargets(entries) {
        if (!ready || entries.length === 0) return { "targets": [], "notice": "" };
        const kinds = [];
        for (const file of entries) {
            if (kinds.indexOf(file.kind) < 0) kinds.push(file.kind);
        }
        let common = null;
        for (const kind of kinds) {
            const list = catalog.targets[kind] || [];
            const ids = [];
            for (const entry of list) {
                if (catalog.engines && catalog.engines[entry.engine]) ids.push(entry.to);
            }
            common = common === null ? ids : common.filter(id => ids.indexOf(id) >= 0);
        }
        const targets = common
            ? common.filter(to => !entries.every(file => canonicalExt(file.ext) === canonicalExt(to)))
            : [];
        if (targets.length > 0) return { "targets": targets, "notice": "" };
        if (kinds.length > 1) {
            return { "targets": [], "notice": plugin.t("mixed_kinds", "Select files of the same type to convert together") };
        }
        const missing = [];
        for (const entry of catalog.targets[kinds[0]] || []) {
            if (catalog.engines && catalog.engines[entry.engine]) continue;
            const label = catalog.labels ? (catalog.labels[entry.engine] || entry.engine) : entry.engine;
            if (missing.indexOf(label) < 0) missing.push(label);
        }
        return {
            "targets": [],
            "notice": missing.length > 0
                ? plugin.t("need_engine", "Install {engine} to convert these files").replace("{engine}", missing.join(", "))
                : plugin.t("no_targets", "No format this file can be converted to")
        };
    }

    function addFiles(paths) {
        if (!allowed) return;
        if (!ready) {
            pendingPaths = pendingPaths.concat(paths);
            if (!probing) probe();
            return;
        }
        const parsed = parseEntries(paths);
        const next = files.slice();
        let added = 0;
        for (const entry of parsed.entries) {
            if (next.some(file => file.path === entry.path)) continue;
            next.push(entry);
            added++;
        }
        if (added > 0) {
            files = next;
            if (!busy) jobs = [];
            notice = parsed.rejected > 0 ? plugin.t("unsupported", "Unsupported file type") : "";
        } else if (parsed.rejected > 0) {
            notice = plugin.t("unsupported", "Unsupported file type");
        } else {
            notice = "";
        }
    }

    function removeFile(index) {
        if (busy) return;
        files = files.filter((file, i) => i !== index);
    }

    function reset() {
        if (busy) return;
        files = [];
        jobs = [];
        notice = "";
    }

    function refreshTargets() {
        if (!ready || files.length === 0) {
            availableTargets = [];
            targetNotice = "";
            return;
        }
        const result = computeTargets(files);
        availableTargets = result.targets;
        targetNotice = result.notice;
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
            if (path !== "" && paths.indexOf(path) < 0) paths.push(path);
        }
        return paths;
    }

    function ringFromSelection() {
        if (!allowed) return false;
        if (!plugin.permissions.has("clipboard")) {
            plugin.notify(plugin.t("title", "Filee"), plugin.t("error_blocked", "Allow this plugin to run programs in its settings"));
            return false;
        }
        const types = ["text/uri-list", "x-special/gnome-copied-files", "text/plain"];
        const read = (index) => {
            if (index >= types.length) return;
            const started = plugin.exec(["wl-paste", "--no-newline", "--type", types[index]], (code, out) => {
                const paths = code === 0 ? parseFileUris(out) : [];
                if (paths.length > 0) {
                    setRingPaths(paths);
                    plugin.windows.open("ring");
                } else {
                    read(index + 1);
                }
            });
            if (started === false) return;
        };
        read(0);
        return true;
    }

    function setRingPaths(paths) {
        const parsed = parseEntries(paths);
        if (parsed.entries.length === 0) {
            ringSignature = "";
            ringPaths = [];
            ringTargets = [];
            ringNotice = parsed.rejected > 0 ? plugin.t("unsupported", "Unsupported file type") : "";
            return;
        }
        const signature = parsed.entries.map(entry => entry.path).join("\n");
        if (signature === ringSignature) return;
        ringSignature = signature;
        ringPaths = parsed.entries;
        if (!ready) {
            ringTargets = [];
            ringNotice = "";
            return;
        }
        const result = computeTargets(parsed.entries);
        ringTargets = result.targets;
        ringNotice = result.notice;
    }

    function refreshRingTargets() {
        if (!ready || ringPaths.length === 0) {
            ringTargets = [];
            ringNotice = "";
            return;
        }
        const result = computeTargets(ringPaths);
        ringTargets = result.targets;
        ringNotice = result.notice;
    }

    function updateJob(index, patch) {
        jobs = jobs.map((job, i) => i === index ? Object.assign({}, job, patch) : job);
    }

    function startConversion(entries, target) {
        if (!allowed || !ready || busy || entries.length === 0) return false;
        const calc = computeTargets(entries);
        if (calc.targets.indexOf(target) < 0) return false;
        jobSerial++;
        const serial = jobSerial;
        jobs = entries.map((file, i) => ({
            "id": serial + "-" + i,
            "path": file.path,
            "name": file.name,
            "target": target,
            "status": "waiting",
            "error": "",
            "tool": "",
            "detail": "",
            "outputs": []
        }));
        queue = jobs.slice();
        nextJob = 0;
        busy = true;
        notice = "";
        runNext();
        return true;
    }

    function convert(target) {
        return startConversion(files, target);
    }

    function convertRing(paths, target) {
        const parsed = parseEntries(paths);
        if (parsed.entries.length === 0) return false;
        return startConversion(parsed.entries, target);
    }

    function runNext() {
        if (!busy) return;
        if (nextJob >= queue.length) {
            finishJobs();
            return;
        }
        const index = nextJob;
        const job = queue[index];
        updateJob(index, { "status": "running" });
        const started = plugin.exec(["python3", "-I", script, "convert", job.path, job.target], (code, out, err) => {
            if (!busy) return;
            let result = null;
            try {
                result = JSON.parse((out || "").trim());
            } catch (error) {
                result = null;
            }
            if (result && result.ok === true && code === 0) {
                updateJob(index, {
                    "status": "done",
                    "outputs": Array.isArray(result.outputs) ? result.outputs : []
                });
            } else {
                const error = result && typeof result.error === "string"
                    ? result.error
                    : (code === -1 ? "no_python" : "failed");
                updateJob(index, {
                    "status": "error",
                    "error": error,
                    "tool": result && result.tool ? String(result.tool) : "",
                    "detail": result && result.detail ? String(result.detail) : ""
                });
                if (err) plugin.log.warn(job.name + ": " + err.trim());
                if (result && result.detail) plugin.log.warn(job.name + ": " + result.detail);
            }
            nextJob++;
            runNext();
        });
        if (started === false) {
            updateJob(index, { "status": "error", "error": "blocked" });
            nextJob++;
            Qt.callLater(runNext);
        }
    }

    function finishJobs() {
        busy = false;
        queue = [];
        nextJob = 0;
        if (popupShown) return;
        const done = jobs.filter(job => job.status === "done").length;
        const failed = jobs.length - done;
        if (done > 0) {
            let body = failed > 0
                ? plugin.t("done_mixed", "{done} converted, {failed} failed").replace("{done}", done).replace("{failed}", failed)
                : (done === 1
                    ? plugin.t("done_one", "1 file converted")
                    : plugin.t("done_many", "{n} files converted").replace("{n}", done));
            const outputs = jobs.reduce((all, job) => all.concat(job.outputs || []), []);
            if (failed === 0 && outputs.length === 1) {
                body = plugin.t("saved_to", "Saved: {path}").replace("{path}", outputs[0]);
            }
            plugin.notify(plugin.t("done_title", "Converted"), body);
        } else if (failed > 0) {
            plugin.notify(plugin.t("failed_title", "Conversion failed"), errorText(jobs[0]));
        }
    }

    function abortJobs() {
        queue = [];
        nextJob = 0;
        busy = false;
        jobs = jobs.map(job => (job.status === "done" || job.status === "error")
            ? job
            : Object.assign({}, job, { "status": "error", "error": "blocked", "tool": "", "detail": "" }));
    }

    function errorText(job) {
        if (!job || !job.error) return "";
        const key = "error_" + job.error;
        const fallback = errorFallbacks[job.error] || errorFallbacks.failed;
        return plugin.t(key, fallback).replace("{tool}", job.tool || "");
    }

    function fileUrl(path) {
        return "file://" + String(path).split("/").map(encodeURIComponent).join("/");
    }

    function openOutput(path) {
        plugin.openUrl(fileUrl(path));
    }

    function openFolder(path) {
        const text = String(path);
        const cut = text.lastIndexOf("/");
        plugin.openUrl(fileUrl(cut > 0 ? text.slice(0, cut) : "/"));
    }

    function installHyprlandHook() {
        if (!allowed || hyprHookInstalled || !plugin) return;
        const id = plugin.id;
        const lua = [
            'local function cmd(m) hl.exec_cmd("serpantinum plugin ipc ' + id + ' " .. m) end',
            'if _filee_ring then',
            '  if _filee_ring.press then _filee_ring.press:remove() end',
            '  if _filee_ring.release then _filee_ring.release:remove() end',
            '  if _filee_ring.keySub then _filee_ring.keySub:remove() end',
            '  if _filee_ring.keybind then _filee_ring.keybind:remove() end',
            '  if _filee_ring.timer then _filee_ring.timer:set_enabled(false) end',
            '  if _filee_ring.closeTimer then _filee_ring.closeTimer:set_enabled(false) end',
            '  if _filee_ring.copyTimer then _filee_ring.copyTimer:set_enabled(false) end',
            'end',
            '_filee_ring = {}',
            'local function is_terminal()',
            '  local w = hl.get_active_window()',
            '  if not w then return false end',
            '  local cls = string.lower(tostring(w.class or ""))',
            '  for _, name in ipairs({ "kitty", "foot", "alacritty", "wezterm", "konsole", "terminal", "xterm", "urxvt" }) do',
            '    if cls:find(name, 1, true) then return true end',
            '  end',
            '  return false',
            'end',
            'local function trigger()',
            '  if is_terminal() then return end',
            '  if _filee_ring.copyTimer then _filee_ring.copyTimer:set_enabled(false) end',
            '  _filee_ring.copyTimer = hl.timer(function()',
            '    _filee_ring.copyTimer = nil',
            '    hl.dispatch(hl.dsp.send_shortcut({ mods = "CTRL", key = "code:54" }))',
            '    _filee_ring.copyTimer = hl.timer(function()',
            '      _filee_ring.copyTimer = nil',
            '      cmd("ringSelection")',
            '    end, { timeout = 200, type = "oneshot" })',
            '  end, { timeout = 80, type = "oneshot" })',
            'end',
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
            'end)',
            '_filee_ring.keybind = hl.bind("SUPER + ALT + C", trigger)',
            'return "ok"'
        ].join("\n");
        const started = plugin.exec(["hyprctl", "repl", lua], (code, out, err) => {
            if (code !== 0) {
                hyprHookInstalled = false;
                plugin.log.warn("hyprctl ring hook: " + String(err || out || "").trim());
            }
        });
        if (started !== false) hyprHookInstalled = true;
    }

    function removeHyprlandHook() {
        if (!hyprHookInstalled) return;
        hyprHookInstalled = false;
        const lua = [
            'if _filee_ring then',
            '  if _filee_ring.press then _filee_ring.press:remove() end',
            '  if _filee_ring.release then _filee_ring.release:remove() end',
            '  if _filee_ring.keySub then _filee_ring.keySub:remove() end',
            '  if _filee_ring.keybind then _filee_ring.keybind:remove() end',
            '  if _filee_ring.timer then _filee_ring.timer:set_enabled(false) end',
            '  if _filee_ring.closeTimer then _filee_ring.closeTimer:set_enabled(false) end',
            '  if _filee_ring.copyTimer then _filee_ring.copyTimer:set_enabled(false) end',
            '  _filee_ring = nil',
            'end',
            'return "ok"'
        ].join("\n");
        plugin.exec(["hyprctl", "repl", lua], (code, out, err) => {
            if (code !== 0) plugin.log.warn("hyprctl hook cleanup: " + String(err || out || "").trim());
        });
    }

    Ipc {
        function convert(path, target) {
            root.addFiles([String(path)]);
            root.convert(String(target));
        }

        function reset() {
            root.reset();
        }

        function ringOpen(path) {
            root.setRingPaths(path !== undefined ? [String(path)] : []);
            plugin.windows.open("ring");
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
        if (allowed) {
            probe();
            installHyprlandHook();
        }
    }
    onUnloading: removeHyprlandHook()
    onAllowedChanged: {
        if (allowed) {
            if (!ready && !probing) probe();
            installHyprlandHook();
        } else {
            probing = false;
            removeHyprlandHook();
            if (busy) abortJobs();
        }
    }
    onFilesChanged: refreshTargets()
    onCatalogChanged: {
        refreshTargets();
        refreshRingTargets();
    }
    onReadyChanged: {
        refreshTargets();
        refreshRingTargets();
    }
    onPopupShownChanged: if (popupShown && allowed && !ready && !probing) probe()
}
