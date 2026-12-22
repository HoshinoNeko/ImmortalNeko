# UU 远程 Lite

本分支新增 `uuremote-lite` 后端的 `luci-app-uuremote` 页面（菜单“服务 → UU Remote”），
四个 Profile 均包含该插件。使用用户提供的预编译 0.2.72-r3 静态二进制：

- x86_64：`uuremote-lite-0.2.72-r3-linux-x86_64.tar.gz`
- armv7：`uuremote-lite-0.2.72-r3-linux-armv7.tar.gz`

包 Makefile 按目标架构选择对应压缩包，并固定源地址与 SHA256。由于用户提供的临时下载
链接会过期，两个原包已保存在 `vendor/uuremote-lite/`，`prepare` 阶段会先把它们复制到
构建下载目录，`make download` 校验 SHA256 后直接复用。二进制解压后安装为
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
- **设备壁纸**：R3 二进制支持 `wallpaper FILE` / `wallpaper --check FILE`。网页支持选择
  JPEG、PNG 或 WebP（不超过 10 MiB）：
  - 左侧“当前壁纸”预览本插件上次成功上传并保存在路由器的壁纸；
  - 右侧“即将设置的壁纸”在浏览器选择文件后立即本地预览，上传检查后显示服务器暂存版本；
  - “上传并检查”通过 `wallpaper --check` 校验文件头和大小后才允许“设为壁纸”；
  - `wallpaper FILE` 上传成功后更新当前壁纸、清理待设置文件并写入历史；
  - 可在设置前取消待设置壁纸，取消不会影响当前壁纸。
- **状态与历史**：显示登录状态、被控端进程、ttyd/nginx 网关状态、活动终端、端口转发、
  传输任务和壁纸设置状态；历史保存在 `/etc/uuremote-lite-state/history.json`。

## 设备壁纸

R3 的被控端支持 `UU_WALLPAPER=/absolute/path`，登录后立即同步并每 60 秒检查本地文件；
设置 `UU_WALLPAPER_UPLOAD=0` 可禁止 host 自动上传。本插件把成功设置的壁纸保存为
`/etc/uuremote-lite-wallpapers/current.jpg|png|webp`（root 所有、权限 `444`，目录权限 `711`，
`nobody` 可读但不可替换），并在 UCI `wallpaper_sync` 为 `1` 时把该路径传给被控端 host。
下次 host 启动/重启后自动同步生效；网页的“设为壁纸”操作本身通过一次性 `wallpaper FILE`
立即向 UU 上传，不强制重启被控端。

暂存文件位于同一目录的 `.pending`，在检查/上传期间由控制守护进程管理，应用成功或取消后
删除。当前壁纸元数据保存在 `/etc/uuremote-lite-state/wallpaper.json`。

注意：Lite CLI 没有查询 UU 云端当前壁纸或系统预制壁纸列表的命令。因此网页“当前壁纸”
只代表本插件曾经成功上传并保留在本机的文件；在 UU App 中选择的系统预制壁纸或由其它客户端
设置的壁纸无法读取/预览，也不会覆盖本机的本地记录。图片会原样上传（含元数据），请只上传
适合公开展示的图片并自行移除定位等敏感信息。上传前建议使用 1920×1080、sRGB、小于 2 MiB
的 JPEG。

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
- `/etc/uuremote-lite-wallpapers` 为 root 所有、权限 `711`，壁纸文件权限 `444`，
  控制守护进程负责替换，避免 `nobody` 通过该目录替换文件。
- `/var/run/uuremote-lite` 权限 `711` 以允许 `nobody` 访问其专属传输子目录；
  `control.sock` 仍为 root 所有、权限 `600`。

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
配置脱敏、壁纸图片头识别、rpcd 方法和 nginx/ttyd 接线）。真实 UU 账号扫码登录、远端
WebRTC 终端、端口转发吞吐、文件传输、壁纸云端显示和实机启动仍需刷入目标固件后验证。
