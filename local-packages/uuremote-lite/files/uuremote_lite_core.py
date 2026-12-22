"""Pure helpers for the UU Remote Lite backend and tests."""
import base64
import json
import re


ANSI_RE = re.compile(r'\x1b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))')
BLOCK_CHARS = set(' ▀▄█')
DEVICE_RE = re.compile(r'^[A-Za-z0-9_.-]{1,128}$')
SESSION_RE = re.compile(r'^[A-Za-z0-9_.:-]{1,128}$')
HOST_RE = re.compile(r'^[A-Za-z0-9_.:%\[\]-]{1,253}$')


class InputError(ValueError):
    pass


def strip_ansi(text):
    return ANSI_RE.sub('', text).replace('\r', '')


def validate_device(value):
    value = str(value or '')
    if not DEVICE_RE.fullmatch(value) or value.startswith('-'):
        raise InputError('Invalid device ID')
    return value


def validate_session(value):
    value = str(value or '')
    if not value:
        return ''
    if not SESSION_RE.fullmatch(value) or value.startswith('-'):
        raise InputError('Invalid terminal session ID')
    return value


def validate_port(value):
    try:
        port = int(value)
    except (TypeError, ValueError):
        raise InputError('Invalid port')
    if port < 1 or port > 65535:
        raise InputError('Invalid port')
    return port


def validate_host(value):
    value = str(value or '')
    if not HOST_RE.fullmatch(value) or value.startswith('-'):
        raise InputError('Invalid target host')
    return value


def validate_remote_path(value, allow_empty=False):
    value = str(value or '')
    if not value and allow_empty:
        return value
    if not value or value.startswith('-') or len(value) > 4096:
        raise InputError('Invalid remote path')
    if any(ord(ch) < 32 or ch == '\x7f' for ch in value):
        raise InputError('Invalid remote path')
    return value


def detect_image_mime(data):
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg', 'jpg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png', 'png'
    if len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp', 'webp'
    raise InputError('Expected a readable PNG, JPEG or WebP up to 10 MiB')


def safe_local_name(value, fallback='download.bin'):
    name = str(value or '').replace('\\', '/').rsplit('/', 1)[-1].strip()
    name = re.sub(r'[^A-Za-z0-9._-]+', '_', name)
    name = name.lstrip('.') or fallback
    return name[:160]


def decode_base64_chunk(value):
    if not isinstance(value, str):
        raise InputError('Invalid chunk data')
    try:
        data = base64.b64decode(value, validate=True)
    except Exception:
        raise InputError('Invalid base64 chunk')
    if len(data) > 512 * 1024:
        raise InputError('Chunk is too large')
    return data


def encode_base64_chunk(data):
    return base64.b64encode(data).decode('ascii')


def is_qr_line(line):
    return len(line) >= 20 and any(ch in '█▀▄' for ch in line) and all(ch in BLOCK_CHARS for ch in line)


def extract_qr_groups(text):
    groups, current = [], []
    for raw in strip_ansi(text).split('\n'):
        line = raw.rstrip('\r')
        if is_qr_line(line):
            current.append(line)
        elif current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


def qr_svg_from_lines(lines):
    rows = []
    width = max((len(line) for line in lines), default=0)
    for line in lines:
        top = [1 if ch in '█▀' else 0 for ch in line]
        bottom = [1 if ch in '█▄' else 0 for ch in line]
        top.extend([0] * (width - len(top)))
        bottom.extend([0] * (width - len(bottom)))
        rows.extend((top, bottom))
    if not rows or not width:
        return ''
    if len(rows) > width:
        rows = rows[:width]
    height = len(rows)
    commands = []
    for y, row in enumerate(rows):
        x = 0
        while x < width:
            if row[x] != 0:
                x += 1
                continue
            run = x
            while x < width and row[x] == 0:
                x += 1
            commands.append('M%d %dh%dv1h-%dz' % (run, y, x - run, x - run))
    path = ''.join(commands)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" '
            'shape-rendering="crispEdges"><rect width="%d" height="%d" fill="#fff"/>'
            '<path d="%s" fill="#000"/></svg>') % (width, height, width, height, path)


def extract_qr_svg(text):
    groups = extract_qr_groups(text)
    if not groups:
        return ''
    # The login client redraws the QR code when it expires; keep the newest block.
    return qr_svg_from_lines(groups[-1])


def parse_json_lines(raw):
    items = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or not line.startswith('{'):
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            items.append(item)
    return items


def parse_devices(raw):
    devices, seen = [], set()
    for item in parse_json_lines(raw):
        device = item.get('device') or item.get('device_id') or item.get('id')
        if not device or device in seen:
            continue
        seen.add(device)
        name = item.get('name') or item.get('device_name') or item.get('alias') or device
        devices.append({'device': str(device), 'name': str(name)})
    return devices


def parse_sessions(raw):
    sessions, used = [], set()
    for item in parse_json_lines(raw):
        value = item.get('session_id', item.get('id', item.get('session')))
        if value is None and isinstance(item.get('data'), dict):
            value = item['data'].get('session_id', item['data'].get('id'))
        if value is None:
            continue
        sid = str(value)
        if sid in used:
            continue
        used.add(sid)
        title = item.get('name') or item.get('title') or item.get('device_name') or ''
        sessions.append({'id': sid, 'label': str(title or sid)})
    if not sessions:
        for line in strip_ansi(raw).splitlines():
            line = line.strip()
            if not line or line.startswith('['):
                continue
            match = re.match(r'^(?:session\s*)?(\d+)(?:\s*[: ]\s*(.*))?$', line, re.I)
            if match:
                sid = match.group(1)
                if sid not in used:
                    used.add(sid)
                    sessions.append({'id': sid, 'label': (match.group(2) or sid).strip()})
    return sessions


def parse_file_entries(raw):
    entries = []
    for item in parse_json_lines(raw):
        name = item.get('name') or item.get('file') or item.get('filename')
        if not name:
            continue
        entries.append({
            'name': str(name),
            'type': str(item.get('type') or item.get('kind') or ('dir' if item.get('is_dir') else 'file')),
            'size': item.get('size'),
            'raw': item,
        })
    return entries


def public_config(config):
    if not isinstance(config, dict):
        return {'logged_in': False}
    tok = config.get('token')
    return {
        'logged_in': bool(isinstance(tok, str) and tok.strip()),
        'account_name': config.get('account_name') or config.get('account') or '',
        'user_id': config.get('user_id') or '',
        'device_id': config.get('device_id') or '',
        'client_id': config.get('client_id') or '',
    }


def line_tail(text, limit=4000):
    text = strip_ansi(text or '')
    return text[-limit:]
