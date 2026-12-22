'use strict';
'require view';
'require rpc';
'require poll';
'require dom';

var callStatus = rpc.declare({ object: 'neko.uuremote', method: 'status', expect: { '': {} } });
var callLoginStatus = rpc.declare({ object: 'neko.uuremote', method: 'login_status', expect: { '': {} } });
var callLoginStart = rpc.declare({ object: 'neko.uuremote', method: 'login_start', expect: { '': {} } });
var callLoginRestart = rpc.declare({ object: 'neko.uuremote', method: 'login_restart', expect: { '': {} } });
var callLoginCancel = rpc.declare({ object: 'neko.uuremote', method: 'login_cancel', expect: { '': {} } });
var callHostStart = rpc.declare({ object: 'neko.uuremote', method: 'host_start', expect: { '': {} } });
var callHostStop = rpc.declare({ object: 'neko.uuremote', method: 'host_stop', expect: { '': {} } });
var callHostRestart = rpc.declare({ object: 'neko.uuremote', method: 'host_restart', expect: { '': {} } });
var callHostEnable = rpc.declare({ object: 'neko.uuremote', method: 'host_enable', expect: { '': {} } });
var callHostDisable = rpc.declare({ object: 'neko.uuremote', method: 'host_disable', expect: { '': {} } });
var callDevices = rpc.declare({ object: 'neko.uuremote', method: 'devices', expect: { '': {} } });
var callTerminals = rpc.declare({ object: 'neko.uuremote', method: 'terminals', params: ['device'], expect: { '': {} } });
var callTerminalStart = rpc.declare({ object: 'neko.uuremote', method: 'terminal_start', params: ['device', 'session_id'], expect: { '': {} } });
var callTerminalStop = rpc.declare({ object: 'neko.uuremote', method: 'terminal_stop', params: ['id'], expect: { '': {} } });
var callPortmapStart = rpc.declare({ object: 'neko.uuremote', method: 'portmap_start', params: ['device', 'local_port', 'target_host', 'target_port', 'mode'], expect: { '': {} } });
var callPortmapStop = rpc.declare({ object: 'neko.uuremote', method: 'portmap_stop', params: ['id'], expect: { '': {} } });
var callFileList = rpc.declare({ object: 'neko.uuremote', method: 'file_list', params: ['device', 'path'], expect: { '': {} } });
var callUploadStart = rpc.declare({ object: 'neko.uuremote', method: 'transfer_upload_start', params: ['device', 'remote_path', 'filename', 'size'], expect: { '': {} } });
var callUploadChunk = rpc.declare({ object: 'neko.uuremote', method: 'transfer_upload_chunk', params: ['id', 'offset', 'data'], expect: { '': {} } });
var callUploadCommit = rpc.declare({ object: 'neko.uuremote', method: 'transfer_upload_commit', params: ['id'], expect: { '': {} } });
var callDownloadStart = rpc.declare({ object: 'neko.uuremote', method: 'transfer_download_start', params: ['device', 'remote_path', 'filename'], expect: { '': {} } });
var callDownloadStat = rpc.declare({ object: 'neko.uuremote', method: 'transfer_download_stat', params: ['id'], expect: { '': {} } });
var callDownloadChunk = rpc.declare({ object: 'neko.uuremote', method: 'transfer_download_chunk', params: ['id', 'offset'], expect: { '': {} } });
var callTransferFinish = rpc.declare({ object: 'neko.uuremote', method: 'transfer_finish', params: ['id'], expect: { '': {} } });
var callTransferCancel = rpc.declare({ object: 'neko.uuremote', method: 'transfer_cancel', params: ['id'], expect: { '': {} } });
var callTransferList = rpc.declare({ object: 'neko.uuremote', method: 'transfer_list', expect: { '': {} } });
var callHistory = rpc.declare({ object: 'neko.uuremote', method: 'history', expect: { '': {} } });
var callHistoryClear = rpc.declare({ object: 'neko.uuremote', method: 'history_clear', expect: { '': {} } });
var callWallpaperStatus = rpc.declare({ object: 'neko.uuremote', method: 'wallpaper_status', expect: { '': {} } });
var callWallpaperStageStart = rpc.declare({ object: 'neko.uuremote', method: 'wallpaper_stage_start', params: ['filename', 'size'], expect: { '': {} } });
var callWallpaperStageChunk = rpc.declare({ object: 'neko.uuremote', method: 'wallpaper_stage_chunk', params: ['id', 'offset', 'data'], expect: { '': {} } });
var callWallpaperStageCommit = rpc.declare({ object: 'neko.uuremote', method: 'wallpaper_stage_commit', params: ['id'], expect: { '': {} } });
var callWallpaperStageCancel = rpc.declare({ object: 'neko.uuremote', method: 'wallpaper_stage_cancel', expect: { '': {} } });
var callWallpaperApply = rpc.declare({ object: 'neko.uuremote', method: 'wallpaper_apply', expect: { '': {} } });
var callWallpaperChunk = rpc.declare({ object: 'neko.uuremote', method: 'wallpaper_chunk', params: ['scope', 'offset'], expect: { '': {} } });

var CHUNK_SIZE = 32768;

function invoke(fn, args) {
    return Promise.resolve().then(function() { return fn.apply(null, args || []); })
        .catch(function(error) { return { ok: false, error: error && error.message || String(error) }; });
}

function fmtTime(value) {
    if (!value) return '—';
    var date = new Date(value);
    return isNaN(date.getTime()) ? String(value) : date.toLocaleString();
}

function fmtSize(value) {
    var n = Number(value || 0);
    if (n < 1024) return n + ' B';
    var units = [ 'KiB', 'MiB', 'GiB' ], i = -1;
    do { n /= 1024; i++; } while (n >= 1024 && i < units.length - 1);
    return n.toFixed(n >= 10 ? 1 : 2) + ' ' + units[i];
}

