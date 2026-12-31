# Return to Linksys firmware on LN6001-JP

Community 261230, 261231, 270101 and 270102 accept the original Linksys 1.2.0.15 image in LuCI.
From 261228, first [update directly to 270102](INSTALL.md#updating-community-firmware)
using the sysupgrade image. Returning to stock clears Community settings.

1. Save your Community settings separately and have the factory administrator password ready.
2. Download the original 1.2.0.15 `.img` from [Linksys support](https://support.linksys.com/kb/article/6274-jp/).
3. Connect by Ethernet and open **System → Backup / Flash Firmware** in LuCI.
4. Upload the file unchanged. Confirm **Restore stock** only when the dialog names Linksys 1.2.0.15.
5. Leave power connected until the router restarts. Renew the wired connection and open the router’s LAN address.

Stock starts with factory defaults. Do not import a Community backup into stock.
If validation fails, check the model and download. Never force the upload.
