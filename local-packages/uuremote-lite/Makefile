include $(TOPDIR)/rules.mk

PKG_NAME:=uuremote-lite
PKG_VERSION:=0.2.72
PKG_RELEASE:=2
PKG_LICENSE:=GPL-3.0-or-later

ifeq ($(ARCH),x86_64)
  UU_TARBALL:=uuremote-lite-0.2.72-r2-linux-x86_64.tar.gz
  UU_TARBALL_URL:=https://tmp.cheng.pet/64a89d8e4ef9e1b513462d42f97e03e3b4888fa21ae3b7e2/uuremote-lite-0.2.72-r2-linux-x86_64.tar.gz
  UU_TARBALL_HASH:=5596444e472d23864f5bf95830ae08bf83a5083f89d5e3b3be61162772b45e93
  UU_TARBALL_ARCH:=x86_64
else
  UU_TARBALL:=uuremote-lite-0.2.72-r2-linux-armv7.tar.gz
  UU_TARBALL_URL:=https://tmp.cheng.pet/7378d48cd1f7d38ba6c12cdc79c240925b34c1cf340b252d/uuremote-lite-0.2.72-r2-linux-armv7.tar.gz
  UU_TARBALL_HASH:=981c9ec2809bf81e37fca92194f06401d7b6ab7c4a8c1d82db6278d67be1f0d4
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
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/uuremote-lite-0.2.72-r2-linux-$(UU_TARBALL_ARCH)/uuremote-lite $(1)/usr/bin/uuremote-lite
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
