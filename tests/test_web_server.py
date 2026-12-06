from scripts.fwlib import profile, requested_config
import unittest


PROFILES = ('x86-basic', 'x86-ha', 'r619ac-basic', 'r619ac-ha')


class WebServerTests(unittest.TestCase):
    def test_all_profiles_replace_uhttpd_with_nginx(self):
        for name in PROFILES:
            config = requested_config(profile(name))
            for package in ('luci-nginx', 'nginx-ssl', 'nginx-mod-stream'):
                self.assertEqual(config['CONFIG_PACKAGE_'+package], 'y', (name, package))
            for package in ('luci', 'ariang', 'uhttpd', 'uhttpd-mod-ubus'):
                self.assertEqual(config['CONFIG_PACKAGE_'+package], 'n', (name, package))
            self.assertEqual(config['CONFIG_PACKAGE_default-settings-chn'], 'y', name)

    def test_x86_aria2_uses_the_nginx_frontend(self):
        config = requested_config(profile('x86-ha'))
        self.assertEqual(config['CONFIG_PACKAGE_luci-app-aria2'], 'y')
        self.assertEqual(config['CONFIG_PACKAGE_ariang-nginx'], 'y')
        self.assertEqual(config['CONFIG_PACKAGE_ariang'], 'n')

    def test_chinese_translation_build_is_enabled(self):
        for name in PROFILES:
            config = requested_config(profile(name))
            self.assertEqual(config['CONFIG_LUCI_LANG_zh_Hans'], 'y', name)

    def test_rsync_and_rclone_remain_selected_with_nginx(self):
        for name in PROFILES:
            config = requested_config(profile(name))
            for package in ('rsync', 'rclone', 'luci-app-rclone'):
                self.assertEqual(config['CONFIG_PACKAGE_'+package], 'y', (name, package))
