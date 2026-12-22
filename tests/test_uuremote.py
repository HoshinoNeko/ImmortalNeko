import hashlib
import json
import os
import select
import socket
import subprocess
import sys
import tempfile
import threading
import types
import unittest

from scripts.fwlib import ROOT, profile, requested_config

BACKEND = ROOT / 'local-packages/uuremote-lite'
APP = ROOT / 'local-packages/luci-app-uuremote'


def load_core():
    path = BACKEND / 'files/uuremote_lite_core.py'
    namespace = {'__name__': 'uuremote_lite_core', '__file__': str(path)}
    exec(compile(path.read_text(), str(path), 'exec'), namespace)
    return types.SimpleNamespace(**namespace)


class UURemotePackageTests(unittest.TestCase):
    def test_all_profiles_select_uuremote_packages(self):
        for name in ('x86-basic', 'x86-ha', 'r619ac-basic', 'r619ac-ha'):
            config = requested_config(profile(name))
            for package in ('uuremote-lite', 'luci-app-uuremote', 'luci-i18n-uuremote-zh-cn'):
                self.assertEqual(config['CONFIG_PACKAGE_' + package], 'y', (name, package))

    def test_package_sources_match_supplied_binaries(self):
        makefile = (BACKEND / 'Makefile').read_text()
        for digest in ('e4c312a0b08b8169b67631053eea652aa93f3f78ead424b6b402ef426d390153',
                       '577fe3ce7072b6b517110c445a10409acd2f406049843b71cc96c648d35ca690'):
            self.assertIn(digest, makefile)
        self.assertIn('uuremote-lite-0.2.72-r3-linux-x86_64.tar.gz', makefile)
        self.assertIn('uuremote-lite-0.2.72-r3-linux-armv7.tar.gz', makefile)
        self.assertIn('# call BuildPackage - OpenWrt buildroot signature', makefile)
        for name, digest in (
            ('uuremote-lite-0.2.72-r3-linux-x86_64.tar.gz',
             'e4c312a0b08b8169b67631053eea652aa93f3f78ead424b6b402ef426d390153'),
            ('uuremote-lite-0.2.72-r3-linux-armv7.tar.gz',
             '577fe3ce7072b6b517110c445a10409acd2f406049843b71cc96c648d35ca690'),
        ):
            path = ROOT / 'vendor/uuremote-lite' / name
            self.assertTrue(path.is_file(), name)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)

    def test_local_metadata_and_scripts_are_valid(self):
        for path in (APP / 'root/usr/share/luci/menu.d/luci-app-uuremote.json',
                     APP / 'root/usr/share/rpcd/acl.d/luci-app-uuremote.json'):
            self.assertIsInstance(json.loads(path.read_text()), dict)
        for path in (BACKEND / 'files/uuremote-lite.init',
                     BACKEND / 'files/uuremote-control.init',
                     BACKEND / 'files/90-uuremote-lite'):
            subprocess.run(['sh', '-n', str(path)], check=True)
        for path in (BACKEND / 'files/control.py', BACKEND / 'files/uuremote_lite_core.py',
                     BACKEND / 'files/neko.uuremote'):
            compile(path.read_text(), str(path), 'exec')

    def test_rpcd_plugin_declares_expected_methods(self):
        result = subprocess.run([sys.executable, str(BACKEND / 'files/neko.uuremote'), 'list'],
                                check=True, text=True, capture_output=True)
        schema = json.loads(result.stdout)
        for method in ('status', 'login_start', 'login_restart', 'devices', 'terminal_start',
                       'portmap_start', 'file_list', 'transfer_upload_start',
                       'transfer_download_chunk', 'history', 'wallpaper_status',
                       'wallpaper_stage_start', 'wallpaper_stage_commit', 'wallpaper_apply',
                       'wallpaper_chunk'):
            self.assertIn(method, schema)
        self.assertEqual(schema['portmap_start']['local_port'], 32)
        self.assertEqual(schema['transfer_upload_start']['size'], 32)
        self.assertEqual(schema['wallpaper_stage_start']['size'], 32)
        self.assertEqual(schema['wallpaper_chunk']['offset'], 32)

    def test_rpcd_plugin_bridges_arguments_without_waiting_for_eof(self):
        with tempfile.TemporaryDirectory() as tmp:
            sock_path = os.path.join(tmp, 'control.sock')
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(sock_path)
            server.listen(1)
            received = {}

            def serve():
                conn, _ = server.accept()
                received['request'] = json.loads(conn.recv(65536).split(b'\n')[0])
                conn.sendall(b'{"ok":true,"job":{"id":"abc"}}\n')
                conn.close()

            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            env = {**os.environ, 'UUREMOTE_SOCKET': sock_path}
            proc = subprocess.Popen([sys.executable, str(BACKEND / 'files/neko.uuremote'),
                                     'call', 'portmap_start'], env=env,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            proc.stdin.write(json.dumps({'device': 'dev1', 'local_port': 16666,
                                         'target_host': '127.0.0.1', 'target_port': 443,
                                         'mode': 'standard'}).encode())
            proc.stdin.flush()
            ready, _, _ = select.select([proc.stdout], [], [], 5)
            self.assertTrue(ready)
            response = json.loads(proc.stdout.readline())
            self.assertEqual(response, {'ok': True, 'job': {'id': 'abc'}})
            proc.stdin.close()
            proc.wait(timeout=5)
            proc.stdout.close()
            proc.stderr.close()
            thread.join(timeout=5)
            server.close()
            self.assertEqual(received['request']['method'], 'portmap_start')
            self.assertEqual(received['request']['args']['local_port'], 16666)

    def test_nginx_and_init_wiring(self):
        conf = (BACKEND / 'files/uuremote-nginx.conf').read_text()
        locations = (BACKEND / 'files/uuremote-nginx.locations').read_text()
        self.assertIn('map $http_upgrade', conf)
        self.assertIn('proxy_pass http://127.0.0.1:7801', locations)
        self.assertIn('Upgrade $http_upgrade', locations)
        init = (BACKEND / 'files/uuremote-lite.init').read_text()
        self.assertIn('procd_set_param user nobody', init)
        self.assertIn('UU_CONFIG=$state/config.json', init)
        self.assertIn('UU_WALLPAPER=', init)
        self.assertIn('UU_WALLPAPER_UPLOAD=0', init)
        self.assertIn('control.py', (BACKEND / 'files/uuremote-control.init').read_text())
        self.assertIn('/etc/uuremote-lite-wallpapers', (BACKEND / 'files/90-uuremote-lite').read_text())


class UURemoteCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core = load_core()

    def test_qr_extraction_and_svg_geometry(self):
        lines = ['█' * 25]
        for i in range(11):
            lines.append('█' + (' █' * 11)[:23] + '█')
        lines.append('▀' * 25)
        text = '\n[INFO] waiting\n' + '\n'.join(lines) + '\n\n'
        svg = self.core.extract_qr_svg(text)
        self.assertIn('<svg', svg)
        self.assertIn('viewBox="0 0 25 25"', svg)
        self.assertIn('fill="#000"', svg)
        self.assertEqual(self.core.extract_qr_svg('no code here'), '')

    def test_input_validation_and_names(self):
        self.assertEqual(self.core.validate_device('ab12-Cd_3'), 'ab12-Cd_3')
        for bad in ('-x', 'bad device', '', 'a' * 129):
            with self.assertRaises(self.core.InputError):
                self.core.validate_device(bad)
        self.assertEqual(self.core.validate_port('443'), 443)
        for bad in (0, 65536, 'x'):
            with self.assertRaises(self.core.InputError):
                self.core.validate_port(bad)
        self.assertEqual(self.core.safe_local_name('../../etc/passwd'), 'passwd')
        self.assertEqual(self.core.safe_local_name('..'), 'download.bin')
        with self.assertRaises(self.core.InputError):
            self.core.validate_remote_path('-rf')
        self.assertEqual(self.core.detect_image_mime(b'\xff\xd8\xff\xe0' + b'\0' * 12),
                         ('image/jpeg', 'jpg'))
        self.assertEqual(self.core.detect_image_mime(b'\x89PNG\r\n\x1a\n' + b'\0' * 8),
                         ('image/png', 'png'))
        self.assertEqual(self.core.detect_image_mime(b'RIFF1234WEBP' + b'\0' * 8),
                         ('image/webp', 'webp'))
        with self.assertRaises(self.core.InputError):
            self.core.detect_image_mime(b'not an image')

    def test_cli_json_line_parsers(self):
        devices = self.core.parse_devices(
            '{"device":"abc123","name":"Office PC"}\n'
            '{"device":"def456","name":"Laptop"}\n')
        self.assertEqual(devices, [{'device': 'abc123', 'name': 'Office PC'},
                                   {'device': 'def456', 'name': 'Laptop'}])
        sessions = self.core.parse_sessions('{"session_id": 7, "title": "bash"}\n')
        self.assertEqual(sessions, [{'id': '7', 'label': 'bash'}])
        self.assertEqual(self.core.parse_sessions('1 home shell\n2\n'),
                         [{'id': '1', 'label': 'home shell'}, {'id': '2', 'label': '2'}])
        entries = self.core.parse_file_entries('{"name":"a.txt","size":12,"type":"file"}\n')
        self.assertEqual(entries[0]['name'], 'a.txt')

    def test_public_config_never_exposes_credentials(self):
        public = self.core.public_config({'token': 'secret-token', 'csrf': 'secret-csrf',
                                          'account_name': 'tester', 'device_id': 'dev1'})
        self.assertTrue(public['logged_in'])
        self.assertEqual(public['account_name'], 'tester')
        self.assertNotIn('secret-token', json.dumps(public))
        self.assertNotIn('secret-csrf', json.dumps(public))

    def test_po_and_js_assets_are_valid(self):
        subprocess.run(['msgfmt', '--check', '-o', '/dev/null',
                        str(APP / 'po/zh_Hans/uuremote.po')], check=True)
        subprocess.run(['node', '--check',
                        str(APP / 'htdocs/luci-static/resources/view/services/uuremote.js')], check=True)
