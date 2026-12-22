Custom ImmortalWrt build. Each profile archive contains actual package manifests,
resolved config, source/feed commits, build-info.json and SHA256SUMS.
All profiles include HomeProxy/Sing-box, ddns-go, Samba4, the file manager, rclone,
rsync, curl and the OpenSSH SFTP server. Proxy nodes, DDNS domains, shares, remotes
and credentials must be configured locally and are not embedded in the images.
The upstream Vantage dashboard is selected; the custom VLAN/AC collector is not included.
All images enable AHCI for ASMedia ASM1061 SATA bridges and the USB 3.0 xHCI stack.
LuCI is served by nginx instead of uhttpd, with nginx-ssl and nginx-mod-stream
(stream SSL and SSL preread) available; certificates and forward rules are local.
All profiles include UU Remote Lite R3 (x86_64 and armv7 binaries) with QR sign-in,
host mode, remote terminals, local port forwarding, bidirectional file transfer and
device-card wallpaper upload with current/pending previews. The UU sign-in config
stays local and must be treated as a credential.

Installation and HA deployment require the hardware and topology checks in README.md.
LEDE 18.06 configuration must be migrated, not blindly restored. HA is disabled
until local runtime configuration and credentials have been provisioned.
