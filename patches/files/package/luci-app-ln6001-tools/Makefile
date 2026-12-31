# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_VERSION:=1.0.0
PKG_RELEASE:=2
PKG_LICENSE:=GPL-2.0-only
PKG_PO_VERSION:=$(PKG_VERSION)-r$(PKG_RELEASE)

LUCI_TITLE:=LN6001 Community updates, diagnostics and IPoE SQM presets
LUCI_DEPENDS:=+luci-base +ln6001-community +curl +ca-certificates +ucode +ucode-mod-fs +sqm-scripts +luci-app-sqm

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