function arrayBufferToBase64(buffer) {
    var bytes = new Uint8Array(buffer), binary = '', step = 0x8000;
    for (var i = 0; i < bytes.length; i += step)
        binary += String.fromCharCode.apply(null, bytes.subarray(i, i + step));
    return btoa(binary);
}

function base64ToBytes(text) {
    var binary = atob(text || ''), bytes = new Uint8Array(binary.length);
    for (var i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    return bytes;
}

function button(label, cls, handler) {
    return E('button', { type: 'button', 'class': 'btn cbi-button ' + (cls || ''), click: handler }, label);
}

function statusPill(text, ok) {
    return E('span', { 'class': 'uu-pill ' + (ok ? 'uu-ok' : 'uu-bad') }, text);
}

function section(title, children, id) {
    return E('div', { 'class': 'cbi-section uu-card', id: id || null }, [ E('h3', {}, title) ].concat(children));
}

function dataTable(headers, rows, emptyText) {
    if (!rows.length) return E('p', { 'class': 'uu-note' }, emptyText || _('No entries.'));
    return E('div', { 'class': 'table-wrapper' }, [ E('table', { 'class': 'table cbi-section-table uu-table' }, [
        E('thead', {}, [ E('tr', {}, headers.map(function(h) { return E('th', {}, h); })) ]),
        E('tbody', {}, rows)
    ]) ]);
}

function cell(value, cls) {
    return E('td', { 'class': cls || '' }, value == null ? '—' : String(value));
}

return view.extend({
    handleSave: null, handleSaveApply: null, handleReset: null,
    load: function() {
        return Promise.all([
            invoke(callStatus), invoke(callLoginStatus), invoke(callHistory), invoke(callTransferList),
            invoke(callWallpaperStatus)
        ]).then(function(results) {
            return { status: results[0], login: results[1], history: results[2], transfers: results[3],
                     wallpaper: results[4] };
        });
    },
    render: function(data) {
        var self = this;
        if (!document.getElementById('uuremote-css')) document.head.appendChild(E('link', {
            id: 'uuremote-css', rel: 'stylesheet', href: L.resource('uuremote.css')
        }));
        this.state = {
            status: data.status || {}, login: data.login || {}, history: data.history || {},
            transfers: data.transfers || {}, wallpaper: data.wallpaper || {},
            devices: [], selectedDevice: '', sessions: { device: '', list: [], raw: '' },
            fileList: null, iframeUrl: '', upload: null, download: null, localWallpaper: null
        };
        this.wallpaperCurrentUrl = null;
        this.wallpaperPendingUrl = null;
        this.wallpaperCurrentStamp = null;
        this.wallpaperPendingStamp = null;
        this.wallpaperStamp = null;
        this.wallpaperCurrentBox = E('div', { 'class': 'uu-wallpaper-card' });
        this.wallpaperPendingBox = E('div', { 'class': 'uu-wallpaper-card' });
        this.wallpaperMsg = E('p', { 'class': 'uu-note', role: 'status' });
        this.wallpaperFile = E('input', { type: 'file', accept: '.jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp',
            change: function() { self.selectWallpaper(); } });
        this.wallpaperStageBtn = button(_('Upload and check'), 'cbi-button-action', function() { self.stageWallpaper(); });
        this.wallpaperApplyBtn = button(_('Set wallpaper'), 'cbi-button-positive', function() { self.applyWallpaper(); });
        this.wallpaperCancelBtn = button(_('Cancel pending'), 'cbi-button-reset', function() { self.cancelWallpaper(); });
        this.messageBox = E('p', { 'class': 'uu-message', role: 'status' });
        this.statusBody = E('div');
        this.loginBody = E('div');
        this.loginMsg = E('p', { 'class': 'uu-note', role: 'status' });
        this.qrImg = E('img', { 'class': 'uu-qr', alt: _('QR code for login'), style: 'display:none' });
        this.loginButtons = E('div', { 'class': 'uu-buttons' });
        this.deviceSelect = E('select', { 'class': 'cbi-input-select uu-select', change: function() {
            self.state.selectedDevice = self.deviceSelect.value;
            self.state.sessions = { device: '', list: [], raw: '' };
            self.paintSessions();
        } });
        this.devicesBody = E('div');
        this.sessionsBody = E('div');
        this.terminalsBody = E('div');
        this.iframe = E('iframe', { 'class': 'uu-terminal-frame', style: 'display:none', title: _('UU Remote terminal') });
        this.portmapBody = E('div');
        this.portmapLocal = E('input', { type: 'text', 'class': 'cbi-input-text', placeholder: '16666' });
        this.portmapHost = E('input', { type: 'text', 'class': 'cbi-input-text', value: '127.0.0.1' });
        this.portmapPort = E('input', { type: 'text', 'class': 'cbi-input-text', placeholder: '443' });
        this.portmapMode = E('select', { 'class': 'cbi-input-select' }, [
            E('option', { value: 'standard' }, _('Standard (automatic ICE policy)')),
            E('option', { value: 'tls443' }, _('Force TURN over TCP/TLS 443')),
            E('option', { value: 'udp' }, _('Force TURN over UDP'))
        ]);
        this.filePath = E('input', { type: 'text', 'class': 'cbi-input-text', value: '~/' });
        this.fileListBody = E('div');
        this.uploadFile = E('input', { type: 'file' });
        this.uploadRemote = E('input', { type: 'text', 'class': 'cbi-input-text', placeholder: _('Remote destination, e.g. ~/file.bin') });
        this.uploadMsg = E('p', { 'class': 'uu-note', role: 'status' });
        this.downloadRemote = E('input', { type: 'text', 'class': 'cbi-input-text', placeholder: _('Remote file path, e.g. ~/file.bin') });
        this.downloadMsg = E('p', { 'class': 'uu-note', role: 'status' });
        this.transfersBody = E('div');
        this.historyBody = E('div');

        var root = E('div', { 'class': 'cbi-map uu-page' }, [
            E('h2', {}, _('UU Remote')),
            E('p', { 'class': 'uu-note' }, _('UU Remote Lite combines passive host mode with an active controller. Sign in by scanning the QR code, then open remote terminals, forward remote services to this router, and transfer files in either direction.')),
            this.messageBox,
            section(_('Service status'), [ this.statusBody ]),
            section(_('QR sign-in'), [ this.loginMsg, this.qrImg, this.loginButtons, this.loginBody ]),
            section(_('Device wallpaper'), [
                E('p', { 'class': 'uu-note' }, _('Upload a JPEG, PNG or WebP image (up to 10 MiB) to show on this device card in the UU device list. The left card previews the last wallpaper applied by this plugin; the right card previews the wallpaper about to be set.')),
                E('div', { 'class': 'uu-wallpaper-grid' }, [ this.wallpaperCurrentBox, this.wallpaperPendingBox ]),
                E('div', { 'class': 'uu-row' }, [ this.wallpaperFile ]),
                E('div', { 'class': 'uu-buttons' }, [ this.wallpaperStageBtn, this.wallpaperApplyBtn, this.wallpaperCancelBtn ]),
                this.wallpaperMsg,
                E('p', { 'class': 'uu-note' }, _('Previews use files saved on this router. System preset wallpapers or wallpapers set by other clients in the UU app cannot be read through the Lite CLI.'))
            ]),
            section(_('Remote devices'), [
                E('div', { 'class': 'uu-row' }, [
                    E('label', {}, _('Device')), this.deviceSelect,
                    button(_('Refresh devices'), 'cbi-button-action', function() { self.refreshDevices(); })
                ]),
                this.devicesBody,
                E('p', { 'class': 'uu-note' }, _('These devices are listed by the UU account signed in on this router. The router host can only be controlled by the same account.'))
            ]),
            section(_('Remote terminal'), [
                E('div', { 'class': 'uu-buttons' }, [
                    button(_('New terminal'), 'cbi-button-action', function() { self.startTerminal(''); }),
                    button(_('List remote sessions'), 'cbi-button-action', function() { self.refreshSessions(); })
                ]),
                this.sessionsBody,
                this.terminalsBody,
                this.iframe
            ]),
            section(_('Local port forwarding'), [
                E('p', { 'class': 'uu-note' }, _('Forward a TCP service reachable by the selected remote device to 127.0.0.1 on this router. Standard mode lets UU choose the path; TLS 443 and UDP force a TURN relay mode.')),
                E('div', { 'class': 'uu-form-grid' }, [
                    E('label', {}, _('Local port')), this.portmapLocal,
                    E('label', {}, _('Remote target host')), this.portmapHost,
                    E('label', {}, _('Remote target port')), this.portmapPort,
                    E('label', {}, _('Mode')), this.portmapMode
                ]),
                E('div', { 'class': 'uu-buttons' }, [
                    button(_('Start forwarding'), 'cbi-button-action', function() { self.startPortmap(); })
                ]),
                this.portmapBody
            ]),
            section(_('File transfer'), [
                E('p', { 'class': 'uu-note' }, _('Files are exchanged between the browser and the selected remote device through this router. Large files use chunked RPC and a temporary file under RAM.')),
                E('div', { 'class': 'uu-row' }, [
                    E('label', {}, _('Remote directory')), this.filePath,
                    button(_('List directory'), 'cbi-button-action', function() { self.loadFiles(); })
                ]),
                this.fileListBody,
                E('h4', {}, _('Upload to remote device')),
                E('div', { 'class': 'uu-row' }, [ this.uploadFile, this.uploadRemote,
                    button(_('Upload'), 'cbi-button-action', function() { self.uploadFile(); })
                ]),
                this.uploadMsg,
                E('h4', {}, _('Download from remote device')),
                E('div', { 'class': 'uu-row' }, [ this.downloadRemote,
                    button(_('Download'), 'cbi-button-action', function() { self.downloadFile(); })
                ]),
                this.downloadMsg,
                E('h4', {}, _('Transfer jobs')),
                this.transfersBody
            ]),
            section(_('History'), [
                E('div', { 'class': 'uu-buttons' }, [
                    button(_('Refresh history'), 'cbi-button-action', function() { self.refreshHistory(); }),
                    button(_('Clear history'), 'cbi-button-reset', function() { self.clearHistory(); })
                ]),
                this.historyBody
            ])
        ]);

        this.paintAll();
        this.refreshDynamic();
        if (this.state.status.config && this.state.status.config.logged_in) this.refreshDevices();
        poll.add(function() { return self.refreshDynamic(); }, 3);
        return root;
    },

    setMessage: function(text, error) {
        this.messageBox.textContent = text || '';
        this.messageBox.className = 'uu-message ' + (error ? 'uu-error' : (text ? 'uu-ok-msg' : ''));
    },

    refreshDynamic: function() {
        var self = this;
        if (this.refreshing) return;
        this.refreshing = true;
        return Promise.all([ invoke(callStatus), invoke(callLoginStatus), invoke(callTransferList),
                             invoke(callHistory), invoke(callWallpaperStatus) ])
            .then(function(results) {
                self.state.status = results[0];
                self.state.login = results[1];
                self.state.transfers = results[2];
                self.state.history = results[3];
                self.state.wallpaper = results[4];
                self.paintAll();
            }).finally(function() { self.refreshing = false; });
    },

    refreshDevices: function() {
        var self = this;
        return invoke(callDevices).then(function(result) {
            if (!result.ok) { self.setMessage(_('Cannot list devices:') + ' ' + result.error, true); return; }
            self.state.devices = result.devices || [];
            if (!self.state.selectedDevice || !self.state.devices.some(function(d) { return d.device === self.state.selectedDevice; }))
                self.state.selectedDevice = self.state.devices.length ? self.state.devices[0].device : '';
            self.paintDevices();
        });
    },

    refreshSessions: function() {
        var self = this, device = this.device();
        if (!device) { this.setMessage(_('Select a device first.'), true); return; }
        return invoke(callTerminals, [ device ]).then(function(result) {
            if (!result.ok) { self.setMessage(_('Cannot list terminal sessions:') + ' ' + result.error, true); return; }
            self.state.sessions = { device: device, list: result.sessions || [], raw: result.raw || '' };
            self.paintSessions();
        });
    },

    refreshHistory: function() {
        var self = this;
        return invoke(callHistory).then(function(result) {
            if (result.ok) { self.state.history = result; self.paintHistory(); }
        });
    },

    clearHistory: function() {
        var self = this;
        return invoke(callHistoryClear).then(function(result) {
            if (result.ok) { self.state.history = { ok: true, history: [] }; self.paintHistory(); }
            else self.setMessage(result.error, true);
        });
    },

    device: function() { return this.state.selectedDevice || ''; },

    paintAll: function() {
        this.paintStatus();
        this.paintLogin();
        this.paintWallpaper();
        this.paintDevices();
        this.paintSessions();
        this.paintTerminals();
        this.paintPortmaps();
        this.paintTransfers();
        this.paintHistory();
    },

    paintStatus: function() {
        var status = this.state.status || {}, host = status.host || {}, cfg = status.config || {};
        var self = this;
        var rows = [
            [ _('Host (controlled mode)'), statusPill(host.running ? _('Running') : _('Stopped'), host.running) ],
            [ _('Host autostart'), host.enabled ? _('Enabled') : _('Disabled') ],
            [ _('Account'), cfg.logged_in ? (cfg.account_name || cfg.user_id || _('Signed in')) : _('Not signed in') ],
            [ _('Device ID'), cfg.device_id || '—' ],
            [ _('ttyd terminal gateway'), status.ttyd ? _('Available') : _('Missing') ],
            [ _('nginx terminal proxy'), status.nginx ? _('Configured') : _('Missing') ]
        ];
        var buttons = [
            button(_('Start host'), 'cbi-button-action', function() { self.hostAction(callHostStart, _('Host started')); }),
            button(_('Stop host'), 'cbi-button-reset', function() { self.hostAction(callHostStop, _('Host stopped')); }),
            button(_('Restart host'), 'cbi-button-action', function() { self.hostAction(callHostRestart, _('Host restarted')); }),
            button(host.enabled ? _('Disable autostart') : _('Enable autostart'), 'cbi-button-action', function() {
                self.hostAction(host.enabled ? callHostDisable : callHostEnable, host.enabled ? _('Autostart disabled') : _('Autostart enabled'));
            })
        ];
        dom.content(this.statusBody, [
            dataTable([ _('Item'), _('Status') ], rows.map(function(r) { return E('tr', {}, [ cell(r[0]), cell(r[1]) ]); })),
            E('div', { 'class': 'uu-buttons' }, buttons)
        ]);
    },

    hostAction: function(fn, okText) {
        var self = this;
        return invoke(fn).then(function(result) {
            self.setMessage(result.ok ? okText : result.error, !result.ok);
            return self.refreshDynamic();
        });
    },

    paintLogin: function() {
        var self = this, packet = this.state.login || {}, login = packet.login || {}, cfg = packet.config || {};
        var text;
        if (login.state === 'waiting') text = _('Waiting for QR scan with the UU Remote mobile app.');
        else if (login.state === 'scanned') text = _('Scanned. Confirm the sign-in on your phone.');
        else if (login.state === 'confirmed') text = _('Confirmed. Completing sign-in…');
        else if (login.state === 'success' || cfg.logged_in) text = login.message || _('Signed in.');
        else if (login.state === 'failed') text = _('Sign-in failed:') + ' ' + (login.message || '');
        else if (login.state === 'cancelled') text = _('Sign-in cancelled.');
        else text = cfg.logged_in ? _('Signed in. Use “Re-scan login” to replace the account.') : _('Not signed in. Start QR sign-in to use the host and controller features.');
        this.loginMsg.textContent = text;
        if (login.qr_svg) {
            this.qrImg.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(login.qr_svg);
            this.qrImg.style.display = 'block';
        } else {
            this.qrImg.removeAttribute('src');
            this.qrImg.style.display = 'none';
        }
        dom.content(this.loginButtons, [
            button(_('Start QR sign-in'), 'cbi-button-action', function() { self.loginAction(callLoginStart); }),
            button(_('Re-scan login'), 'cbi-button-action', function() { self.loginAction(callLoginRestart); }),
            button(_('Cancel'), 'cbi-button-reset', function() { self.loginAction(callLoginCancel); })
        ]);
    },

    loginAction: function(fn) {
        var self = this;
        return invoke(fn).then(function(result) {
            if (!result.ok) self.setMessage(result.error, true);
            else { self.state.login = result; self.paintLogin(); }
        });
    },

    fetchWallpaperPreview: function(scope, size) {
        var chunks = [], offset = 0, mime = 'application/octet-stream';
        function next() {
            return invoke(callWallpaperChunk, [ scope, offset ]).then(function(result) {
                if (!result.ok) throw new Error(result.error);
                chunks.push(base64ToBytes(result.data));
                mime = result.mime || mime;
                offset = result.next;
                if (!result.eof) return next();
                return URL.createObjectURL(new Blob(chunks, { type: mime }));
            });
        }
        return next();
    },

    selectWallpaper: function() {
        var file = this.wallpaperFile.files && this.wallpaperFile.files[0];
        if (!file) return;
        if (file.size < 1 || file.size > 10 * 1024 * 1024) {
            this.setMessage(_('Wallpaper must be a JPEG, PNG or WebP image up to 10 MiB.'), true);
            this.wallpaperFile.value = '';
            return;
        }
        if (!/^image\/(jpeg|png|webp)$/.test(file.type) && !/\.(jpe?g|png|webp)$/i.test(file.name)) {
            this.setMessage(_('Wallpaper must be a JPEG, PNG or WebP image up to 10 MiB.'), true);
            this.wallpaperFile.value = '';
            return;
        }
        if (this.state.localWallpaper && this.state.localWallpaper.url) URL.revokeObjectURL(this.state.localWallpaper.url);
        this.state.localWallpaper = {
            file: file, name: file.name, size: file.size,
            url: URL.createObjectURL(file), id: Date.now()
        };
        this.setMessage(_('New wallpaper selected. Upload and check it before setting.'), false);
        this.paintWallpaper();
    },

    refreshWallpaper: function() {
        var self = this;
        return invoke(callWallpaperStatus).then(function(result) {
            if (result.ok) { self.state.wallpaper = result; self.paintWallpaper(); }
        });
    },

    stageWallpaper: function() {
        var self = this, local = this.state.localWallpaper;
        if (!local) { this.setMessage(_('Choose a local wallpaper file first.'), true); return; }
        var jobId = '';
        this.wallpaperMsg.textContent = _('Uploading wallpaper for check…');
        return invoke(callWallpaperStageStart, [ local.name, local.size ]).then(function(start) {
            if (!start.ok) throw new Error(start.error);
            jobId = start.id;
            var chain = Promise.resolve();
            for (var pos = 0; pos < local.size; pos += CHUNK_SIZE) {
                (function(position) {
                    chain = chain.then(function() {
                        return local.file.slice(position, position + CHUNK_SIZE).arrayBuffer().then(function(buffer) {
                            return invoke(callWallpaperStageChunk, [ jobId, position, arrayBufferToBase64(buffer) ]);
                        }).then(function(result) {
                            if (!result.ok) throw new Error(result.error);
                            self.wallpaperMsg.textContent = _('Uploading wallpaper:') + ' ' + fmtSize(result.received) + ' / ' + fmtSize(local.size);
                        });
                    });
                })(pos);
            }
            return chain;
        }).then(function() {
            self.wallpaperMsg.textContent = _('Checking wallpaper file…');
            return invoke(callWallpaperStageCommit, [ jobId ]);
        }).then(function(result) {
            if (!result.ok) throw new Error(result.error);
            if (local.url) URL.revokeObjectURL(local.url);
            self.state.localWallpaper = null;
            self.wallpaperFile.value = '';
            self.wallpaperPendingStamp = null;
            if (self.wallpaperPendingUrl) URL.revokeObjectURL(self.wallpaperPendingUrl);
            self.wallpaperPendingUrl = null;
            self.state.wallpaper = result;
            self.setMessage(_('Wallpaper checked and ready to set.'), false);
            self.paintWallpaper();
        }).catch(function(error) {
            self.setMessage(_('Wallpaper upload failed:') + ' ' + error.message, true);
            self.wallpaperMsg.textContent = error.message;
            if (jobId) invoke(callWallpaperStageCancel);
            self.refreshWallpaper();
        });
    },

    applyWallpaper: function() {
        var self = this;
        var pending = (this.state.wallpaper || {}).pending || {};
        if (!pending.exists) { this.setMessage(_('No checked pending wallpaper to set.'), true); return; }
        return invoke(callWallpaperApply).then(function(result) {
            if (!result.ok) { self.setMessage(_('Cannot set wallpaper:') + ' ' + result.error, true); return; }
            self.setMessage(_('Uploading wallpaper to UU…'), false);
            if (result.wallpaper) self.state.wallpaper = result.wallpaper;
            self.paintWallpaper();
            return self.refreshDynamic();
        });
    },

    cancelWallpaper: function() {
        var self = this;
        return invoke(callWallpaperStageCancel).then(function(result) {
            if (!result.ok) { self.setMessage(result.error, true); return; }
            if (self.state.localWallpaper && self.state.localWallpaper.url) URL.revokeObjectURL(self.state.localWallpaper.url);
            self.state.localWallpaper = null;
            self.wallpaperFile.value = '';
            self.wallpaperPendingStamp = null;
            if (self.wallpaperPendingUrl) { URL.revokeObjectURL(self.wallpaperPendingUrl); self.wallpaperPendingUrl = null; }
            self.state.wallpaper = result;
            self.setMessage(_('Pending wallpaper cancelled.'), false);
            self.paintWallpaper();
        });
    },

    paintWallpaper: function() {
        var self = this, data = this.state.wallpaper || {};
        var current = data.current || {}, pending = data.pending || {}, job = data.job || null;
        var local = this.state.localWallpaper;
        var running = job && job.status === 'running';
        var stamp = JSON.stringify({
            current: current, pending: pending, job: job, local: local ? { id: local.id, name: local.name, size: local.size } : null,
            auto_sync: data.auto_sync
        });
        if (this.wallpaperStamp === stamp) return;
        this.wallpaperStamp = stamp;
        var currentStamp = current.exists ? ((current.sha256 || '') + ':' + (current.size || 0)) : 'none';
        var pendingStamp = local ? ('local:' + local.id) :
            (pending.exists ? ('server:' + (pending.sha256 || '') + ':' + (pending.size || 0)) : 'none');

        var curImg = E('img', { 'class': 'uu-wallpaper-img', alt: _('Current wallpaper'),
            style: 'display:none' });
        if (current.exists) {
            if (this.wallpaperCurrentStamp === currentStamp && this.wallpaperCurrentUrl) {
                curImg.src = this.wallpaperCurrentUrl;
                curImg.style.display = 'block';
            } else {
                this.wallpaperCurrentStamp = currentStamp;
                this.fetchWallpaperPreview('current', current.size).then(function(url) {
                    if (self.wallpaperCurrentStamp !== currentStamp) { URL.revokeObjectURL(url); return; }
                    if (self.wallpaperCurrentUrl) URL.revokeObjectURL(self.wallpaperCurrentUrl);
                    self.wallpaperCurrentUrl = url;
                    curImg.src = url;
                    curImg.style.display = 'block';
                }).catch(function(error) {
                    self.wallpaperMsg.textContent = _('Cannot preview current wallpaper:') + ' ' + error.message;
                });
            }
        } else if (this.wallpaperCurrentUrl) {
            URL.revokeObjectURL(this.wallpaperCurrentUrl);
            this.wallpaperCurrentUrl = null;
            this.wallpaperCurrentStamp = 'none';
        }

        var pendImg = E('img', { 'class': 'uu-wallpaper-img', alt: _('Pending wallpaper'),
            style: 'display:none' });
        if (local) {
            pendImg.src = local.url;
            pendImg.style.display = 'block';
        } else if (pending.exists) {
            if (this.wallpaperPendingStamp === pendingStamp && this.wallpaperPendingUrl) {
                pendImg.src = this.wallpaperPendingUrl;
                pendImg.style.display = 'block';
            } else {
                this.wallpaperPendingStamp = pendingStamp;
                this.fetchWallpaperPreview('pending', pending.size).then(function(url) {
                    if (self.wallpaperPendingStamp !== pendingStamp) { URL.revokeObjectURL(url); return; }
                    if (self.wallpaperPendingUrl) URL.revokeObjectURL(self.wallpaperPendingUrl);
                    self.wallpaperPendingUrl = url;
                    pendImg.src = url;
                    pendImg.style.display = 'block';
                }).catch(function(error) {
                    self.wallpaperMsg.textContent = _('Cannot preview pending wallpaper:') + ' ' + error.message;
                });
            }
        } else if (this.wallpaperPendingUrl) {
            URL.revokeObjectURL(this.wallpaperPendingUrl);
            this.wallpaperPendingUrl = null;
            this.wallpaperPendingStamp = 'none';
        }

        function metaLine(label, value) {
            return E('div', { 'class': 'uu-wallpaper-meta' }, [ E('span', {}, label), E('strong', {}, value) ]);
        }
        var currentInfo = current.exists ? [
            metaLine(_('File'), current.original_name || current.filename),
            metaLine(_('Size'), fmtSize(current.size)),
            metaLine(_('Type'), current.mime || '—'),
            metaLine(_('Applied'), fmtTime(current.applied_at)),
            metaLine(_('Host auto-sync'), data.auto_sync ? _('Enabled') : _('Disabled'))
        ] : [ E('div', { 'class': 'uu-wallpaper-empty' }, _('No wallpaper has been set by this plugin yet.')) ];
        var pendingInfo;
        if (local) {
            pendingInfo = [
                metaLine(_('File'), local.name),
                metaLine(_('Size'), fmtSize(local.size)),
                E('div', { 'class': 'uu-wallpaper-empty' }, _('Selected in the browser; not uploaded yet.'))
            ];
        } else if (pending.exists) {
            pendingInfo = [
                metaLine(_('File'), pending.original_name),
                metaLine(_('Size'), fmtSize(pending.size)),
                metaLine(_('Type'), pending.mime || '—'),
                metaLine(_('Checked'), pending.check_message || _('Ready')),
                metaLine(_('Staged'), fmtTime(pending.staged_at))
            ];
        } else {
            pendingInfo = [ E('div', { 'class': 'uu-wallpaper-empty' }, _('Choose a file to preview the wallpaper about to be set.')) ];
        }
        dom.content(this.wallpaperCurrentBox, [ E('h4', {}, _('Current wallpaper')), curImg ].concat(currentInfo));
        dom.content(this.wallpaperPendingBox, [ E('h4', {}, _('Wallpaper about to be set')), pendImg ].concat(pendingInfo));

        if (running) this.wallpaperMsg.textContent = _('Uploading wallpaper to UU…');
        else if (local) this.wallpaperMsg.textContent = _('New wallpaper selected. Upload and check it before setting.');
        else if (job && job.status === 'failed') this.wallpaperMsg.textContent = _('Wallpaper upload failed:') + ' ' + (job.error || '');
        else if (job && job.status === 'success' && !pending.exists) this.wallpaperMsg.textContent = _('UU accepted the wallpaper.');
        else if (pending.exists) this.wallpaperMsg.textContent = _('Wallpaper checked and ready to set.');
        else this.wallpaperMsg.textContent = _('No pending wallpaper.');
        this.wallpaperFile.disabled = !!running;
        this.wallpaperStageBtn.disabled = !!running || !local;
        this.wallpaperApplyBtn.disabled = !!running || !!local || !pending.exists;
        this.wallpaperCancelBtn.disabled = !!running || (!pending.exists && !local);
    },

    paintDevices: function() {
        var self = this, devices = this.state.devices || [];
        var current = this.state.selectedDevice;
        var devStamp = JSON.stringify(devices) + '|' + current;
        if (this._devicesStamp !== devStamp) {
            dom.content(this.deviceSelect, devices.length ? devices.map(function(d) {
                return E('option', { value: d.device, selected: d.device === current }, [ d.name + ' (' + d.device + ')' ]);
            }) : [ E('option', { value: '' }, _('No devices; sign in and refresh')) ]);
            this.deviceSelect.value = current || (devices.length ? devices[0].device : '');
            dom.content(this.devicesBody, dataTable([ _('Device ID'), _('Name') ], devices.map(function(d) {
                return E('tr', {}, [ cell(d.device), cell(d.name) ]);
            }), _('No devices found.')));
            this._devicesStamp = devStamp;
        }
    },

    paintSessions: function() {
        var self = this, sessions = this.state.sessions || { device: '', list: [], raw: '' };
        var device = this.device();
        if (!sessions.device || sessions.device !== device) {
            dom.content(this.sessionsBody, E('p', { 'class': 'uu-note' }, _('Refresh remote sessions to list re-attachable terminals.')));
            return;
        }
        var rows = (sessions.list || []).map(function(session) {
            return E('tr', {}, [ cell(session.id), cell(session.label),
                E('td', {}, [ button(_('Attach'), 'cbi-button-action', function() { self.startTerminal(session.id); }) ]) ]);
        });
        dom.content(this.sessionsBody, [
            dataTable([ _('Session ID'), _('Label'), _('Action') ], rows, _('No remote terminal sessions reported.')),
            sessions.raw ? E('details', {}, [ E('summary', {}, _('Raw session output')), E('pre', {}, sessions.raw) ]) : null
        ]);
    },

    paintTerminals: function() {
        var self = this, terminals = (this.state.status || {}).terminals || [];
        dom.content(this.terminalsBody, [
            dataTable([ _('Device'), _('Session'), _('Status'), _('Started'), _('Actions') ], terminals.map(function(t) {
                return E('tr', {}, [
                    cell(t.device), cell(t.session_id || _('new')), cell(t.status), cell(fmtTime(t.started_at)),
                    E('td', {}, [
                        button(_('Open'), 'cbi-button-action', function() { self.iframeUrl = t.url; self.paintTerminals(); }),
                        ' ',
                        button(_('Stop'), 'cbi-button-reset', function() { self.stopTerminal(t.id); })
                    ])
                ]);
            }), _('No active terminal gateway.'))
        ]);
        if (this.iframeUrl) {
            if (this.iframe.getAttribute('src') !== this.iframeUrl) this.iframe.src = this.iframeUrl;
            this.iframe.style.display = 'block';
        }
    },

    startTerminal: function(sessionId) {
        var self = this, device = this.device();
        if (!device) { this.setMessage(_('Select a device first.'), true); return; }
        return invoke(callTerminalStart, [ device, sessionId || '' ]).then(function(result) {
            if (!result.ok) { self.setMessage(_('Cannot start terminal:') + ' ' + result.error, true); return; }
            self.iframeUrl = result.job.url;
            self.setMessage(_('Terminal gateway started. Open the embedded terminal below.'), false);
            return self.refreshDynamic();
        });
    },

    stopTerminal: function(id) {
        var self = this;
        return invoke(callTerminalStop, [ id ]).then(function(result) {
            if (!result.ok) self.setMessage(result.error, true);
            return self.refreshDynamic();
        });
    },

    startPortmap: function() {
        var self = this, device = this.device();
        if (!device) { this.setMessage(_('Select a device first.'), true); return; }
        var args = [ device, this.portmapLocal.value.trim(), this.portmapHost.value.trim(),
                     this.portmapPort.value.trim(), this.portmapMode.value ];
        return invoke(callPortmapStart, args).then(function(result) {
            if (!result.ok) { self.setMessage(_('Cannot start forwarding:') + ' ' + result.error, true); return; }
            self.setMessage(_('Port forwarding started.'), false);
            return self.refreshDynamic();
        });
    },

    paintPortmaps: function() {
        var self = this, jobs = (this.state.status || {}).portmaps || [];
        dom.content(this.portmapBody, dataTable([ _('Local listener'), _('Remote target'), _('Device'), _('Mode'), _('Status'), _('Actions') ], jobs.map(function(j) {
            return E('tr', {}, [
                cell('127.0.0.1:' + j.local_port),
                cell(j.target_host + ':' + j.target_port),
                cell(j.device), cell(j.mode), cell(j.status),
                E('td', {}, [ button(_('Stop'), 'cbi-button-reset', function() { self.stopPortmap(j.id); }) ])
            ]);
        }), _('No port forwarding jobs.')));
    },

    stopPortmap: function(id) {
        var self = this;
        return invoke(callPortmapStop, [ id ]).then(function(result) {
            if (!result.ok) self.setMessage(result.error, true);
            return self.refreshDynamic();
        });
    },

    loadFiles: function() {
        var self = this, device = this.device();
        if (!device) { this.setMessage(_('Select a device first.'), true); return; }
        return invoke(callFileList, [ device, this.filePath.value.trim() || '~/' ]).then(function(result) {
            if (!result.ok) { self.setMessage(_('Cannot list directory:') + ' ' + result.error, true); return; }
            self.state.fileList = result;
            self.paintFiles();
        });
    },

    paintFiles: function() {
        var self = this, data = this.state.fileList;
        if (!data) { dom.content(this.fileListBody, E('p', { 'class': 'uu-note' }, _('Enter a remote directory and list its contents.'))); return; }
        var entries = data.entries || [];
        var rows = entries.map(function(entry) {
            var isDir = entry.type === 'dir' || entry.type === 'directory';
            var base = data.path.endsWith('/') ? data.path : data.path + '/';
            var remote = base + entry.name;
            return E('tr', {}, [
                cell(entry.name), cell(isDir ? _('Directory') : _('File')), cell(fmtSize(entry.size)),
                E('td', {}, [
                    isDir ? button(_('Open'), 'cbi-button-action', function() { self.filePath.value = remote; self.loadFiles(); }) : '',
                    ' ', isDir ? '' : button(_('Download'), 'cbi-button-action', function() { self.downloadRemote.value = remote; self.downloadFile(); })
                ])
            ]);
        });
        dom.content(this.fileListBody, [
            entries.length ? dataTable([ _('Name'), _('Type'), _('Size'), _('Actions') ], rows) : E('p', { 'class': 'uu-note' }, _('No structured entries; raw output is shown below.')),
            data.raw ? E('details', {}, [ E('summary', {}, _('Raw directory output')), E('pre', {}, data.raw) ]) : null
        ]);
    },

    uploadFile: function() {
        var self = this, file = this.uploadFile.files && this.uploadFile.files[0], device = this.device();
        if (!device) { this.setMessage(_('Select a device first.'), true); return; }
        if (!file) { this.setMessage(_('Choose a local file first.'), true); return; }
        var remote = this.uploadRemote.value.trim();
        if (!remote) { this.setMessage(_('Enter the remote destination path.'), true); return; }
        if (remote.endsWith('/')) remote += file.name;
        var jobId = '', offset = 0;
        this.uploadMsg.textContent = _('Preparing upload…');
        return invoke(callUploadStart, [ device, remote, file.name, file.size ]).then(function(start) {
            if (!start.ok) throw new Error(start.error);
            jobId = start.job.id;
            var chain = Promise.resolve();
            for (var pos = 0; pos < file.size; pos += CHUNK_SIZE) {
                (function(position) {
                    chain = chain.then(function() {
                        return file.slice(position, position + CHUNK_SIZE).arrayBuffer().then(function(buffer) {
                            return invoke(callUploadChunk, [ jobId, position, arrayBufferToBase64(buffer) ]);
                        }).then(function(result) {
                            if (!result.ok) throw new Error(result.error);
                            self.uploadMsg.textContent = _('Uploading to router:') + ' ' + fmtSize(result.received) + ' / ' + fmtSize(file.size);
                        });
                    });
                })(pos);
            }
            return chain;
        }).then(function() {
            self.uploadMsg.textContent = _('Sending file to remote device…');
            return invoke(callUploadCommit, [ jobId ]);
        }).then(function(result) {
            if (!result.ok) throw new Error(result.error);
            self.uploadMsg.textContent = _('Upload task started:') + ' ' + remote;
            return self.refreshDynamic();
        }).catch(function(error) {
            self.uploadMsg.textContent = _('Upload failed:') + ' ' + error.message;
            self.setMessage(error.message, true);
            if (jobId) invoke(callTransferCancel, [ jobId ]);
        });
    },

    downloadFile: function() {
        var self = this, device = this.device(), remote = this.downloadRemote.value.trim();
        if (!device) { this.setMessage(_('Select a device first.'), true); return; }
        if (!remote) { this.setMessage(_('Enter the remote file path.'), true); return; }
        var jobId = '', filename = remote.split('/').pop() || 'download.bin';
        this.downloadMsg.textContent = _('Starting download…');
        return invoke(callDownloadStart, [ device, remote, filename ]).then(function(result) {
            if (!result.ok) throw new Error(result.error);
            jobId = result.job.id;
            return new Promise(function(resolve, reject) {
                var attempt = 0;
                function pollStat() {
                    attempt++;
                    invoke(callDownloadStat, [ jobId ]).then(function(stat) {
                        if (!stat.ok) return reject(new Error(stat.error));
                        var job = stat.job;
                        if (job.status === 'failed' || job.status === 'cancelled') return reject(new Error(job.error || job.status));
                        if (job.status === 'ready') return resolve(job);
                        self.downloadMsg.textContent = _('Waiting for remote device to send the file…') + ' (' + fmtSize(job.size) + ')';
                        if (attempt > 300) return reject(new Error(_('Timed out waiting for the remote file.')));
                        setTimeout(pollStat, 1000);
                    });
                }
                pollStat();
            });
        }).then(function(job) {
            var chunks = [], offset = 0;
            function nextChunk() {
                return invoke(callDownloadChunk, [ jobId, offset ]).then(function(result) {
                    if (!result.ok) throw new Error(result.error);
                    chunks.push(base64ToBytes(result.data));
                    offset = result.next;
                    self.downloadMsg.textContent = _('Downloading:') + ' ' + fmtSize(offset) + ' / ' + fmtSize(result.size);
                    if (!result.eof) return nextChunk();
                });
            }
            return nextChunk().then(function() {
                var blob = new Blob(chunks, { type: 'application/octet-stream' });
                var url = URL.createObjectURL(blob);
                var link = E('a', { href: url, download: job.local_name || filename });
                document.body.appendChild(link);
                link.click();
                link.parentNode.removeChild(link);
                setTimeout(function() { URL.revokeObjectURL(url); }, 5000);
                self.downloadMsg.textContent = _('Downloaded:') + ' ' + (job.local_name || filename) + ' (' + fmtSize(offset) + ')';
                return invoke(callTransferFinish, [ jobId ]);
            });
        }).then(function() { return self.refreshDynamic(); })
          .catch(function(error) {
            self.downloadMsg.textContent = _('Download failed:') + ' ' + error.message;
            self.setMessage(error.message, true);
            if (jobId) invoke(callTransferCancel, [ jobId ]);
        });
    },

    paintTransfers: function() {
        var self = this, jobs = (this.state.transfers || {}).transfers || [];
        dom.content(this.transfersBody, dataTable([ _('Direction'), _('Remote path'), _('Local name'), _('Size'), _('Status'), _('Actions') ], jobs.map(function(job) {
            return E('tr', {}, [
                cell(job.direction === 'upload' ? _('Upload') : _('Download')),
                cell(job.remote_path), cell(job.local_name), cell(fmtSize(job.size)),
                cell(job.status + (job.error ? ': ' + job.error : '')),
                E('td', {}, [ button(_('Cancel'), 'cbi-button-reset', function() { self.cancelTransfer(job.id); }) ])
            ]);
        }), _('No active transfer jobs.')));
    },

    cancelTransfer: function(id) {
        var self = this;
        return invoke(callTransferCancel, [ id ]).then(function(result) {
            if (!result.ok) self.setMessage(result.error, true);
            return self.refreshDynamic();
        });
    },

    paintHistory: function() {
        var history = (this.state.history || {}).history || [];
        var names = {
            login: _('Login'), terminal: _('Terminal'), portmap: _('Port forwarding'),
            upload: _('Upload'), download: _('Download'), wallpaper: _('Wallpaper')
        };
        var rows = history.slice(0, 80).map(function(event) {
            var detail = event.remote_path || event.target_host || event.account || event.local_name || event.device || '';
            if (event.local_port) detail = '127.0.0.1:' + event.local_port + ' → ' + event.target_host + ':' + event.target_port;
            return E('tr', {}, [
                cell(fmtTime(event.time)), cell(names[event.type] || event.type), cell(event.status),
                cell(event.device || '—'), cell(detail), cell(fmtSize(event.size || 0))
            ]);
        });
        dom.content(this.historyBody, dataTable([ _('Time'), _('Type'), _('Status'), _('Device'), _('Detail'), _('Size') ], rows, _('No history yet.')));
    }
});
