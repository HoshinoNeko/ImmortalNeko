# UU 远程 Lite

本分支新增 `uuremote-lite` 后端的 `luci-app-uuremote` 页面（菜单“服务 → UU Remote”），
四个 Profile 均包含该插件。使用用户提供的预编译 0.2.72-r2 静态二进制：

- x86_64：`uuremote-lite-0.2.72-r2-linux-x86_64.tar.gz`
- armv7：`uuremote-lite-0.2.72-r2-linux-armv7.tar.gz`

包 Makefile 按目标架构选择对应压缩包，并固定源地址与 SHA256。二进制解压后安装为
`/usr/bin/uuremote-lite`，不复制旧 `.ko` 或运行时依赖。

## 功能

- **扫码登录与重新登录**：控制守护进程在 PTY 中运行 `uuremote-lite login --no-gui`，
  解析终端二维码并转换为 SVG 在网页中显示；支持取消和重新扫码。登录配置写入
  `/etc/uuremote-lite/config.json`，成功后才启动被控端。
- **被控端（host）**：`/etc/init.d/uuremote-lite` 以 `nobody:nogroup` 运行
  `/usr/bin/uuremote-lite host`，保留 `HOME=/etc/uuremote-lite`、`UU_CONFIG` 和
  `SHELL=/bin/ash`。支持启动、停止、重启和自启动开关。
- **主控终端**：列出 UU 账号下的设备，运行 `terminals DEVICE` 列出远端会话，
  可新建终端或重新接入已有会话。网页通过本机 ttyd 和 nginx 反向代理提供交互终端。
- **端口转发**：在路由器 `127.0.0.1:<本地端口>` 监听，将所选远端设备可访问的
  TCP `目标主机:端口` 转发到本地。支持标准 ICE、强制 TCP/TLS 443 和强制 UDP 三种模式；
  对应 CLI 的 `portmap`、`portmap-tls443`、`portmap-udp`。被控端 host 同时允许
  授权账号使用终端、文件传输和端口映射。
- **文件传输**：网页支持远端目录浏览、浏览器上传到远端（`files put`）和从远端下载
  （`files get`），两个方向均记录在历史中。
- **状态与历史**：显示登录状态、被控端进程、ttyd/nginx 网关状态、活动终端、端口转发
  和传输任务；历史保存在 `/etc/uuremote-lite-state/history.json`。

## 进程与权限

- `uuremote-lite`：被控进程，以 `nobody:nogroup` 运行；仅在配置包含登录 token 时启动。
- `uuremote-control`：Python 控制守护进程，root 运行，监听：
  - `/var/run/uuremote-lite/control.sock`（仅 root，供 rpcd 插件使用）
  - `127.0.0.1:7801`（仅本机，供 nginx 终端代理使用）
- LuCI 所有操作经 `neko.uuremote` rpcd 插件，ACL 限制在登录管理会话内；页面不直接
  读取登录 token。
- 登录配置目录 `/etc/uuremote-lite` 权限 `700`，`config.json` 权限 `600`，属主
  `nobody:nogroup`。备份固件/配置时请注意其中包含 UU 登录凭据，不要把配置或归档上传到
  公开位置。

## 终端代理

ttyd 只监听 `127.0.0.1` 的临时端口；每个终端会话生成 32 字节随机路径
`/uuremote-term/<token>/`。nginx 将 `/uuremote-term/` 代理到 `127.0.0.1:7801`，
控制守护进程校验随机 token 后转发到对应的 ttyd。终端会话断开后任务停止；再次连接需要
重新打开终端或从远端会话列表接入已有会话。

## 文件传输限制

- 浏览器上传/下载按 32 KiB 分块经 rpcd 传输，临时文件位于
  `/var/run/uuremote-lite/transfer/`（内存文件系统）。
- 单个上传默认限制 256 MiB，由 `uuremote-lite.main.max_transfer_mb` 控制；重启会清除
  未完成的临时文件。
- 仅支持普通文件，不自动创建远端目录，不修改防火墙或网络接口。
- 端口转发只监听路由器回环地址；其他 LAN 主机访问需要另行配置本机转发。

## 验证范围

已完成静态检查和本地核心/守护进程逻辑测试（二维码解析、输入校验、CLI JSON 行解析、
配置脱敏、rpcd 方法和 nginx/ttyd 接线）。真实 UU 账号扫码登录、远端 WebRTC 终端、
端口转发吞吐、文件传输和实机启动仍需刷入目标固件后验证。
