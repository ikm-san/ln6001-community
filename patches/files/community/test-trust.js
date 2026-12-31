// SPDX-License-Identifier: GPL-2.0-only
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const app = path.resolve(process.argv[2] || path.join(__dirname, '..', 'package', 'luci-app-ln6001-segments'));
const read = file => fs.readFileSync(path.join(app, file), 'utf8');
const script = process.env.TRUST_JS ? fs.readFileSync(process.env.TRUST_JS, 'utf8') :
	read('htdocs/luci-static/resources/view/network/ln6001-trust.js');
const cfg = 'ln6001_trust';
const a = '02:00:00:00:00:ab', b = 'FE:00:00:00:00:01';

function fixture() {
	return {
		network: { ln_iot: { '.type': 'interface', proto: 'static', device: 'br-ln_iot', auto: '1' } },
		firewall: {
			zone0: { '.type': 'defaults', flow_offloading: '0' },
			ln_iot: { '.type': 'zone', name: 'ln_iot', network: [ 'ln_iot' ] }
		},
		[cfg]: { main: { '.name': 'main', '.type': 'settings', enabled: '0', discovery: '0' } },
		hints: { [a]: { name: '<phone>' }, [b]: {}, 'ff:ff:ff:ff:ff:ff': { name: 'ignore' } }
	};
}

async function page(data = fixture(), writable = true, src = script) {
	let cache, next = 0, map;
	const changes = [], fields = {};
	const rpc = { declare(spec) {
		assert.deepEqual([ spec.object, spec.method ], [ 'luci-rpc', 'getHostHints' ]);
		return async () => { if (!data.hints) throw Error('No hints'); return data.hints; };
	} };
	const uci = {
		async callLoad(k) { if (!data[k]) throw Error('Read failed'); return structuredClone(data[k]); },
		get(k, id, key) { assert.equal(k, cfg); return cache[id]?.[key]; },
		sections(k) { assert.equal(k, cfg); return Object.values(cache); },
		unload(k) { assert.equal(k, cfg); cache = null; },
		add(k, type) {
			assert.deepEqual([ k, type ], [ cfg, 'pair' ]);
			const id = 'p' + (++next);
			cache[id] = { '.name': id, '.type': type, '.anonymous': true };
			return id;
		},
		remove(k, id) { assert.equal(k, cfg); delete cache[id]; },
		set(k, id, key, value) {
			assert.equal(k, cfg);
			assert([ 'enabled', 'discovery', 'client', 'device' ].includes(key));
			changes.push([ id, key, value ]);
			cache[id][key] = value;
		}
	};
	const node = () => ({ focus() {}, setAttribute() {}, appendChild() {}, querySelector: () => null });
	const form = { NamedSection: 'main', TypedSection: 'pairs', Value: 'text', Flag: 'flag', Map: class {
		constructor(k) { assert.equal(k, cfg); this.data = uci; map = this; }
		section(key) {
			const s = this[key] = {
				cfgsections: () => key == 'main' ? ['main'] : Object.keys(cache).filter(id => id != 'main'),
				formvalue: id => ({ client: fields.client.formvalue(id), device: fields.device.formvalue(id) }),
				option(type, option, title) {
					const values = {}, elements = {};
					return fields[option] = {
						s, type, option, title, elements, cbid: id => [ option, id ],
						cfgvalue(id, v) { if (arguments.length == 2) values[id] = v; return values[id]; },
						formvalue(id) { return type == 'flag' ? (elements[id].checked ? '1' : '0') : elements[id].value; },
						write(id, value) { uci.set(cfg, id, option, value); }
					};
				}
			};
			return s;
		}
		findElement(_, [ key, id ]) { return { querySelector: () => fields[key].elements[id] }; }
		async load() {
			cache = await uci.callLoad(cfg);
			for (const f of Object.values(fields))
				for (const id of f.s.cfgsections()) f.cfgvalue(id, cache[id][f.option]);
		}
		async parse() {
			for (const f of Object.values(fields))
				for (const id of f.s.cfgsections()) f.write(id, f.formvalue(id));
		}
		async render() { await this.load(); return this.renderContents(); }
		async renderContents() {
			for (const f of Object.values(fields)) {
				for (const id of f.s.cfgsections()) {
					const value = f.cfgvalue(id) ?? f.default ?? '';
					f.elements[id] = { ...node(), value, checked: value == '1' };
				}
			}
			return node();
		}
	} };
	const L = {
		hasViewPermission: () => writable,
		resolveDefault: (promise, fallback) => promise.catch(() => fallback),
		toArray: v => Array.isArray(v) ? v : v ? [v] : []
	};
	const view = new Function('view', 'form', 'rpc', 'uci', '_', 'L', 'E', src)(
		{ extend: x => x }, form, rpc, uci, s => s, L, node);
	const state = await view.load();
	await view.render(state);
	function change(field, value, id = 'main') {
		const f = fields[field];
		if (f.type == 'flag') f.elements[id].checked = value;
		else f.elements[id].value = value;
		f.onchange?.();
	}
	async function pair(client = a, device = b) {
		await map.pairs.handleAdd();
		const id = map.pairs.cfgsections().at(-1);
		change('client', client, id);
		change('device', device, id);
	}
	return { state, view, map, fields, changes, change, pair, cache: () => cache };
}

