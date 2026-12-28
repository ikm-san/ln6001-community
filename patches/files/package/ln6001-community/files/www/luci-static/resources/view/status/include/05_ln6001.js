// SPDX-License-Identifier: GPL-2.0-only
'use strict';
'require baseclass';
'require fs';
'require network';

// The installed Auto-IPoE page owns setup, confirmation and connection tests.
return baseclass.extend({
    title: 'Auto-IPoE',

    load: function() {
        return L.resolveDefault(fs.trimmed('/tmp/ln6001-radio/country'), '').then(country => {
            if (country !== 'JP')
                return null;
            return Promise.all([network.getWANNetworks(), network.getWAN6Networks()]);
        });
    },

    render: function(data) {
        if (!data)
            return null;

        const ja = /^ja\b/i.test(document.documentElement.lang);
        const tunnel = data[0].some(n => n.isUp() && ['map', 'dslite'].includes(n.getProtocol()));
        const ipv6 = data[1].some(n => n.isUp());
        let message, action;

        if (tunnel && ipv6) {
            message = ja ? 'IPv4 over IPv6 と IPv6 のインターフェースは稼働中です。'
                         : 'The IPv4-over-IPv6 and IPv6 interfaces are up.';
            action = ja ? 'インターネット設定を確認' : 'Review Internet settings';
        }
        else {
            message = ja ? '日本の IPoE 回線をお使いの場合は、インターネット設定で Auto-IPoE を選んでください。適用中は接続が一時的に切れます。'
                         : 'For a Japanese IPoE connection, select Auto-IPoE in Internet settings. Applying changes briefly interrupts connectivity.';
            action = ja ? 'インターネット設定を開く' : 'Open Internet settings';
        }

        return E('div', {}, [
            E('p', {}, message),
            E('a', {
                'class': 'btn cbi-button cbi-button-action',
                'href': L.url('admin', 'services', 'ipoe', 'internet_settings')
            }, action)
        ]);
    }
});
