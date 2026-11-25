# Vantage 主题与首页监控

本维护分支的四个 Profile 都选择 `luci-theme-vantage`、`luci-i18n-vantage-theme-zh-cn`、
`luci-app-vantage` 和 `luci-i18n-vantage-zh-cn`。Vantage 固定在上游
`faade36bb629f84b1e233edcad9e37abc500ae52`（1.0.20），通过单独 Feed 构建；
不在启动时下载主题，也不引入 CDN。

主题在“系统 → 语言和界面”中选择 **Vantage**。保留管理员当前主题；添加主题或保留配置升级
不会强制改成 Vantage。`luci-app-vantage` 提供登录后落在 `admin/dashboard` 的首页监控，
展示设备状态、上联、无线/SSID、终端和防火墙概览；除终端别名等少量本地设置外为只读页面。

本分支**不安装** `luci-app-neko-dashboard` 和 `neko-observatory`，也不进行 VLAN 自采样或
集客 AC 查询。需要无线网络全局视图时，请直接查看上游 Vantage 首页或 AC 自身管理页面。

## 配置与权限

Vantage dashboard 使用自己的 UCI 配置 `/etc/config/vantage` 保存终端别名和免告警终端，
ACL 组为 `luci-app-vantage`。它不读取集客 AC 凭据，也不访问本仓库的
`/etc/neko-observatory/` 目录。页面依赖由上游包声明，包括 `rpcd-mod-iwinfo`、
`rpcd-mod-ucode` 和相关的 ucode 模块。

主题与首页来自固定源码，不在运行时执行远程脚本。`patches/feeds/vantage/010-preserve-selected-theme.patch`
只阻止主题安装脚本覆盖当前外观，不修改 dashboard 的数据读取或权限。

## 验证范围

静态检查和 Profile 请求检查可确认四个镜像都选择上游主题与 dashboard，且不再选择自定义 AC 采集包。
完整固件编译、LuCI 浏览器页面和 R619AC/x86 实机无线数据仍需实际构建与设备验证。
