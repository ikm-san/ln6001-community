# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_VERSION:=1.0.0
PKG_RELEASE:=8
PKG_LICENSE:=GPL-2.0-only
PKG_PO_VERSION:=$(PKG_VERSION)-r$(PKG_RELEASE)

LUCI_TITLE:=LuCI support for isolated Wi-Fi segments on LN6001
LUCI_DEPENDS:=+luci-mod-network +firewall4 +dnsmasq +simple-captive-portal +nftables-json +ip-full

define Package/luci-app-ln6001-segments/conffiles
/etc/config/ln6001_trust
endef

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
