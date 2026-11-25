from scripts.fwlib import profile, requested_config
import unittest


PROFILES = ('x86-basic', 'x86-ha', 'r619ac-basic', 'r619ac-ha')


class FileServicesTests(unittest.TestCase):
    def test_all_profiles_include_file_sharing_and_transfer_tools(self):
        packages = ('luci-app-samba4', 'luci-i18n-samba4-zh-cn',
                    'luci-app-filemanager', 'luci-i18n-filemanager-zh-cn',
                    'rclone', 'luci-app-rclone', 'luci-i18n-rclone-zh-cn',
                    'rsync', 'curl', 'openssh-sftp-server')
        for name in PROFILES:
            config = requested_config(profile(name))
            for package in packages:
                self.assertEqual(config['CONFIG_PACKAGE_'+package], 'y', (name, package))
            self.assertEqual(config['CONFIG_PACKAGE_luci-app-rclone_INCLUDE_rclone-webui'], 'n')
            self.assertEqual(config['CONFIG_PACKAGE_luci-app-rclone_INCLUDE_rclone-ng'], 'n')

    def test_x86_builds_add_asm1061_ahci_and_usb3_drivers(self):
        for name in ('x86-basic', 'x86-ha'):
            config = requested_config(profile(name))
            self.assertEqual(config['CONFIG_PACKAGE_kmod-ata-ahci'], 'y')
            self.assertEqual(config['CONFIG_PACKAGE_kmod-usb3'], 'y')
        for name in ('r619ac-basic', 'r619ac-ha'):
            config = requested_config(profile(name))
            self.assertNotIn('CONFIG_PACKAGE_kmod-ata-ahci', config)
            self.assertNotIn('CONFIG_PACKAGE_kmod-usb3', config)
