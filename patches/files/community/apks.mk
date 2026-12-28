# SPDX-License-Identifier: GPL-2.0-only
# Only the local rootfs index sees the pinned Community packages.
ifeq ($(CONFIG_USE_APK)$(CONFIG_SIGNED_PACKAGES),yy)
  APK_INSTALL_ARGS += ln6001-stock-board-data auto-ipoe
  $(curdir)/merge: private PACKAGE_SUBDIRS += $(TOPDIR)/.local/apks
  ifeq ($(CONFIG_LN6001_SURICATA_APKS),y)
    APK_INSTALL_ARGS += suricata suricata-ips luci-app-suricata luci-i18n-suricata-ja
    $(curdir)/merge: private PACKAGE_SUBDIRS += $(TOPDIR)/.local/suricata
  endif
  $(curdir)/merge: ln6001-check-apks
  .PHONY: ln6001-check-apks
  ln6001-check-apks:
	@$(TOPDIR)/community/check-apks $(if $(CONFIG_LN6001_SURICATA_APKS),,--development)
else
  $(error LN6001 Community requires APK and signed package indexes)
endif
