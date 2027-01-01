# SPDX-License-Identifier: GPL-2.0-or-later
# OpenWrt itself ships Lua 5.1 and 5.3 only.
include $(TOPDIR)/rules.mk

PKG_NAME:=lua54
PKG_VERSION:=5.4.9
PKG_RELEASE:=1
PKG_SOURCE:=lua-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://www.lua.org/ftp/
PKG_HASH:=2335b6c582a52654f94612bf10d2f4672805d05329aa6568b1d8cd9e5c6fb8e6
PKG_BUILD_DIR:=$(BUILD_DIR)/lua-$(PKG_VERSION)
PKG_LICENSE:=MIT

include $(INCLUDE_DIR)/package.mk

define Package/lua54
  SECTION:=lang
  CATEGORY:=Languages
  TITLE:=Lua 5.4 interpreter
  URL:=https://www.lua.org/
  CONFLICTS:=lua
endef

define Build/Prepare
	$(call Build/Prepare/Default)
	$(SED) 's,"/usr/local/","/usr/",' $(PKG_BUILD_DIR)/src/luaconf.h
endef

define Build/Configure
endef

define Build/Compile
	cd $(PKG_BUILD_DIR)/src && $(TARGET_CC) $(TARGET_CPPFLAGS) $(TARGET_CFLAGS) -DLUA_USE_POSIX $(TARGET_LDFLAGS) \
		-o lua $$$$(ls *.c | grep -v '^luac\.c$$$$') -lm
endef

define Package/lua54/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/src/lua $(1)/usr/bin/lua
endef

$(eval $(call BuildPackage,lua54))