async function test() {
	String.prototype.format = function(...args) { return this.replace(/%[ds]/g, () => args.shift()); };
	const menu = JSON.parse(read('root/usr/share/luci/menu.d/luci-app-ln6001-segments.json'));
	const acl = JSON.parse(read('root/usr/share/rpcd/acl.d/luci-app-ln6001-trust.json'));
	const route = menu['admin/network/ln6001-trust'];
	assert.equal(route.order, 17);
	assert.equal(route.action.path, 'network/ln6001-trust');
	assert.deepEqual(route.depends.acl, [ 'luci-app-ln6001-trust' ]);
	assert.deepEqual(acl[route.depends.acl[0]].write, { uci: [cfg] });
	assert.deepEqual(acl[route.depends.acl[0]].read, {
		uci: [cfg, 'network', 'firewall'], ubus: { 'luci-rpc': ['getHostHints'] }
	});
	const ja = read('po/ja/ln6001-segments.po');
	for (const key of [ route.title, ...Array.from(script.matchAll(/_\('([^']+)'\)/g), m => m[1]) ]) {
		const entries = ja.split('msgid ' + JSON.stringify(key) + '\nmsgstr "');
		assert.equal(entries.length, 2, key);
		assert(!entries[1].startsWith('"'), key);
	}

	const data = fixture();
	const p = await page(data);
	assert.deepEqual(Array.from(p.state.hints), [ [ a.toUpperCase(), '<phone>' ], [ b, '' ] ]);
	assert.equal(p.fields.enabled.default, '0');
	assert.equal(p.fields.discovery.default, '0');
	assert.equal(p.fields.discovery.elements.main.disabled, true);
	await p.map.parse();
	assert.deepEqual(p.changes, [], 'An untouched Save must leave pending settings unchanged');
	p.change('enabled', true);
	p.change('discovery', true);
	await assert.rejects(p.map.parse(), /Add a device pair/);
	await p.pair();
	await p.pair(a.toUpperCase());
	await assert.rejects(p.map.parse(), /already listed/);
	await p.map.pairs.handleRemove('p2');
	p.change('device', a.toUpperCase(), 'p1');
	await assert.rejects(p.map.parse(), /different devices/);
	for (const invalid of [ '', '00:00:00:00:00:00', 'ff:ff:ff:ff:ff:ff', '01:00:00:00:00:01',
	    '03:44:00:00:00:02', '02:00:00:00:00:*', '02-00-00-00-00-01', '02:00:00:00:00:00 ', a + '0' ]) {
		p.change('device', invalid, 'p1');
		await assert.rejects(p.map.parse(), /unicast/);
	}
	assert.deepEqual(p.changes, []);
	p.change('device', b, 'p1');
	await p.map.parse();
	assert.equal(p.cache().p1.client, a.toUpperCase());
	assert.equal(p.cache().main.discovery, '1');
	assert.deepEqual(data, fixture());
	const saved = structuredClone(p.cache());
	const unchanged = await page({ ...fixture(), [cfg]: saved });
	await unchanged.map.parse();
	assert.deepEqual(unchanged.changes, []);
	await p.map.pairs.handleRemove('p1');
	await p.map.parse();
	assert.deepEqual(p.cache(), fixture()[cfg]);
	await p.map.reset();
	assert.deepEqual(p.map.pairs.cfgsections(), []);
	assert.equal(p.fields.enabled.formvalue('main'), '0');

	const noHints = await page({ ...fixture(), hints: null });
	assert.equal(noHints.state.hints.size, 0);
	for (let i = 1; i <= 16; i++) await noHints.pair(a, '02:00:00:00:01:' + String(i).padStart(2, '0'));
	await noHints.map.pairs.handleAdd();
	assert.equal(noHints.map.pairs.cfgsections().length, 16);
	noHints.change('enabled', true);
	await noHints.map.parse();
	assert.equal(noHints.cache().main.enabled, '1');
	const tooMany = structuredClone(noHints.cache());
	tooMany.p17 = { ...tooMany.p1, '.name': 'p17', device: b };
	await assert.rejects((await page({ ...fixture(), [cfg]: tooMany })).map.parse(), /16/);

	for (const change of [
		d => d.network.ln_iot.auto = '0', d => delete d.network.ln_iot,
		d => d.firewall.ln_iot.network.push('lan'),
		d => delete d.firewall.ln_iot, d => d.firewall.zone0.flow_offloading = '1',
		d => d.firewall.zone0.flow_offloading_hw = 'yes', d => d.firewall.zone0.flow_offloading = 'unknown',
		d => d.firewall.zone0.auto_includes = '0', d => d.firewall.zone0.auto_includes = 'unknown',
		d => delete d.firewall.zone0, d => delete d.firewall
	]) {
		const d = { ...fixture(), [cfg]: saved };
		const q = await page(d);
		change(d);
		await assert.rejects(q.map.parse(), /IoT|[Ff]irewall/);
		assert.deepEqual(q.changes, []);
		assert((await page(d)).state.issue);
		q.change('enabled', false);
		await q.map.parse();
		assert.equal(q.cache().main.discovery, '0');
		assert.equal(q.cache().main.enabled, '0');
		assert.equal(q.cache().p1.device, b);
	}
	const ro = await page(fixture(), false);
	assert.equal(ro.map.readonly, true);
	await ro.map.pairs.handleAdd();
	assert.deepEqual(ro.map.pairs.cfgsections(), []);
	await assert.rejects(ro.map.parse(), /read-only/);
	const changed = fixture();
	const q = await page(changed);
	changed[cfg].main.discovery = '1';
	await assert.rejects(q.map.parse(), /Settings have changed/);
	changed.network.lnleaf = {};
	await assert.rejects(q.map.parse(), /main router/);
	const leaf = await page(changed);
	assert(!leaf.map);
	for (const name of ['handleSave', 'handleSaveApply', 'handleReset']) assert.equal(leaf.view[name], null);

	// The multicast rejection must catch an accidental relaxation of the input filter.
	const bad = await page(fixture(), true, script.replace('[02468ace]', '[0-9a-f]'));
	await bad.pair('01:00:00:00:00:01');
	await bad.map.parse();
	assert.equal(bad.cache().p1.client, '01:00:00:00:00:01', 'The negative control must accept a multicast MAC');
	console.log('Trusted Devices passed for permissions, Japanese text, pair limits, MACs, host hints, reset, role, stale settings, offload and discovery.');
}

module.exports = { fixture, test };
if (require.main === module) test().catch(e => { console.error(e); process.exitCode = 1; });
