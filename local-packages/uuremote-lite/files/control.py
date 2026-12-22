#!/usr/bin/env python3
"""UU Remote Lite control daemon.

Owns the short-lived CLI jobs (login, terminal gateway, port maps, file
transfers) and exposes a small JSON-RPC socket to the LuCI rpcd plugin.
"""
import base64
import codecs
import datetime
import grp
import hashlib
import json
import logging
import os
from pathlib import Path
import pty
import pwd
import select
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import threading
import time
import uuid

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import uuremote_lite_core as core

STATE_DIR = Path(os.environ.get('UUREMOTE_STATE_DIR', '/var/run/uuremote-lite'))
CONFIG_DIR = Path(os.environ.get('UUREMOTE_CONFIG_DIR', '/etc/uuremote-lite'))
CONFIG_FILE = CONFIG_DIR / 'config.json'
HISTORY_DIR = Path(os.environ.get('UUREMOTE_HISTORY_DIR', '/etc/uuremote-lite-state'))
HISTORY_FILE = HISTORY_DIR / 'history.json'
SOCKET_PATH = Path(os.environ.get('UUREMOTE_SOCKET', '/var/run/uuremote-lite/control.sock'))
PROXY_PORT = int(os.environ.get('UUREMOTE_PROXY_PORT', '7801'))
BIN = os.environ.get('UUREMOTE_BIN', '/usr/bin/uuremote-lite')
TTYD = os.environ.get('UUREMOTE_TTYD', '/usr/bin/ttyd')
HOST_INIT = os.environ.get('UUREMOTE_INIT', '/etc/init.d/uuremote-lite')
MAX_UPLOAD = int(os.environ.get('UUREMOTE_MAX_UPLOAD', str(256 * 1024 * 1024)))
CHUNK_SIZE = 32768
MAX_HISTORY = 200
TRANSFER_TTL = 3600
MAX_WALLPAPER = 10 * 1024 * 1024
WALLPAPER_DIR = Path(os.environ.get('UUREMOTE_WALLPAPER_DIR', '/etc/uuremote-lite-wallpapers'))
WALLPAPER_META = HISTORY_DIR / 'wallpaper.json'
WALLPAPER_PENDING = WALLPAPER_DIR / '.pending'
WALLPAPER_EXTENSIONS = ('jpg', 'jpeg', 'png', 'webp')
AUTH_FIELDS = {'token', 'csrf', 'csrf_token', 'refresh_token', 'nrd_access_token',
               'nrd_csrf_access_token', 'user_id', 'account_name'}

LOG = logging.getLogger('uuremote-control')


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def tail_lines(text, limit=20):
    lines = (text or '').splitlines()
    return '\n'.join(lines[-limit:])[-4000:]


