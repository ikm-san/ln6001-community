// SPDX-License-Identifier: GPL-2.0-only
// Exercise the LuCI Overview include without a router or network calls.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = process.argv[2] || path.resolve(__dirname, '../package/ln6001-community/files');
const name = '/www/luci-static/resources/view/status/include/05_ln6001.js';
const src = fs.readFileSync(path.join(root, name), 'utf8');
const load = new Function('baseclass', 'fs', 'network', 'L', 'document', 'E', src);
const rpc = {
    resolveDefault: (v, fallback) => v.catch(() => fallback),
    url: (...args) => '/' + args.join('/')
};
let country, wan, wan6, calls = 0;
const doc = {documentElement:{lang:'ja-JP'}};
const item = load({extend: x => x}, {trimmed: async file => {
    assert.equal(file, '/tmp/ln6001-radio/country');
    if (!country) throw Error('no validated country');
    return country;
}}, {
    getWANNetworks: async () => { calls++; return wan; },
    getWAN6Networks: async () => wan6
}, rpc, doc, (tag, attrs, children) => ({tag, attrs, children}));
const net = (proto, up = true) => ({getProtocol: () => proto, isUp: () => up});
async function render() {
    return item.render(await item.load());
}
(async () => {
    for (country of [null, 'US', 'GB']) assert.equal(await render(), null);
    assert.equal(calls, 0);
    country = 'JP';
    wan = [net('dhcp')];
    wan6 = [];
    const link = (await render()).children[1];
    assert.equal(link.attrs.href, '/admin/services/ipoe/internet_settings');
    assert.equal(link.tag, 'a');
    assert.match(link.children, /開く/);
    for (const proto of ['map', 'dslite']) {
        wan = [net(proto)];
        wan6 = [net('dhcpv6', false)];
        assert.match((await render()).children[1].children, /開く/);
        wan6 = [net('dhcpv6')];
        assert.match((await render()).children[1].children, /確認/);
    }
    doc.documentElement.lang = 'en';
    assert.match((await render()).children[1].children, /Review/);
    console.log('JP first-login and connection-state checks passed');
})().catch(e => { console.error(e); process.exitCode = 1; });
