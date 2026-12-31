// SPDX-License-Identifier: GPL-2.0-only
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const app = path.resolve(process.argv[2] || path.join(__dirname, '..', 'package', 'luci-app-ln6001-tools'));
const view = path.join(app, 'htdocs/luci-static/resources/view/network/ln6001-sqm.js');
const code = fs.readFileSync(view, 'utf8');
const name = 'ln6001_ipoe';

function mockSettings() {
	return {
		sqm: { eth1: { '.type': 'queue', interface: 'wan', enabled: '0', download: '85000' } },
		network: {
			wan: { '.type': 'interface', device: 'wan', proto: 'dhcp' },
			wan6: { '.type': 'interface', device: '@wan', proto: 'dhcpv6' }
		},
		firewall: { defaults: { '.type': 'defaults', flow_offloading_hw: '0' } },
		interfaces: [
			{ interface: 'wan6', up: true, l3_device: 'wan' },
			{ interface: 'map', up: true, l3_device: 'map-e' }
		],
		rc: { sqm: { enabled: true } }
	};
}

function harness(input) {
	return new Function('view', 'rpc', 'uci', '_', input.replace('return view.extend({',
		'return { kbit, limits, fields, preset, unavailable, changes, snapshot }; view.extend({'))(
		{}, { declare: spec => async () => spec.object == 'rc' ? data.rc : data.interfaces },
		{ callLoad: async key => data[key] }, s => s);
}
let data;
async function run() {
	const f = harness(code);
	data = mockSettings();
	const untouched = structuredClone(data);
	const blank = await f.snapshot();
	assert.equal(blank.blocked, '');
	assert.equal(blank.values.enabled, '0');
	assert.deepEqual(f.changes(blank, blank.values), {});
	assert.deepEqual(data, untouched);
	for (const bad of [ 1, null, [], '0.099', '0', '1e2', '1.0001', ' 10', '-1', '10000.001', 'NaN', '1;2', '' ])
		assert.equal(f.kbit(bad), 0);
	assert.equal(f.kbit('10000'), 10000000);
	assert.equal(f.kbit('0.1'), 100);
	const v = { enabled: '1', up: '54.321', down: '333.333', percent: '85', overhead: '42' };
	const opts = f.changes(blank, v);
	assert.deepEqual([opts.interface, opts.qdisc, opts.script, opts.upload, opts.download, opts.iqdisc_opts],
		['wan','cake','piece_of_cake.qos','46172','283333','ingress']);
	assert.deepEqual([opts.linklayer, opts.overhead, opts.tcMPU, opts.linklayer_adaptation_mechanism],
		['ethernet', '42', '84', 'cake']);
	const alt = f.preset({ ...v, overhead:'38', percent:'90' });
	assert.deepEqual([alt.overhead, alt.download, alt.upload], ['38', '299999', '48888']);
	for (const bad of [{ percent:'80' }, { overhead:'80' }, { down:'' }, { up:'0' }, { enabled:'yes' }])
		assert.throws(() => f.changes(blank, { ...v, ...bad }));
	const saved = { '.type':'queue', '.name':name, ...opts, verbosity:'8' };
	data.sqm[name] = saved;
	let state = await f.snapshot();
	assert.deepEqual(state.values, v);
	assert.deepEqual(f.changes(state, v), {});
	assert.deepEqual(f.changes(state, { ...v, up:'30' }), { ln6001_up:'30', upload:'25500' });
	assert.deepEqual(f.changes(state, { enabled:'0' }), { enabled:'0' });
	assert.equal(saved.verbosity, '8');
	for (const mods of [{ ln6001_preset:'0' }, { '.type':'other' }, { download:'1' }, { eqdisc_opts:'wash' },
		{ script:'custom.qos' }, { interface:'br-lan' }, { iqdisc_opts:'raw' }, { ln6001_percent:'87' }]) {
		data.sqm[name] = { ...saved, ...mods };
		state = await f.snapshot();
		assert.equal(state.values,null);
		assert.throws(() => f.changes(state,v));
		assert.throws(() => f.changes(state,{enabled:'0'}));
	}
	for (const change of [
		d => d.network.lnleaf = {},
		d => d.network.wan.device = 'br-lan',
		d => d.network.wan6.device = 'wan.101',
		d => d.interfaces.push({ interface:'wan', up:true, l3_device:'wan.101' }),
		d => d.network.wan.proto = 'pppoe',
		d => d.network.br = { '.type':'device', type:'bridge', ports:['lan', 'wan'] },
		d => d.firewall.defaults.flow_offloading_hw = '1',
		d => d.sqm.eth1.enabled = '1',
		d => d.rc.sqm.enabled = false,
		d => d.rc.sqm.enabled = '0',
		d => d.interfaces[0].up = false,
		d => d.interfaces[0].pending = true,
		d => d.interfaces[0].l3_device = 'dslite-test',
		d => d.interfaces = []
	]) {
		data = mockSettings();
		data.sqm[name] = saved;
		change(data);
		state = await f.snapshot();
		assert(state.blocked);
		assert.throws(() => f.changes(state,v));
		assert.deepEqual(f.changes(state,{enabled:'0'}),{enabled:'0'});
	}
	// A reversed rate assignment must fail the independent rate check.
	const broken = harness(code.replace('down * v.percent', 'up * v.percent'));
	assert.throws(() => assert.equal(broken.preset(v).download, '283333'), assert.AssertionError);
	const menu = JSON.parse(fs.readFileSync(path.join(app, 'root/usr/share/luci/menu.d/ln6001-sqm.json')));
	const acl = JSON.parse(fs.readFileSync(path.join(app, 'root/usr/share/rpcd/acl.d/ln6001-sqm.json')));
	const route = menu['admin/network/ln6001-sqm'];
	assert.equal(route.action.path, 'network/ln6001-sqm');
	assert.deepEqual(acl[route.depends.acl[0]].write, { uci:['sqm'] });
	const translations = fs.readdirSync(path.join(app,'po/ja')).filter(x=>x.endsWith('.po'))
		.map(x=>fs.readFileSync(path.join(app,'po/ja',x),'utf8')).join('\n');
	for (const key of [route.title, ...Array.from(code.matchAll(/_\('([^']+)'\)/g), m => m[1])])
		assert(translations.includes('msgid ' + JSON.stringify(key) + '\nmsgstr "'), key);
	console.log('PASS: rates, directional mapping, ownership, conflicts, effective delta, negative control, menu, permissions and Japanese strings');
}
module.exports = { mockSettings, name, view };
if (require.main === module) run().catch(e => { console.error(e); process.exitCode=1; });