class ControlDaemon:
    def __init__(self):
        self.lock = threading.RLock()
        self.portmaps = {}
        self.terminals = {}
        self.transfers = {}
        self.terminal_tokens = {}
        self.history = []
        self.login_pid = None
        self.login_fd = None
        self.login_generation = 0
        self.login_text = ''
        self.login_state = 'idle'
        self.login_message = ''
        self.login_qr_svg = ''
        self.login_started_at = None
        self.login_updated_at = None
        self.login_cancelled = False
        self.wallpaper_stage = None
        self.wallpaper_pending = None
        self.wallpaper_apply_job = None
        self.wallpaper_meta = {}
        try:
            self.uid = pwd.getpwnam('nobody').pw_uid
            self.gid = grp.getgrnam('nogroup').gr_gid
        except KeyError:
            self.uid, self.gid = 65534, 65534
        self.ensure_dirs()
        self.load_history()
        self.wallpaper_meta = self.load_wallpaper_meta()
        try:
            WALLPAPER_PENDING.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass
        self.login_backup = HISTORY_DIR / 'config.pre-relogin.json'
        if self.login_backup.exists() and not core.public_config(self.read_config()).get('logged_in'):
            if self.restore_relogin_backup():
                threading.Thread(target=self._restart_host, daemon=True).start()

    # ---------- basic setup ----------
    def ensure_dirs(self):
        STATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o711)
        os.chmod(STATE_DIR, 0o711)
        (STATE_DIR / 'transfer').mkdir(mode=0o711, exist_ok=True)
        os.chmod(STATE_DIR / 'transfer', 0o711)
        HISTORY_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(HISTORY_DIR, 0o700)
        WALLPAPER_DIR.mkdir(parents=True, exist_ok=True, mode=0o711)
        os.chown(WALLPAPER_DIR, 0, 0)
        os.chmod(WALLPAPER_DIR, 0o711)
        CONFIG_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chown(CONFIG_DIR, self.uid, self.gid)
        except OSError:
            pass
        os.chmod(CONFIG_DIR, 0o700)
        if CONFIG_FILE.exists() and not CONFIG_FILE.is_symlink():
            try:
                os.chown(CONFIG_FILE, self.uid, self.gid)
                os.chmod(CONFIG_FILE, 0o600)
            except OSError:
                pass

    def load_history(self):
        try:
            data = json.loads(HISTORY_FILE.read_text())
            if isinstance(data, list):
                self.history = [item for item in data if isinstance(item, dict)][-MAX_HISTORY:]
        except (OSError, ValueError):
            self.history = []

    def save_history(self):
        try:
            HISTORY_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = HISTORY_FILE.with_suffix('.tmp')
            tmp.write_text(json.dumps(self.history[-MAX_HISTORY:], indent=2))
            os.chmod(tmp, 0o600)
            os.replace(tmp, HISTORY_FILE)
        except OSError as exc:
            LOG.warning('cannot save history: %s', exc)

    def record(self, event_id, kind, status, **fields):
        event = {
            'id': event_id,
            'time': utcnow(),
            'type': kind,
            'status': status,
        }
        event.update(fields)
        with self.lock:
            for idx, old in enumerate(self.history):
                if old.get('id') == event_id:
                    self.history[idx] = event
                    break
            else:
                self.history.append(event)
            self.history = self.history[-MAX_HISTORY:]
            self.save_history()
        return event

    def read_config(self):
        try:
            data = json.loads(CONFIG_FILE.read_text())
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def cli_env(self):
        env = {
            'HOME': str(CONFIG_DIR),
            'UU_CONFIG': str(CONFIG_FILE),
            'SHELL': '/bin/ash',
            'PATH': '/usr/sbin:/usr/bin:/sbin:/bin',
            'TERM': 'xterm-256color',
            'LANG': 'C.UTF-8',
        }
        if 'TZ' in os.environ:
            env['TZ'] = os.environ['TZ']
        return env

    def nobody_kwargs(self):
        return {'user': self.uid, 'group': self.gid, 'extra_groups': [], 'start_new_session': True}

    def command_missing(self, path):
        return not os.path.isfile(path) or not os.access(path, os.X_OK)

    # ---------- processes ----------
    def run_cli(self, args, timeout=20):
        if self.command_missing(BIN):
            return {'rc': 127, 'out': '', 'err': 'uuremote-lite is not installed'}
        try:
            proc = subprocess.Popen([BIN] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, env=self.cli_env(), **self.nobody_kwargs())
        except OSError as exc:
            return {'rc': 127, 'out': '', 'err': str(exc)}
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except OSError:
                pass
            try:
                out, err = proc.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                out, err = proc.communicate()
            return {'rc': 124, 'out': out or '', 'err': (err or '') + '\nTimed out'}
        return {'rc': proc.returncode, 'out': out or '', 'err': err or ''}

    def spawn_reader(self, proc, job):
        def read():
            try:
                for line in iter(proc.stdout.readline, ''):
                    if not line:
                        break
                    with self.lock:
                        job['output'] = (job.get('output', '') + line)[-8000:]
                        if 'Listening on ' in line:
                            job['listener'] = line.strip()
            except (OSError, ValueError):
                pass
            finally:
                try:
                    proc.stdout.close()
                except OSError:
                    pass
        thread = threading.Thread(target=read, daemon=True)
        thread.start()
        return thread

    def terminate_process(self, job, timeout=3):
        proc = job.get('proc')
        if not proc:
            return
        job['stop_requested'] = True
        if proc.poll() is not None:
            return
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except OSError:
            try:
                proc.terminate()
            except OSError:
                pass

        def force():
            deadline = time.time() + timeout
            while time.time() < deadline:
                if proc.poll() is not None:
                    return
                time.sleep(0.1)
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    try:
                        proc.kill()
                    except OSError:
                        pass
        threading.Thread(target=force, daemon=True).start()

    # ---------- host service ----------
    def host_running(self):
        try:
            for entry in os.listdir('/proc'):
                if not entry.isdigit():
                    continue
                try:
                    raw = Path('/proc', entry, 'cmdline').read_bytes()
                except OSError:
                    continue
                argv = [part.decode('utf-8', 'replace') for part in raw.split(b'\0') if part]
                if argv and os.path.basename(argv[0]) == 'uuremote-lite' and 'host' in argv[1:]:
                    return int(entry)
        except OSError:
            pass
        return None

    def host_enabled(self):
        try:
            proc = subprocess.run(['uci', '-q', 'get', 'uuremote-lite.main.host_enabled'],
                                  text=True, capture_output=True, timeout=5)
            if proc.returncode == 0:
                return proc.stdout.strip() != '0'
        except (OSError, subprocess.SubprocessError):
            pass
        return True

    def run_host_init(self, action):
        if self.command_missing(HOST_INIT):
            return {'ok': False, 'error': 'host init script unavailable'}
        try:
            proc = subprocess.run([HOST_INIT, action], text=True, capture_output=True, timeout=25)
            err = tail_lines(proc.stderr or proc.stdout)
            if proc.returncode != 0:
                return {'ok': False, 'error': err or ('exit %s' % proc.returncode)}
            return {'ok': True}
        except (OSError, subprocess.SubprocessError) as exc:
            return {'ok': False, 'error': str(exc)}

    def host_status(self):
        pid = self.host_running()
        return {'running': pid is not None, 'pid': pid, 'enabled': self.host_enabled()}

    def max_upload_bytes(self):
        try:
            proc = subprocess.run(['uci', '-q', 'get', 'uuremote-lite.main.max_transfer_mb'],
                                  text=True, capture_output=True, timeout=5)
            if proc.returncode == 0 and proc.stdout.strip():
                mib = int(proc.stdout.strip())
                if 1 <= mib <= 4096:
                    return mib * 1024 * 1024
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        return MAX_UPLOAD

    def set_host_enabled(self, enabled):
        try:
            subprocess.run(['uci', 'set', 'uuremote-lite.main.host_enabled=%d' % (1 if enabled else 0)],
                           text=True, capture_output=True, timeout=5, check=True)
            subprocess.run(['uci', 'commit', 'uuremote-lite'], text=True, capture_output=True,
                           timeout=5, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            return {'ok': False, 'error': 'cannot update UCI: %s' % exc}
        result = self.run_host_init('start' if enabled else 'stop')
        result['host'] = self.host_status()
        return result

    # ---------- login ----------
    def prepare_relogin(self):
        config = self.read_config()
        if not core.public_config(config).get('logged_in'):
            return
        try:
            self.login_backup.write_text(json.dumps(config))
            os.chmod(self.login_backup, 0o600)
            identity = {field: value for field, value in config.items() if field not in AUTH_FIELDS}
            CONFIG_FILE.write_text(json.dumps(identity))
            os.chown(CONFIG_FILE, self.uid, self.gid)
            os.chmod(CONFIG_FILE, 0o600)
        except OSError as exc:
            LOG.warning('cannot prepare re-login config: %s', exc)

    def restore_relogin_backup(self):
        try:
            if not self.login_backup.exists():
                return False
            data = json.loads(self.login_backup.read_text())
            if not isinstance(data, dict):
                return False
            CONFIG_FILE.write_text(json.dumps(data))
            os.chown(CONFIG_FILE, self.uid, self.gid)
            os.chmod(CONFIG_FILE, 0o600)
            self.login_backup.unlink()
            return True
        except (OSError, ValueError) as exc:
            LOG.warning('cannot restore previous login config: %s', exc)
            return False

    def clear_relogin_backup(self):
        try:
            self.login_backup.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass

    def _reset_login_state(self, state, message):
        self.login_state = state
        self.login_message = message
        self.login_qr_svg = ''
        self.login_started_at = utcnow()
        self.login_updated_at = utcnow()
        self.login_text = ''

    def _stop_login_locked(self):
        self.login_generation += 1
        self.login_cancelled = True
        pid, fd = self.login_pid, self.login_fd
        if pid:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
            deadline = time.time() + 2
            while time.time() < deadline:
                try:
                    done, _ = os.waitpid(pid, os.WNOHANG)
                except OSError:
                    done = pid
                if done:
                    break
                time.sleep(0.05)
            else:
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
                try:
                    os.waitpid(pid, 0)
                except OSError:
                    pass
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        self.login_pid = None
        self.login_fd = None

    def login_snapshot(self, include_qr=True):
        with self.lock:
            login = {
                'state': self.login_state,
                'message': self.login_message,
                'updated_at': self.login_updated_at,
                'started_at': self.login_started_at,
            }
            if include_qr:
                login['qr_svg'] = self.login_qr_svg
            config = core.public_config(self.read_config())
        return {'ok': True, 'login': login, 'config': config}

    def start_login(self, restart=False):
        with self.lock:
            if self.login_pid and not restart:
                return self.login_snapshot()
            if restart or self.login_pid:
                self._stop_login_locked()
                if restart:
                    self.run_host_init('stop')
                    self.prepare_relogin()
            self.login_cancelled = False
            self._reset_login_state('waiting', '等待手机扫码登录')
            self.login_message = '等待手机扫码登录'
            self.ensure_dirs()
            if self.command_missing(BIN):
                self.restore_relogin_backup()
                self.login_state = 'failed'
                self.login_message = 'uuremote-lite 未安装'
                return self.login_snapshot()
            try:
                pid, fd = pty.fork()
            except OSError as exc:
                self.restore_relogin_backup()
                self.login_state = 'failed'
                self.login_message = '无法创建登录终端：%s' % exc
                return self.login_snapshot()
            if pid == 0:
                try:
                    os.setgroups([])
                    os.setgid(self.gid)
                    os.setuid(self.uid)
                    os.chdir(str(CONFIG_DIR))
                    env = self.cli_env()
                    os.execve(BIN, [BIN, 'login', '--no-gui'], env)
                except BaseException as exc:
                    os.write(2, ('login exec failed: %s\n' % exc).encode())
                os._exit(127)
            self.login_pid = pid
            self.login_fd = fd
            self.login_started_at = utcnow()
            self.login_updated_at = self.login_started_at
            os.set_blocking(fd, False)
            generation = self.login_generation
            threading.Thread(target=self._login_reader, args=(fd, pid, generation), daemon=True).start()
            return self.login_snapshot()

    def _update_login_text(self, chunk):
        self.login_text = (self.login_text + chunk)[-65536:]
        svg = core.extract_qr_svg(self.login_text)
        if svg:
            self.login_qr_svg = svg
        clean = core.strip_ansi(self.login_text)
        lower = clean.lower()
        if '(confirmed' in lower or 'confirmed, completing login' in lower:
            self.login_state = 'confirmed'
            self.login_message = '已在手机确认，正在完成登录'
        elif '(scanned' in lower or 'scanned, confirm' in lower:
            self.login_state = 'scanned'
            self.login_message = '已扫码，请在手机确认登录'
        elif 'qr code expired' in lower:
            self.login_message = '二维码已过期，正在刷新'
        elif 'sign-in failed' in lower or 'sign in failed' in lower:
            self.login_message = '登录失败'
        self.login_updated_at = utcnow()

    def _login_reader(self, fd, pid, generation):
        rc = -1
        decoder = codecs.getincrementaldecoder('utf-8')('replace')
        try:
            while True:
                try:
                    ready, _, _ = select.select([fd], [], [], 0.25)
                except (OSError, ValueError):
                    break
                if ready:
                    try:
                        data = os.read(fd, 8192)
                    except BlockingIOError:
                        data = b''
                    except OSError:
                        break
                    if not data:
                        break
                    chunk = decoder.decode(data)
                    with self.lock:
                        if generation != self.login_generation:
                            return
                        self._update_login_text(chunk)
                else:
                    with self.lock:
                        if generation != self.login_generation:
                            return
                    try:
                        done, status = os.waitpid(pid, os.WNOHANG)
                    except ChildProcessError:
                        done, status = pid, 0
                    if done:
                        rc = os.waitstatus_to_exitcode(status)
                        break
        finally:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                done, status = os.waitpid(pid, 0)
                if done:
                    rc = os.waitstatus_to_exitcode(status)
            except (ChildProcessError, OSError):
                pass
            with self.lock:
                if generation != self.login_generation:
                    return
                self.login_pid = None
                self.login_fd = None
                config = core.public_config(self.read_config())
                if self.login_cancelled:
                    self.login_state = 'cancelled'
                    self.login_message = '已取消登录'
                elif rc == 0 and config.get('logged_in'):
                    self.login_state = 'success'
                    self.clear_relogin_backup()
                    account = config.get('account_name') or config.get('user_id') or ''
                    self.login_message = ('登录成功：' + account) if account else '登录成功'
                    self.record('login-' + uuid.uuid4().hex[:10], 'login', 'success',
                                account=account, message='')
                    threading.Thread(target=self._restart_host, daemon=True).start()
                else:
                    restored = self.restore_relogin_backup()
                    self.login_state = 'failed'
                    text = core.strip_ansi(self.login_text)
                    lines = [line.strip() for line in text.splitlines()
                             if line.strip() and not core.is_qr_line(line)]
                    self.login_message = (lines[-1][:240] if lines else '登录失败（退出码 %s）' % rc)
                    if restored:
                        self.login_message += '；已恢复原登录配置'
                        threading.Thread(target=self._restart_host, daemon=True).start()
                    self.record('login-' + uuid.uuid4().hex[:10], 'login', 'failed',
                                message=self.login_message)
                self.login_updated_at = utcnow()

    def _restart_host(self):
        if self.host_enabled():
            time.sleep(0.2)
            self.run_host_init('restart')

    # ---------- viewer commands ----------
    def require_login(self):
        if not core.public_config(self.read_config()).get('logged_in'):
            return '尚未登录 UU 远程'
        return None

    def list_devices(self):
        err = self.require_login()
        if err:
            return {'ok': False, 'error': err}
        result = self.run_cli(['devices'], timeout=20)
        if result['rc'] != 0:
            return {'ok': False, 'error': tail_lines(result['err'] or result['out']) or 'devices failed'}
        return {'ok': True, 'devices': core.parse_devices(result['out']), 'raw': result['out']}

    def list_terminals(self, device):
        try:
            device = core.validate_device(device)
        except core.InputError as exc:
            return {'ok': False, 'error': str(exc)}
        err = self.require_login()
        if err:
            return {'ok': False, 'error': err}
        result = self.run_cli(['terminals', device], timeout=20)
        if result['rc'] != 0:
            return {'ok': False, 'error': tail_lines(result['err'] or result['out']) or 'terminals failed'}
        return {'ok': True, 'sessions': core.parse_sessions(result['out']),
                'raw': result['out'], 'device': device}

    def list_files(self, device, path):
        try:
            device = core.validate_device(device)
            path = core.validate_remote_path(path)
        except core.InputError as exc:
            return {'ok': False, 'error': str(exc)}
        err = self.require_login()
        if err:
            return {'ok': False, 'error': err}
        result = self.run_cli(['files', device, 'ls', path], timeout=30)
        if result['rc'] != 0:
            return {'ok': False, 'error': tail_lines(result['err'] or result['out']) or 'ls failed'}
        return {'ok': True, 'entries': core.parse_file_entries(result['out']),
                'raw': result['out'], 'device': device, 'path': path}

    # ---------- port forwarding ----------
    def public_portmap(self, job):
        return {field: job.get(field) for field in (
            'id', 'device', 'local_port', 'target_host', 'target_port', 'mode',
            'status', 'started_at', 'ended_at', 'listener', 'exit_code')} | {
            'output_tail': tail_lines(job.get('output', ''), 6)}

    def portmap_start(self, args):
        try:
            device = core.validate_device(args.get('device'))
            local_port = core.validate_port(args.get('local_port'))
            target_host = core.validate_host(args.get('target_host'))
            target_port = core.validate_port(args.get('target_port'))
            mode = str(args.get('mode') or 'standard')
            if mode not in ('standard', 'tls443', 'udp'):
                raise core.InputError('Invalid forwarding mode')
        except core.InputError as exc:
            return {'ok': False, 'error': str(exc)}
        err = self.require_login()
        if err:
            return {'ok': False, 'error': err}
        with self.lock:
            now = utcnow()
            for job in self.portmaps.values():
                if job.get('status') in ('running', 'starting') and job.get('local_port') == local_port:
                    return {'ok': False, 'error': '该本地端口已有转发任务'}
            job = {
                'id': uuid.uuid4().hex[:12], 'device': device, 'local_port': local_port,
                'target_host': target_host, 'target_port': target_port, 'mode': mode,
                'status': 'running', 'started_at': now, 'ended_at': None,
                'output': '', 'listener': '127.0.0.1:%d' % local_port,
            }
            subcmd = {'standard': 'portmap', 'tls443': 'portmap-tls443', 'udp': 'portmap-udp'}[mode]
            try:
                proc = subprocess.Popen(
                    [BIN, subcmd, device, str(local_port), target_host, str(target_port)],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                    env=self.cli_env(), **self.nobody_kwargs())
            except OSError as exc:
                return {'ok': False, 'error': str(exc)}
            job['proc'] = proc
            self.portmaps[job['id']] = job
            self.record(job['id'], 'portmap', 'running', device=device,
                        local_port=local_port, target_host=target_host, target_port=target_port,
                        mode=mode, listener='127.0.0.1:%d' % local_port)
        self.spawn_reader(proc, job)
        threading.Thread(target=self._portmap_watcher, args=(job,), daemon=True).start()
        return {'ok': True, 'job': self.public_portmap(job)}

    def _portmap_watcher(self, job):
        proc = job['proc']
        rc = proc.wait()
        with self.lock:
            job['exit_code'] = rc
            job['ended_at'] = utcnow()
            if job.get('stop_requested'):
                job['status'] = 'stopped'
            elif rc == 0:
                job['status'] = 'done'
            else:
                job['status'] = 'failed'
            self.record(job['id'], 'portmap', job['status'], device=job['device'],
                        local_port=job['local_port'], target_host=job['target_host'],
                        target_port=job['target_port'], mode=job['mode'],
                        message=tail_lines(job.get('output', ''), 4))

    def portmap_stop(self, job_id):
        with self.lock:
            job = self.portmaps.get(str(job_id or ''))
            if not job:
                return {'ok': False, 'error': '转发任务不存在'}
            if job.get('status') in ('running', 'starting'):
                self.terminate_process(job)
                job['status'] = 'stopping'
        return {'ok': True, 'job': self.public_portmap(job)}

    def portmap_list(self):
        with self.lock:
            return [self.public_portmap(job) for job in self.portmaps.values()]

    # ---------- terminal gateway ----------
    def allocate_port(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        sock.close()
        return port

    def public_terminal(self, job):
        return {field: job.get(field) for field in (
            'id', 'device', 'session_id', 'status', 'started_at', 'ended_at',
            'url', 'exit_code')} | {
            'output_tail': tail_lines(job.get('output', ''), 6)}

    def terminal_start(self, args):
        try:
            device = core.validate_device(args.get('device'))
            session = core.validate_session(args.get('session_id'))
        except core.InputError as exc:
            return {'ok': False, 'error': str(exc)}
        err = self.require_login()
        if err:
            return {'ok': False, 'error': err}
        if self.command_missing(TTYD):
            return {'ok': False, 'error': 'ttyd 未安装'}
        if self.command_missing(BIN):
            return {'ok': False, 'error': 'uuremote-lite 未安装'}
        port = self.allocate_port()
        tok = uuid.uuid4().hex + uuid.uuid4().hex
        base = '/uuremote-term/' + tok
        command = [TTYD, '-i', '127.0.0.1', '-p', str(port), '-b', base, '-W',
                   '-u', str(self.uid), '-g', str(self.gid), '-q', BIN, 'terminal', device]
        if session:
            command.append(session)
        try:
            proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, bufsize=1, env=self.cli_env())
        except OSError as exc:
            return {'ok': False, 'error': str(exc)}
        job = {
            'id': uuid.uuid4().hex[:12], 'device': device, 'session_id': session,
            'status': 'running', 'started_at': utcnow(), 'ended_at': None,
            'url': base + '/', 'output': '', 'proc': proc, 'token': tok,
        }
        with self.lock:
            self.terminals[job['id']] = job
            self.terminal_tokens[tok] = {'port': port, 'id': job['id']}
            self.record(job['id'], 'terminal', 'running', device=device,
                        session_id=session, url=job['url'])
        self.spawn_reader(proc, job)
        threading.Thread(target=self._terminal_watcher, args=(job,), daemon=True).start()
        return {'ok': True, 'job': self.public_terminal(job)}

    def _terminal_watcher(self, job):
        rc = job['proc'].wait()
        with self.lock:
            job['exit_code'] = rc
            job['ended_at'] = utcnow()
            if job.get('stop_requested'):
                job['status'] = 'stopped'
            elif rc == 0:
                job['status'] = 'exited'
            else:
                job['status'] = 'failed'
            self.terminal_tokens.pop(job.get('token'), None)
            self.record(job['id'], 'terminal', job['status'], device=job['device'],
                        session_id=job.get('session_id') or '', message=tail_lines(job.get('output', ''), 4))

    def terminal_stop(self, job_id):
        with self.lock:
            job = self.terminals.get(str(job_id or ''))
            if not job:
                return {'ok': False, 'error': '终端任务不存在'}
            if job.get('status') == 'running':
                self.terminate_process(job)
                job['status'] = 'stopping'
        return {'ok': True, 'job': self.public_terminal(job)}

    def terminal_list(self):
        with self.lock:
            return [self.public_terminal(job) for job in self.terminals.values()]

    def terminal_port(self, token):
        with self.lock:
            entry = self.terminal_tokens.get(token)
            return entry['port'] if entry else None

    # ---------- file transfers ----------
    def public_transfer(self, job):
        result = {field: job.get(field) for field in (
            'id', 'direction', 'device', 'remote_path', 'local_name', 'size',
            'received', 'status', 'started_at', 'ended_at', 'exit_code', 'error')}
        result['output_tail'] = tail_lines(job.get('output', ''), 4)
        return result

    def transfer_list(self):
        with self.lock:
            return [self.public_transfer(job) for job in self.transfers.values()]

    def transfer_dir(self, job):
        base = (STATE_DIR / 'transfer').resolve()
        path = Path(job['dir']).resolve()
        if path.parent != base:
            raise core.InputError('Invalid transfer path')
        return path

    def cleanup_transfer(self, job):
        try:
            shutil.rmtree(self.transfer_dir(job), ignore_errors=True)
        except Exception:
            pass

    def upload_start(self, args):
        try:
            device = core.validate_device(args.get('device'))
            remote_path = core.validate_remote_path(args.get('remote_path'))
            filename = core.safe_local_name(args.get('filename'), 'upload.bin')
            size = int(args.get('size'))
            if size < 0 or size > self.max_upload_bytes():
                raise core.InputError('文件为空或超过大小限制')
        except (core.InputError, TypeError, ValueError) as exc:
            return {'ok': False, 'error': str(exc)}
        err = self.require_login()
        if err:
            return {'ok': False, 'error': err}
        with self.lock:
            job_id = uuid.uuid4().hex[:12]
            directory = STATE_DIR / 'transfer' / job_id
            directory.mkdir(mode=0o700)
            local_path = directory / filename
            local_path.touch(mode=0o600)
            job = {
                'id': job_id, 'direction': 'upload', 'device': device,
                'remote_path': remote_path, 'local_name': filename, 'size': size,
                'received': 0, 'local_path': str(local_path), 'dir': str(directory),
                'status': 'uploading', 'started_at': utcnow(), 'ended_at': None,
                'output': '',
            }
            self.transfers[job_id] = job
        return {'ok': True, 'job': self.public_transfer(job), 'chunk_size': CHUNK_SIZE}

    def upload_chunk(self, args):
        try:
            job_id = str(args.get('id') or '')
            offset = int(args.get('offset'))
            data = core.decode_base64_chunk(args.get('data'))
        except (core.InputError, TypeError, ValueError) as exc:
            return {'ok': False, 'error': str(exc)}
        with self.lock:
            job = self.transfers.get(job_id)
            if not job or job.get('direction') != 'upload' or job.get('status') != 'uploading':
                return {'ok': False, 'error': '上传任务不存在或已结束'}
            if offset != job['received'] or offset + len(data) > job['size']:
                return {'ok': False, 'error': '上传分块顺序或大小错误'}
            path = self.transfer_dir(job) / job['local_name']
            with open(path, 'ab') as handle:
                handle.write(data)
            os.chmod(path, 0o600)
            job['received'] += len(data)
            return {'ok': True, 'received': job['received'], 'size': job['size']}

    def upload_commit(self, args):
        job_id = str(args.get('id') or '')
        with self.lock:
            job = self.transfers.get(job_id)
            if not job or job.get('direction') != 'upload' or job.get('status') != 'uploading':
                return {'ok': False, 'error': '上传任务不存在或已结束'}
            if job['received'] != job['size']:
                return {'ok': False, 'error': '上传尚未完成'}
            directory = self.transfer_dir(job)
            local_path = directory / job['local_name']
            try:
                os.chown(directory, self.uid, self.gid)
                os.chmod(directory, 0o700)
                os.chown(local_path, self.uid, self.gid)
                os.chmod(local_path, 0o600)
                proc = subprocess.Popen(
                    [BIN, 'files', job['device'], 'put', str(local_path), job['remote_path']],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                    env=self.cli_env(), **self.nobody_kwargs())
            except OSError as exc:
                job['status'] = 'failed'
                job['error'] = str(exc)
                return {'ok': False, 'error': str(exc)}
            job['proc'] = proc
            job['status'] = 'running'
            job['received'] = job['size']
            self.record(job['id'], 'upload', 'running', device=job['device'],
                        remote_path=job['remote_path'], size=job['size'], local_name=job['local_name'])
        self.spawn_reader(proc, job)
        threading.Thread(target=self._transfer_watcher, args=(job,), daemon=True).start()
        return {'ok': True, 'job': self.public_transfer(job)}

    def download_start(self, args):
        try:
            device = core.validate_device(args.get('device'))
            remote_path = core.validate_remote_path(args.get('remote_path'))
            filename = core.safe_local_name(args.get('filename') or remote_path.rstrip('/').rsplit('/', 1)[-1],
                                            'download.bin')
        except core.InputError as exc:
            return {'ok': False, 'error': str(exc)}
        err = self.require_login()
        if err:
            return {'ok': False, 'error': err}
        if self.command_missing(BIN):
            return {'ok': False, 'error': 'uuremote-lite 未安装'}
        with self.lock:
            job_id = uuid.uuid4().hex[:12]
            directory = STATE_DIR / 'transfer' / job_id
            directory.mkdir(mode=0o700)
            local_path = directory / filename
            try:
                os.chown(directory, self.uid, self.gid)
                proc = subprocess.Popen(
                    [BIN, 'files', device, 'get', remote_path, str(local_path)],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                    env=self.cli_env(), **self.nobody_kwargs())
            except OSError as exc:
                shutil.rmtree(directory, ignore_errors=True)
                return {'ok': False, 'error': str(exc)}
            job = {
                'id': job_id, 'direction': 'download', 'device': device,
                'remote_path': remote_path, 'local_name': filename, 'local_path': str(local_path),
                'dir': str(directory), 'size': 0, 'status': 'running',
                'started_at': utcnow(), 'ended_at': None, 'output': '', 'proc': proc,
            }
            self.transfers[job_id] = job
            self.record(job['id'], 'download', 'running', device=device,
                        remote_path=remote_path, local_name=filename)
        self.spawn_reader(proc, job)
        threading.Thread(target=self._transfer_watcher, args=(job,), daemon=True).start()
        return {'ok': True, 'job': self.public_transfer(job)}

    def _transfer_watcher(self, job):
        rc = job['proc'].wait()
        with self.lock:
            job['exit_code'] = rc
            job['ended_at'] = utcnow()
            if job.get('stop_requested'):
                job['status'] = 'cancelled'
            elif rc == 0:
                if job['direction'] == 'download':
                    try:
                        size = os.stat(job['local_path']).st_size
                    except OSError as exc:
                        job['status'] = 'failed'
                        job['error'] = '下载文件不可读：%s' % exc
                    else:
                        job['size'] = size
                        job['status'] = 'ready'
                else:
                    job['status'] = 'done'
            else:
                job['status'] = 'failed'
                job['error'] = tail_lines(job.get('output', '') or ('exit %s' % rc), 4)
            self.record(job['id'], job['direction'], job['status'], device=job['device'],
                        remote_path=job['remote_path'], local_name=job['local_name'],
                        size=job.get('size', 0), message=job.get('error', ''))
            if job['direction'] == 'upload' and job.get('status') in ('done', 'failed', 'cancelled'):
                self.cleanup_transfer(job)

    def transfer_stat(self, args):
        job_id = str(args.get('id') or '')
        with self.lock:
            job = self.transfers.get(job_id)
            if not job:
                return {'ok': False, 'error': '传输任务不存在'}
            return {'ok': True, 'job': self.public_transfer(job)}

    def download_chunk(self, args):
        try:
            job_id = str(args.get('id') or '')
            offset = int(args.get('offset'))
        except (TypeError, ValueError):
            return {'ok': False, 'error': 'Invalid offset'}
        with self.lock:
            job = self.transfers.get(job_id)
            if not job or job.get('direction') != 'download' or job.get('status') != 'ready':
                return {'ok': False, 'error': '下载文件尚未就绪'}
            if offset < 0 or offset > job['size']:
                return {'ok': False, 'error': 'Invalid offset'}
            try:
                with open(job['local_path'], 'rb') as handle:
                    handle.seek(offset)
                    data = handle.read(CHUNK_SIZE)
            except OSError as exc:
                return {'ok': False, 'error': str(exc)}
            return {'ok': True, 'data': core.encode_base64_chunk(data),
                    'next': offset + len(data), 'size': job['size'],
                    'eof': offset + len(data) >= job['size']}

    def transfer_finish(self, args):
        job_id = str(args.get('id') or '')
        with self.lock:
            job = self.transfers.get(job_id)
            if not job:
                return {'ok': True}
            if job.get('proc') and job['proc'].poll() is None:
                return {'ok': False, 'error': '传输仍在进行'}
            self.cleanup_transfer(job)
            self.transfers.pop(job_id, None)
        return {'ok': True}

    def transfer_cancel(self, args):
        job_id = str(args.get('id') or '')
        with self.lock:
            job = self.transfers.get(job_id)
            if not job:
                return {'ok': False, 'error': '传输任务不存在'}
            if job.get('proc'):
                self.terminate_process(job)
            job['status'] = 'cancelled'
            job['ended_at'] = utcnow()
            self.cleanup_transfer(job)
        return {'ok': True}

    def history_list(self):
        with self.lock:
            return {'ok': True, 'history': list(reversed(self.history))}

    def history_clear(self):
        with self.lock:
            self.history = []
            self.save_history()
        return {'ok': True}

    # ---------- device wallpaper ----------
    def load_wallpaper_meta(self):
        try:
            data = json.loads(WALLPAPER_META.read_text())
            if not isinstance(data, dict):
                return {}
            name = data.get('file', '')
            if name not in tuple('current.' + ext for ext in WALLPAPER_EXTENSIONS):
                return {}
            path = WALLPAPER_DIR / name
            if path.is_symlink() or not path.is_file():
                return {}
            return data
        except (OSError, ValueError):
            return {}

    def save_wallpaper_meta(self):
        try:
            HISTORY_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = WALLPAPER_META.with_suffix('.tmp')
            tmp.write_text(json.dumps(self.wallpaper_meta, indent=2))
            os.chmod(tmp, 0o600)
            os.replace(tmp, WALLPAPER_META)
        except OSError as exc:
            LOG.warning('cannot save wallpaper metadata: %s', exc)

    def wallpaper_current_path(self):
        with self.lock:
            name = (self.wallpaper_meta or {}).get('file', '')
            if name not in tuple('current.' + ext for ext in WALLPAPER_EXTENSIONS):
                return None
            path = WALLPAPER_DIR / name
            if path.is_symlink() or not path.is_file():
                return None
            return path

    def wallpaper_auto_sync(self):
        try:
            proc = subprocess.run(['uci', '-q', 'get', 'uuremote-lite.main.wallpaper_sync'],
                                  text=True, capture_output=True, timeout=5)
            if proc.returncode == 0:
                return proc.stdout.strip() != '0'
        except (OSError, subprocess.SubprocessError):
            pass
        return True

    def public_wallpaper_job(self, job):
        if not job:
            return None
        return {
            'id': job.get('id'), 'status': job.get('status'),
            'started_at': job.get('started_at'), 'ended_at': job.get('ended_at'),
            'error': job.get('error') or '',
            'output_tail': tail_lines(job.get('output', ''), 4),
        }

    def wallpaper_public(self):
        with self.lock:
            path = self.wallpaper_current_path()
            if path:
                current = {
                    'exists': True, 'filename': path.name,
                    'original_name': self.wallpaper_meta.get('original_name') or path.name,
                    'size': path.stat().st_size,
                    'mime': self.wallpaper_meta.get('mime') or 'application/octet-stream',
                    'sha256': self.wallpaper_meta.get('sha256') or '',
                    'applied_at': self.wallpaper_meta.get('applied_at') or '',
                }
            else:
                current = {'exists': False}
            pending = {'exists': False}
            if self.wallpaper_pending and WALLPAPER_PENDING.is_file() and not WALLPAPER_PENDING.is_symlink():
                pending = dict(self.wallpaper_pending)
                pending['exists'] = True
                pending.pop('path', None)
            result = {
                'ok': True, 'current': current, 'pending': pending,
                'job': self.public_wallpaper_job(self.wallpaper_apply_job),
                'auto_sync': self.wallpaper_auto_sync(),
                'max_size': MAX_WALLPAPER,
                'mime_types': ['image/jpeg', 'image/png', 'image/webp'],
            }
        return result

    def wallpaper_status(self):
        return self.wallpaper_public()

    def wallpaper_stage_start(self, args):
        try:
            filename = core.safe_local_name(args.get('filename'), 'wallpaper.jpg')
            size = int(args.get('size'))
            if size < 1 or size > MAX_WALLPAPER:
                raise core.InputError('壁纸文件必须小于 10 MiB')
        except (core.InputError, TypeError, ValueError) as exc:
            return {'ok': False, 'error': str(exc)}
        with self.lock:
            if self.wallpaper_apply_job and self.wallpaper_apply_job.get('status') == 'running':
                return {'ok': False, 'error': '壁纸正在上传到 UU，请稍候'}
            self.ensure_dirs()
            try:
                if WALLPAPER_PENDING.exists() or WALLPAPER_PENDING.is_symlink():
                    WALLPAPER_PENDING.unlink()
                fd = os.open(str(WALLPAPER_PENDING),
                             os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                os.close(fd)
                os.chown(WALLPAPER_PENDING, 0, 0)
                os.chmod(WALLPAPER_PENDING, 0o600)
            except OSError as exc:
                return {'ok': False, 'error': '无法创建壁纸暂存文件：%s' % exc}
            self.wallpaper_stage = {
                'id': uuid.uuid4().hex[:12], 'original_name': filename,
                'size': size, 'received': 0,
            }
            self.wallpaper_pending = None
            if self.wallpaper_apply_job and self.wallpaper_apply_job.get('status') != 'running':
                self.wallpaper_apply_job = None
            return {'ok': True, 'id': self.wallpaper_stage['id'],
                    'chunk_size': CHUNK_SIZE, 'wallpaper': self.wallpaper_public()}

    def wallpaper_stage_chunk(self, args):
        try:
            stage_id = str(args.get('id') or '')
            offset = int(args.get('offset'))
            data = core.decode_base64_chunk(args.get('data'))
        except (core.InputError, TypeError, ValueError) as exc:
            return {'ok': False, 'error': str(exc)}
        with self.lock:
            stage = self.wallpaper_stage
            if not stage or stage['id'] != stage_id:
                return {'ok': False, 'error': '壁纸上传任务不存在'}
            if offset != stage['received'] or offset + len(data) > stage['size']:
                return {'ok': False, 'error': '壁纸分块顺序或大小错误'}
            try:
                if WALLPAPER_PENDING.is_symlink():
                    raise OSError('refusing symlink')
                with open(WALLPAPER_PENDING, 'ab') as handle:
                    handle.write(data)
                os.chmod(WALLPAPER_PENDING, 0o600)
            except OSError as exc:
                return {'ok': False, 'error': str(exc)}
            stage['received'] += len(data)
            return {'ok': True, 'received': stage['received'], 'size': stage['size']}

    def wallpaper_stage_commit(self, args):
        stage_id = str(args.get('id') or '')
        with self.lock:
            stage = self.wallpaper_stage
            if not stage or stage['id'] != stage_id:
                return {'ok': False, 'error': '壁纸上传任务不存在或已结束'}
            if stage['received'] != stage['size']:
                return {'ok': False, 'error': '壁纸文件尚未上传完成'}
            try:
                digest = hashlib.sha256()
                head = b''
                size = 0
                with open(WALLPAPER_PENDING, 'rb') as handle:
                    while True:
                        block = handle.read(65536)
                        if not block:
                            break
                        if len(head) < 16:
                            head = (head + block)[:16]
                        digest.update(block)
                        size += len(block)
                mime, ext = core.detect_image_mime(head)
                if size != stage['size']:
                    raise core.InputError('壁纸文件大小发生变化')
            except (OSError, core.InputError) as exc:
                try:
                    WALLPAPER_PENDING.unlink()
                except OSError:
                    pass
                self.wallpaper_stage = None
                return {'ok': False, 'error': str(exc)}
            try:
                os.chown(WALLPAPER_PENDING, 0, 0)
                os.chmod(WALLPAPER_PENDING, 0o444)
            except OSError as exc:
                return {'ok': False, 'error': str(exc)}
            check = self.run_cli(['wallpaper', '--check', str(WALLPAPER_PENDING)], timeout=20)
            if check['rc'] != 0:
                try:
                    WALLPAPER_PENDING.unlink()
                except OSError:
                    pass
                self.wallpaper_stage = None
                self.wallpaper_pending = None
                return {'ok': False, 'error': tail_lines(check['err'] or check['out'], 4) or
                                            '壁纸检查失败（退出码 %s）' % check['rc']}
            self.wallpaper_pending = {
                'original_name': stage['original_name'], 'size': size, 'mime': mime,
                'extension': ext, 'sha256': digest.hexdigest(),
                'check_message': tail_lines(check['out'] or check['err'], 4),
                'staged_at': utcnow(),
            }
            self.wallpaper_stage = None
            self.wallpaper_apply_job = None
            return self.wallpaper_public()

    def wallpaper_stage_cancel(self, args):
        with self.lock:
            if self.wallpaper_apply_job and self.wallpaper_apply_job.get('status') == 'running':
                return {'ok': False, 'error': '壁纸正在上传到 UU，无法取消'}
            try:
                if WALLPAPER_PENDING.exists() or WALLPAPER_PENDING.is_symlink():
                    WALLPAPER_PENDING.unlink()
            except OSError as exc:
                return {'ok': False, 'error': str(exc)}
            self.wallpaper_stage = None
            self.wallpaper_pending = None
            return self.wallpaper_public()

    def wallpaper_apply(self, args):
        err = self.require_login()
        if err:
            return {'ok': False, 'error': err}
        if self.command_missing(BIN):
            return {'ok': False, 'error': 'uuremote-lite 未安装'}
        with self.lock:
            if self.wallpaper_apply_job and self.wallpaper_apply_job.get('status') == 'running':
                return {'ok': False, 'error': '壁纸正在上传到 UU，请稍候'}
            pending = self.wallpaper_pending
            if not pending or WALLPAPER_PENDING.is_symlink() or not WALLPAPER_PENDING.is_file():
                return {'ok': False, 'error': '请先上传并检查待设置的壁纸'}
            try:
                proc = subprocess.Popen(
                    [BIN, 'wallpaper', str(WALLPAPER_PENDING)],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                    env=self.cli_env(), **self.nobody_kwargs())
            except OSError as exc:
                return {'ok': False, 'error': str(exc)}
            job = {
                'id': uuid.uuid4().hex[:12], 'status': 'running', 'started_at': utcnow(),
                'ended_at': None, 'output': '', 'error': '', 'proc': proc,
            }
            self.wallpaper_apply_job = job
            pending_meta = dict(pending)
            self.record(job['id'], 'wallpaper', 'running', local_name=pending_meta['original_name'],
                        size=pending_meta['size'], mime=pending_meta['mime'])
        self.spawn_reader(proc, job)
        threading.Thread(target=self._wallpaper_watcher, args=(job, pending_meta), daemon=True).start()
        return {'ok': True, 'job': self.public_wallpaper_job(job), 'wallpaper': self.wallpaper_public()}

    def _wallpaper_watcher(self, job, pending_meta):
        rc = job['proc'].wait()
        with self.lock:
            job['exit_code'] = rc
            job['ended_at'] = utcnow()
            if rc == 0 and WALLPAPER_PENDING.is_file() and not WALLPAPER_PENDING.is_symlink():
                ext = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp'}.get(
                    pending_meta.get('mime'), pending_meta.get('extension') or 'jpg')
                for old_ext in WALLPAPER_EXTENSIONS:
                    old = WALLPAPER_DIR / ('current.' + old_ext)
                    try:
                        if old.exists() or old.is_symlink():
                            old.unlink()
                    except OSError:
                        pass
                target = WALLPAPER_DIR / ('current.' + ext)
                try:
                    os.replace(WALLPAPER_PENDING, target)
                    os.chown(target, 0, 0)
                    os.chmod(target, 0o444)
                    self.wallpaper_meta = {
                        'file': target.name, 'original_name': pending_meta['original_name'],
                        'size': pending_meta['size'], 'mime': pending_meta['mime'],
                        'sha256': pending_meta.get('sha256') or '',
                        'applied_at': utcnow(),
                    }
                    self.save_wallpaper_meta()
                    self.wallpaper_pending = None
                    self.wallpaper_stage = None
                    job['status'] = 'success'
                    job['error'] = ''
                    self.record(job['id'], 'wallpaper', 'success',
                                local_name=pending_meta['original_name'],
                                size=pending_meta['size'], mime=pending_meta['mime'],
                                message=tail_lines(job.get('output', ''), 2))
                except OSError as exc:
                    job['status'] = 'failed'
                    job['error'] = '无法保存当前壁纸：%s' % exc
                    self.record(job['id'], 'wallpaper', 'failed',
                                local_name=pending_meta['original_name'],
                                size=pending_meta['size'], message=job['error'])
            else:
                job['status'] = 'failed'
                job['error'] = tail_lines(job.get('output', ''), 4) or ('壁纸上传失败（退出码 %s）' % rc)
                self.record(job['id'], 'wallpaper', 'failed',
                            local_name=pending_meta['original_name'],
                            size=pending_meta['size'], mime=pending_meta['mime'],
                            message=job['error'])

    def wallpaper_chunk(self, args):
        try:
            scope = str(args.get('scope') or 'current')
            offset = int(args.get('offset'))
        except (TypeError, ValueError):
            return {'ok': False, 'error': 'Invalid offset'}
        with self.lock:
            if scope == 'current':
                path = self.wallpaper_current_path()
                mime = (self.wallpaper_meta or {}).get('mime') or 'application/octet-stream'
                original_name = (self.wallpaper_meta or {}).get('original_name') or ''
            elif scope == 'pending':
                if not self.wallpaper_pending or WALLPAPER_PENDING.is_symlink() or not WALLPAPER_PENDING.is_file():
                    return {'ok': False, 'error': '没有待设置的壁纸'}
                path = WALLPAPER_PENDING
                mime = self.wallpaper_pending.get('mime') or 'application/octet-stream'
                original_name = self.wallpaper_pending.get('original_name') or ''
            else:
                return {'ok': False, 'error': '未知的壁纸范围'}
            if not path:
                return {'ok': False, 'error': '当前没有壁纸'}
            try:
                size = path.stat().st_size
                if offset < 0 or offset > size:
                    raise ValueError('invalid offset')
                with open(path, 'rb') as handle:
                    handle.seek(offset)
                    data = handle.read(CHUNK_SIZE)
            except (OSError, ValueError) as exc:
                return {'ok': False, 'error': str(exc)}
            return {'ok': True, 'data': core.encode_base64_chunk(data),
                    'next': offset + len(data), 'size': size,
                    'eof': offset + len(data) >= size, 'mime': mime,
                    'original_name': original_name}

    # ---------- dispatch ----------
    def status(self):
        config = core.public_config(self.read_config())
        login = {
            'state': self.login_state, 'message': self.login_message,
            'updated_at': self.login_updated_at,
        }
        return {
            'ok': True,
            'version': '0.2.72+r2',
            'host': self.host_status(),
            'config': config,
            'login': login,
            'ttyd': not self.command_missing(TTYD),
            'nginx': os.path.isfile('/etc/nginx/conf.d/uuremote.locations'),
            'portmaps': self.portmap_list(),
            'terminals': self.terminal_list(),
            'transfers': self.transfer_list(),
        }

    def dispatch(self, method, args):
        if not isinstance(args, dict):
            args = {}
        handlers = {
            'status': lambda: self.status(),
            'login_status': lambda: self.login_snapshot(),
            'login_start': lambda: self.start_login(False),
            'login_restart': lambda: self.start_login(True),
            'login_cancel': lambda: self.cancel_login(),
            'host_start': lambda: self.host_action('start'),
            'host_stop': lambda: self.host_action('stop'),
            'host_restart': lambda: self.host_action('restart'),
            'host_enable': lambda: self.set_host_enabled(True),
            'host_disable': lambda: self.set_host_enabled(False),
            'devices': lambda: self.list_devices(),
            'terminals': lambda: self.list_terminals(args.get('device')),
            'terminal_start': lambda: self.terminal_start(args),
            'terminal_stop': lambda: self.terminal_stop(args.get('id')),
            'portmap_start': lambda: self.portmap_start(args),
            'portmap_stop': lambda: self.portmap_stop(args.get('id')),
            'file_list': lambda: self.list_files(args.get('device'), args.get('path')),
            'transfer_upload_start': lambda: self.upload_start(args),
            'transfer_upload_chunk': lambda: self.upload_chunk(args),
            'transfer_upload_commit': lambda: self.upload_commit(args),
            'transfer_download_start': lambda: self.download_start(args),
            'transfer_download_stat': lambda: self.transfer_stat(args),
            'transfer_download_chunk': lambda: self.download_chunk(args),
            'transfer_finish': lambda: self.transfer_finish(args),
            'transfer_cancel': lambda: self.transfer_cancel(args),
            'transfer_list': lambda: {'ok': True, 'transfers': self.transfer_list()},
            'history': lambda: self.history_list(),
            'history_clear': lambda: self.history_clear(),
            'wallpaper_status': lambda: self.wallpaper_status(),
            'wallpaper_stage_start': lambda: self.wallpaper_stage_start(args),
            'wallpaper_stage_chunk': lambda: self.wallpaper_stage_chunk(args),
            'wallpaper_stage_commit': lambda: self.wallpaper_stage_commit(args),
            'wallpaper_stage_cancel': lambda: self.wallpaper_stage_cancel(args),
            'wallpaper_apply': lambda: self.wallpaper_apply(args),
            'wallpaper_chunk': lambda: self.wallpaper_chunk(args),
        }
        handler = handlers.get(method)
        if not handler:
            return {'ok': False, 'error': 'Unknown method'}
        try:
            return handler()
        except Exception as exc:
            LOG.exception('rpc %s failed', method)
            return {'ok': False, 'error': str(exc)}

    def host_action(self, action):
        result = self.run_host_init(action)
        result['host'] = self.host_status()
        return result

    def cancel_login(self):
        with self.lock:
            self._stop_login_locked()
            restored = self.restore_relogin_backup()
            self.login_state = 'cancelled'
            self.login_message = '已取消登录' + ('；已恢复原登录配置' if restored else '')
            self.login_updated_at = utcnow()
            if restored:
                threading.Thread(target=self._restart_host, daemon=True).start()
            return self.login_snapshot()

    # ---------- shutdown ----------
    def shutdown(self):
        with self.lock:
            try:
                self._stop_login_locked()
            except Exception:
                pass
            for job in list(self.portmaps.values()) + list(self.terminals.values()):
                if job.get('proc') and job['proc'].poll() is None:
                    try:
                        os.killpg(job['proc'].pid, signal.SIGTERM)
                    except OSError:
                        pass
            for job in list(self.transfers.values()):
                if job.get('proc') and job['proc'].poll() is None:
                    try:
                        os.killpg(job['proc'].pid, signal.SIGTERM)
                    except OSError:
                        pass
                self.cleanup_transfer(job)
            if self.wallpaper_apply_job and self.wallpaper_apply_job.get('proc'):
                proc = self.wallpaper_apply_job['proc']
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                    except OSError:
                        pass
            try:
                if WALLPAPER_PENDING.exists() or WALLPAPER_PENDING.is_symlink():
                    WALLPAPER_PENDING.unlink()
            except OSError:
                pass


DAEMON = None


class ThreadingUnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


class RpcHandler(socketserver.StreamRequestHandler):
    def handle(self):
        line = self.rfile.readline(2 * 1024 * 1024)
        try:
            request = json.loads(line.decode('utf-8'))
            if not isinstance(request, dict):
                raise ValueError('bad request')
            response = DAEMON.dispatch(request.get('method'), request.get('args') or {})
        except Exception as exc:
            response = {'ok': False, 'error': str(exc)}
        try:
            self.wfile.write((json.dumps(response, ensure_ascii=False) + '\n').encode('utf-8'))
            self.wfile.flush()
        except OSError:
            pass


class ThreadingTcpServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


class TermProxyHandler(socketserver.BaseRequestHandler):
    def handle(self):
        sock = self.request
        sock.settimeout(30)
        data = b''
        try:
            while b'\r\n\r\n' not in data and len(data) < 65536:
                chunk = sock.recv(65536)
                if not chunk:
                    return
                data += chunk
        except OSError:
            return
        if not data:
            return
        first = data.split(b'\r\n', 1)[0].decode('latin1', 'replace')
        parts = first.split(' ')
        path = parts[1] if len(parts) > 1 else ''
        prefix = '/uuremote-term/'
        tok = ''
        if path.startswith(prefix):
            tok = path[len(prefix):].split('/', 1)[0]
        port = DAEMON.terminal_port(tok) if tok else None
        if not port:
            try:
                sock.sendall(b'HTTP/1.1 404 Not Found\r\nConnection: close\r\nContent-Length: 0\r\n\r\n')
            except OSError:
                pass
            return
        upstream = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        upstream.settimeout(10)
        try:
            upstream.connect(('127.0.0.1', port))
            upstream.sendall(data)
        except OSError:
            upstream.close()
            try:
                sock.sendall(b'HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\nContent-Length: 0\r\n\r\n')
            except OSError:
                pass
            return
        upstream.settimeout(None)
        sock.settimeout(None)
        sockets = [sock, upstream]
        try:
            while True:
                readable, _, _ = select.select(sockets, [], [], 60)
                if not readable:
                    continue
                for source in readable:
                    target = upstream if source is sock else sock
                    try:
                        chunk = source.recv(65536)
                    except OSError:
                        chunk = b''
                    if not chunk:
                        return
                    try:
                        target.sendall(chunk)
                    except OSError:
                        return
        except OSError:
            pass
        finally:
            try:
                upstream.close()
            except OSError:
                pass


def cleanup_loop(daemon, stop_event):
    while not stop_event.wait(60):
        cutoff = time.time() - TRANSFER_TTL
        with daemon.lock:
            for job_id, job in list(daemon.transfers.items()):
                if job.get('status') in ('done', 'ready', 'failed', 'cancelled'):
                    try:
                        ended = datetime.datetime.fromisoformat(job['ended_at'].replace('Z', '+00:00')).timestamp()
                    except Exception:
                        ended = 0
                    if ended and ended < cutoff:
                        daemon.cleanup_transfer(job)
                        daemon.transfers.pop(job_id, None)


def main():
    global DAEMON
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    DAEMON = ControlDaemon()
    stop_event = threading.Event()

    def signal_handler(signum, frame):
        stop_event.set()

    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)
    try:
        SOCKET_PATH.unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        LOG.warning('cannot remove stale socket: %s', exc)
    rpc_server = ThreadingUnixServer(str(SOCKET_PATH), RpcHandler)
    os.chmod(SOCKET_PATH, 0o600)
    try:
        proxy_server = ThreadingTcpServer(('127.0.0.1', PROXY_PORT), TermProxyHandler)
    except OSError as exc:
        LOG.error('cannot bind terminal proxy port %s: %s', PROXY_PORT, exc)
        rpc_server.server_close()
        raise
    threading.Thread(target=rpc_server.serve_forever, daemon=True).start()
    threading.Thread(target=proxy_server.serve_forever, daemon=True).start()
    threading.Thread(target=cleanup_loop, args=(DAEMON, stop_event), daemon=True).start()
    LOG.info('uuremote control daemon ready')
    while not stop_event.wait(1):
        pass
    try:
        rpc_server.shutdown()
        proxy_server.shutdown()
    except Exception:
        pass
    rpc_server.server_close()
    proxy_server.server_close()
    DAEMON.shutdown()
    try:
        SOCKET_PATH.unlink()
    except OSError:
        pass


if __name__ == '__main__':
    main()
