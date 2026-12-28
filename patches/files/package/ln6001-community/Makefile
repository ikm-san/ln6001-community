# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=ln6001-community
PKG_VERSION:=0.1.0
PKG_RELEASE:=12
PKG_LICENSE:=GPL-2.0-only
PKGARCH:=all
PKG_FILE_DEPENDS:=$(CURDIR)/files

include $(INCLUDE_DIR)/package.mk

define Package/ln6001-community
  SECTION:=base
  CATEGORY:=Base system
  TITLE:=LN6001 Community board services
  DEPENDS:=@TARGET_qualcommbe_ipq95xx_DEVICE_linksys_ln6001 +ip-full +jsonfilter +uci +ubus +iw +kmod-leds-pwm +kmod-gpio-button-hotplug +uboot-envtools +zoneinfo-asia
endef

define Package/ln6001-community/config
	config LN6001_SURICATA_APKS
		bool "Include the pinned Suricata APKs"
		default n
endef

define Build/Compile
endef

define Package/ln6001-community/install
	$(CP) ./files/. $(1)/
endef

$(eval $(call BuildPackage,ln6001-community))
