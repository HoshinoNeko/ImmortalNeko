include $(TOPDIR)/rules.mk

PKG_NAME:=uuremote-lite
PKG_VERSION:=0.2.72
PKG_RELEASE:=3
PKG_LICENSE:=GPL-3.0-or-later

# The original archive is also vendored under vendor/uuremote-lite/; prepare
# copies it into .work/downloads so temporary upstream links are not required.
ifeq ($(ARCH),x86_64)
  UU_TARBALL:=uuremote-lite-0.2.72-r3-linux-x86_64.tar.gz
  UU_TARBALL_URL:=https://tmp.cheng.pet/c1161e1da330f985a9d931c55ddcc58feb7459a8fd183b85/
  UU_TARBALL_HASH:=e4c312a0b08b8169b67631053eea652aa93f3f78ead424b6b402ef426d390153
  UU_TARBALL_ARCH:=x86_64
else
  UU_TARBALL:=uuremote-lite-0.2.72-r3-linux-armv7.tar.gz
  UU_TARBALL_URL:=https://tmp.cheng.pet/10f544a44ad02a9e24a332141e6829debb2c2836c35452e7/
  UU_TARBALL_HASH:=577fe3ce7072b6b517110c445a10409acd2f406049843b71cc96c648d35ca690
  UU_TARBALL_ARCH:=armv7
endif

PKG_SOURCE:=$(UU_TARBALL)
PKG_SOURCE_URL:=$(UU_TARBALL_URL)
PKG_HASH:=$(UU_TARBALL_HASH)
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-$(PKG_VERSION)-r$(PKG_RELEASE)

include $(INCLUDE_DIR)/package.mk

define Package/uuremote-lite
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=Remote Access
  TITLE:=UU Remote Lite host, controller and LuCI backend
  URL:=https://github.com/HoshinoNeko/ImmortalNeko
  DEPENDS:=+python3-light +ca-bundle +rpcd +ttyd +nginx
endef

define Package/uuremote-lite/description
  Prebuilt UU Remote Lite binary with procd host service, QR sign-in bridge,
  web terminal gateway, local port forwarding and file transfer jobs.
endef

define Package/uuremote-lite/conffiles
/etc/config/uuremote-lite
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	tar -xzf $(DL_DIR)/$(PKG_SOURCE) -C $(PKG_BUILD_DIR)
endef

define Build/Compile
endef

define Package/uuremote-lite/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/etc/init.d $(1)/etc/config $(1)/etc/uci-defaults
	$(INSTALL_DIR) $(1)/usr/libexec/uuremote-lite $(1)/usr/libexec/rpcd
	$(INSTALL_DIR) $(1)/etc/nginx/conf.d
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/uuremote-lite-0.2.72-r3-linux-$(UU_TARBALL_ARCH)/uuremote-lite $(1)/usr/bin/uuremote-lite
	$(INSTALL_BIN) ./files/uuremote-lite.init $(1)/etc/init.d/uuremote-lite
	$(INSTALL_BIN) ./files/uuremote-control.init $(1)/etc/init.d/uuremote-control
	$(INSTALL_CONF) ./files/uuremote-lite.config $(1)/etc/config/uuremote-lite
	$(INSTALL_BIN) ./files/90-uuremote-lite $(1)/etc/uci-defaults/90-uuremote-lite
	$(INSTALL_BIN) ./files/control.py $(1)/usr/libexec/uuremote-lite/control.py
	$(INSTALL_DATA) ./files/uuremote_lite_core.py $(1)/usr/libexec/uuremote-lite/uuremote_lite_core.py
	$(INSTALL_BIN) ./files/neko.uuremote $(1)/usr/libexec/rpcd/neko.uuremote
	$(INSTALL_CONF) ./files/uuremote-nginx.conf $(1)/etc/nginx/conf.d/uuremote.conf
	$(INSTALL_CONF) ./files/uuremote-nginx.locations $(1)/etc/nginx/conf.d/uuremote.locations
endef

$(eval $(call BuildPackage,uuremote-lite))

# call BuildPackage - OpenWrt buildroot signature
