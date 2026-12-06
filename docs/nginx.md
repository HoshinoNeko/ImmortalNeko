# nginx 与 LuCI

本维护分支用 nginx 取代默认的 uhttpd：

- `luci-nginx`：官方 LuCI nginx 集合，包含 uwsgi/LuCI 支持
- `nginx-ssl`：带 OpenSSL 和 HTTP `ssl` 模块的 nginx
- `nginx-mod-stream`：动态 `stream` 模块，同时构建 `stream_ssl` 和
  `stream_ssl_preread`，可用于 SNI 预读和 TLS 透传
- 移除 `uhttpd` 和 `uhttpd-mod-ubus`
- 关闭目标默认的 `luci`，否则它会重新拉回 uhttpd
- 源码补丁将 `default-settings-chn` 的依赖改为 `luci-base`，保留中文默认值
- `luci-app-aria2` 的 AriaNg 前端改用 `ariang-nginx`，不再选择依赖 uhttpd 的 `ariang`

`packages/nginx.list` 由四个 Profile 共同引用。由于不再选择 `luci` 元包，
`config/luci.config` 显式设置 `CONFIG_LUCI_LANG_zh_Hans=y`，否则中文 LuCI
翻译包不会被定义。`/etc/config/nginx` 默认由
`nginx-util` 生成：LAN 在 443 端口提供 HTTPS，80 端口重定向到 HTTPS，首次启动使用
自签名证书。刷机后请访问：

```text
https://<路由器 LAN 地址>/
```

浏览器首次会提示自签名证书，确认地址无误后接受。需要正式证书时可在设备上替换
`/etc/nginx/conf.d/_lan.crt` 和 `_lan.key`，或通过 `/etc/config/nginx` 调整监听和证书路径。

## 模块检查

```sh
nginx -V 2>&1 | tr ' ' '\n' | grep -E 'http_ssl|stream'
ls -l /usr/lib/nginx/modules
```

应能看到 HTTP SSL 以及 `ngx_stream_module.so`；`stream_ssl` 和
`stream_ssl_preread` 已编入该动态模块。stream 转发、监听端口和证书不会由固件预置。

LuCI 页面、登录凭据和 nginx 配置均不在仓库中预置。不要把自签名证书当作公网可信证书，
也不要在未配置防火墙和证书前把管理端口暴露到 WAN。完整固件编译和真实浏览器登录仍需
在目标设备上验证。
