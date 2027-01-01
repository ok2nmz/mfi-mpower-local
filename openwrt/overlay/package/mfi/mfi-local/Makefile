# SPDX-License-Identifier: GPL-2.0-or-later
include $(TOPDIR)/rules.mk

PKG_NAME:=mfi-local
PKG_VERSION:=1.2.0
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-or-later

include $(INCLUDE_DIR)/package.mk

define Package/mfi-local
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Local web page, REST API, calendar and scripts for the mFi mPower
  DEPENDS:=+uhttpd +dnsmasq +iw +zlib +lua54 +umdns \
	+ucode +ucode-mod-fs +ucode-mod-digest +ucode-mod-uci +ucode-mod-ubus +ucode-mod-uloop
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	$(CP) ./src/* $(PKG_BUILD_DIR)/
endef

define Build/Compile
	$(TARGET_CC) $(TARGET_CPPFLAGS) $(TARGET_CFLAGS) -Wall -Wextra $(TARGET_LDFLAGS) \
		-o $(PKG_BUILD_DIR)/mfi-import $(PKG_BUILD_DIR)/mfi-import.c -lz
endef

define Package/mfi-local/conffiles
/etc/mfi/
endef

define Package/mfi-local/install
	$(INSTALL_DIR) $(1)/usr/sbin $(1)/etc/init.d $(1)/etc/uci-defaults $(1)/etc/hotplug.d/ntp $(1)/etc/sysctl.d $(1)/www \
		$(1)/usr/share/ucode $(1)/usr/share/lua/5.4
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/mfi-import $(1)/usr/sbin/mfi-import
	$(INSTALL_BIN) ./files/mfi-daemon $(1)/usr/sbin/mfi-daemon
	$(INSTALL_BIN) ./files/mfi-rules $(1)/usr/sbin/mfi-rules
	$(INSTALL_DATA) ./files/mfi.uc $(1)/usr/share/ucode/mfi.uc
	$(INSTALL_DATA) ./files/mfi.lua $(1)/usr/share/lua/5.4/mfi.lua
	$(INSTALL_BIN) ./files/mfi.init $(1)/etc/init.d/mfi
	$(INSTALL_BIN) ./files/95-mfi $(1)/etc/uci-defaults/95-mfi
	$(INSTALL_DATA) ./files/50-mfi.ntp $(1)/etc/hotplug.d/ntp/50-mfi
	$(INSTALL_DATA) ./files/mfi.sysctl $(1)/etc/sysctl.d/20-mfi.conf
	$(INSTALL_BIN) ./files/api $(1)/www/api
	$(INSTALL_DATA) ./files/index.html $(1)/www/index.html
	$(INSTALL_DATA) ./files/docs.html $(1)/www/docs.html
endef

$(eval $(call BuildPackage,mfi-local))
