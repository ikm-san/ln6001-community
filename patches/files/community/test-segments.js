// SPDX-License-Identifier: GPL-2.0-only
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

function section(id, type, opts) {
	return { '.name': id, '.type': type, '.anonymous': false, ...opts };
}

function fixture() {
	const wireless = {}, radios = {};
	for (const [ i, band ] of [ '2g', '5g', '6g' ].entries()) {
		const radio = 'radio' + i, ap = 'main' + i;
		wireless[radio] = section(radio, 'wifi-device', { band, country: 'JP', channel: 'auto' });
		wireless[ap] = section(ap, 'wifi-iface', {
			device: radio, mode: 'ap', network: 'lan', ssid: 'Main', encryption: 'sae', key: 'FixtureOnly' });
		radios[radio] = { up: true, interfaces: [ { section: ap, ifname: 'phy' + i + '-ap0' } ] };
	}
	return {
		config: {
			network: { lan: section('lan', 'interface', { device: 'br-lan', ipaddr: '192.168.1.1', netmask: '255.255.255.0' }) },
			wireless,
			dhcp: { lan: section('lan', 'dhcp', { interface: 'lan' }) },
			firewall: { uplink: section('uplink', 'zone', { name: 'wan', network: [ 'wan', 'wan6' ] }) }
		},
		radios, interfaces: [ { interface: 'lan', 'ipv4-address': [ { address: '192.168.1.1', mask: 24 } ] } ]
	};
}

function translations(src) {
	return Object.fromEntries(Array.from(src.matchAll(/^msgid "(.+)"\s+msgstr "(.+)"$/gm), m => [m[1], m[2]]));
}

module.exports = { section, fixture, translations };

async function test() {
	const pkg = path.resolve(process.argv[2] || path.join(__dirname, '../package/luci-app-ln6001-segments'));
	const read = name => fs.readFileSync(path.join(pkg, name), 'utf8');
	const script = process.env.SEGMENTS_JS ? fs.readFileSync(process.env.SEGMENTS_JS, 'utf8') :
		read('htdocs/luci-static/resources/view/network/ln6001-segments.js');
	const menu = JSON.parse(read('root/usr/share/luci/menu.d/luci-app-ln6001-segments.json'))['admin/network/ln6001-segments'];
	const ja = translations(read('po/ja/ln6001-segments.po'));
	for (const [ , s ] of script.matchAll(/_\('([^']+)'\)/g)) assert(ja[s], 'Japanese text missing: ' + s);
	assert(ja[menu.title]);
	assert.deepEqual(menu.depends.acl, ['luci-mod-network-config', 'luci-base-network-status']);
	assert.equal(menu.action.path, 'network/ln6001-segments');

	String.prototype.format = function(...args) { return this.replace(/%[sd]/g, () => String(args.shift())); };
	let current = fixture(), log = [], fail = null, sae = true, permission = true, interrupt = null;
	const L = {
		toArray(v) { return Array.isArray(v) ? v : v ? String(v).split(/\s+/) : []; },
		hasSystemFeature(a,b) { return a === 'hostapd' && b === 'sae' && sae; },
		hasViewPermission() { return permission; }
	};
	const validation = {
		parseIPv4(addr) { return /^\d+\.\d+\.\d+\.\d+$/.test(addr) ? addr.split('.').map(Number) : null; },
		maskToPrefix(mask) { return this.parseIPv4(mask).reduce((n,part) => n + part.toString(2).replaceAll('0','').length,0); }
	};
	const rpc = { declare(spec) { return async () => structuredClone(spec.object === 'network.interface' ? current.interfaces : current.radios); } };
	const uci = {
		async callLoad(pkg) { return structuredClone(current.config[pkg]); },
		async callAdd(pkg, type, id, opts) {
			log.push(['add', pkg,id]);
			if (fail === id) throw new Error('simulated failure');
			assert(!current.config[pkg][id]);
			current.config[pkg][id] = section(id, type, structuredClone(opts));
			if (interrupt && pkg === 'dhcp') interrupt(current);
			return id;
		},
		async callSet(pkg, id, opts) {
			log.push(['set', pkg, id, Object.keys(opts)]);
			assert(current.config[pkg][id]);
			Object.assign(current.config[pkg][id], structuredClone(opts));
		}
	};
	const api = new Function('L', '_', 'validation', 'rpc', 'uci', 'view',
		script.replace('return view.extend({', 'const mod = view.extend({') + '\nreturn {profiles, plan, stage, snapshot, reserved, validSSID, validKey, availableRadios, overlaps, mod};'
	)(L, s => s, validation, rpc, uci, { extend(view) { return view; } });
	const { profiles, plan, stage, snapshot, reserved, validSSID, validKey, availableRadios, overlaps } = api;
	const requests = Object.fromEntries(profiles.map(p => [p.id, { enabled: '1', device: p.band === '2g' ? 'radio0' : 'radio1', ssid: p.id, key: 'DemoKey-' + p.id }]));
	const off = Object.fromEntries(profiles.map(p => [p.id, { enabled: '0' }]));
	const one = { ln_iot: requests.ln_iot };
	const idle = await snapshot();
	assert.deepEqual(plan(idle, off), []);
	assert.deepEqual(availableRadios(idle), ['radio0','radio1']);
	assert.equal(log.length, 0);
	assert(validSSID('あ'.repeat(10)+'12'));
	for (const bad of [' あ', 'あ'.repeat(11), 'bad\ntext', '']) assert(!validSSID(bad));
	for (const bad of ['\tinvalid', 'short', ' leading', 'emoji😁😁', 'x'.repeat(64)]) assert(!validKey(bad));
	assert(validKey('12345678')); assert(validKey('x'.repeat(63)));
	for (const name of ['radio2','radio99','']) assert.throws(() => plan(idle,{ln_iot:{...one.ln_iot,device:name}}));
	for (const block of [
		s => s.radios.radio0.up = false, s => s.radios.radio0.pending = true,
		s => s.config.wireless.main0.disabled = '1', s => s.config.wireless.radio0.disabled = '1',
		s => s.config.wireless.main0.disabled = 'true', s => s.config.wireless.radio0.disabled = 'yes',
		s => s.config.wireless.main0.multi_ap = '3', s => s.config.wireless.main0.wds = '1',
		s => s.config.wireless.main0.mode = 'mesh', s => s.config.wireless.main0.mode = 'sta',
		s => s.config.wireless.main0.mld = 'ap_mld', s => s.radios.radio0.interfaces = [],
		s => s.config.wireless.main0.ssid = 'ln_iot', s => delete s.config.firewall.uplink,
		s => s.config.firewall.uplink.network = ['lan'], s => s.config.network.lan.ipaddr = ['192.168.70.1/23'],
		s => s.config.network.lan.netmask = '255.255.0.0', s => s.interfaces[0]['ipv4-address'][0].mask = 16,
		s => s.config.network.r = section('r','route',{target:'192.168.71.0/24'}),
		s => s.interfaces[0].route = [{target:'192.168.64.0',mask:18}],
		s => s.config.firewall.test = {src:'*',target:'ACCEPT'},
		s => s.config.firewall.test = {device:['br-+']},
		s => s.config.wireless.main0.network = ['lan','ln_iot'], s => s.config.firewall.other = { src: 'ln_iot' },
		s => s.config.network.test = { ports: ['br-ln_iot'] }, s => s.config.dhcp.guest = { interface: 'ln_iot' },
		s => s.config.network.ln_iot = section('ln_iot','interface',{ipaddr:'10.0.0.1'}),
		s => s.config.wireless.ln_iot = section('ln_iot','wifi-iface',{mode:'ap',ssid:'private'}) ]) {
		const s = fixture(); block(s);
		assert.throws(() => plan(s,one), String(block));
	}
	for (const [ip,want] of [['192.168.70.1/23',true],['192.168.70.1/24',false],['192.168.71.220/32',true],['192.168.72.1/30',false],['192.168.0.1/16',true],['10.0.0.1/8',false]]) {
		const s = fixture(); s.config.network.lan.ipaddr = ip;
		assert.equal(overlaps(s, profiles[0]),want,ip);
	}
	assert.throws(() => plan(idle,{...requests,ln_guest:{...requests.ln_guest,ssid:'ln_iot'}}));
	const routed = fixture(); routed.interfaces[0].route = [{target:'0.0.0.0',mask:0}];
	assert(!overlaps(routed,profiles[0]));
	sae = false; assert.throws(() => plan(idle,requests)); sae=true;
	permission = false; assert.equal(await api.mod.handleSave(), false); permission = true;
	assert.deepEqual(current,idle);
	const next = await stage(idle.config,plan(idle,requests));
	assert.equal(log.length,34); assert(log.slice(-4).every(row => row[1] === 'wireless'));
	for (const pkg of Object.keys(idle.config))
		for (const id of Object.keys(idle.config[pkg]))
			assert.deepEqual(next.config[pkg][id],idle.config[pkg][id]);
	for (const p of profiles) {
		const {id} = p;
		const {dhcp,network,wireless,firewall} = next.config;
		assert(!reserved(next.config,p));
		assert.equal(wireless[id].isolate,'1'); assert.equal(wireless[id].mode,'ap'); assert.equal(wireless[id].network,id);
		assert.equal(wireless[id].encryption,p.encryption); assert.equal(wireless[id].disabled,'0');
		assert.equal(network[id].ipaddr,'192.168.'+p.subnet+'.1'); assert.equal(network[id].delegate,'0');
		assert(!network[id+'_br'].ports); assert.equal(network[id].device,network[id+'_br'].name);
		assert.equal(dhcp[id].interface,id); assert.equal(dhcp[id].ignore,'0');
		assert.equal(dhcp[id].dhcpv4,'server');
		const legacy = JSON.parse(JSON.stringify(next));
		delete legacy.config.dhcp[id].dhcpv4;
		assert(!reserved(legacy.config,p));
		assert(plan(legacy,requests).some(r => r[0] == 'dhcp' && r[1] == id && r[3].dhcpv4 == 'server'));
		legacy.config.dhcp[id].dhcpv4 = 'disabled';
		assert(reserved(legacy.config,p));
		assert.equal(firewall[id].input,'REJECT'); assert.equal(firewall[id].forward,'REJECT');
		assert.deepEqual(firewall[id].network,[id]); assert.equal(firewall[id+'_wan'].dest,'wan');
		assert.equal(firewall[id+'_wan'].src,id); assert.equal(firewall[id+'_wan'].family,'ipv4');
		assert.equal(firewall[id+'_dns'].dest_port,'53'); assert.equal(firewall[id+'_dhcp'].dest_port,'67');
	}
	const privateZones = ['ln_ai', 'ln_iot'];
	assert.deepEqual(privateZones.map(id => next.config.network[id].ipaddr), ['192.168.74.1','192.168.71.1']);
	for (const id of privateZones) {
		const routes = Object.values(next.config.firewall).filter(r => r['.type'] === 'forwarding' && r.src === id);
		assert.deepEqual(routes.map(r => r.dest), ['wan']);
		assert.equal(next.config.network[id].device, 'br-' + id);
		assert.equal(next.config.dhcp[id].ra, 'disabled');
		assert.equal(next.config.dhcp[id].dhcpv6, 'disabled');
	}
	assert.deepEqual(plan(next,requests),[]);
	const mode = s => ['ln_guest_wan','ln_guest_portal','ln_guest_consent'].map(k=>s.config.firewall[k].enabled).join('');
	assert.equal(mode(next),'100');

	const consent = {ln_guest:{...requests.ln_guest,key:'',portal:'1'}};
	log=[];
	const restricted = await stage(next.config,plan(next,consent));
	assert.equal(mode(restricted),'011');

	assert.equal(log[0][2],'ln_guest_wan');
	assert.equal(log.length,3);
	const fp=restricted.config.firewall.ln_guest_portal, fc=restricted.config.firewall.ln_guest_consent;
	assert.equal(fp.dest_ip,'192.168.72.1'); assert.equal(fp.dest_port,'8888 8889'); assert.equal(fp.proto,'tcp');
	assert.equal(fc.dest,'wan'); assert.equal(fc.mark,'0x20000000/0x20000000'); assert.equal(fc.proto,'all');
	for (const rule of [fp,fc]) {
		assert.equal(rule.src,'ln_guest'); assert.equal(rule.family,'ipv4'); assert.equal(rule.target,'ACCEPT');
	}
	assert.deepEqual(plan(restricted,consent),[]);
	log=[];
	const cleared = await stage(restricted.config,plan(restricted,requests));
	assert.equal(mode(cleared),'100'); assert.equal(log.at(-1)[2],'ln_guest_wan');
	assert.deepEqual(cleared,next);
	const foreign = structuredClone(next); foreign.config.firewall.ln_iot.forward = 'ACCEPT';
	assert(reserved(foreign.config,profiles[0])); assert.throws(() => plan(foreign,one));
	log=[];
	const renamed = await stage(next.config,plan(next,{ln_iot:{...one.ln_iot,ssid:'New-name',key:''}}));
	assert.deepEqual(log,[['set','wireless','ln_iot',['ssid']]]);
	assert.equal(renamed.config.wireless.ln_iot.key,one.ln_iot.key);
	const locked = await stage(renamed.config,plan(renamed,consent));
	log=[]; current.radios.radio0.up = false;
	const disabled = await stage(locked.config,plan(locked,off));
	assert.equal(mode(disabled),'100');
	assert(log.slice(0,4).every(row => row[1] === 'wireless'));
	assert.equal(disabled.config.wireless.ln_iot.disabled,'1');
	assert.equal(disabled.config.dhcp.ln_iot.ignore,'1'); assert.equal(disabled.config.network.ln_iot.auto,'0');
	assert.deepEqual(plan(disabled,off),[]);
	current = fixture(); log=[]; fail='ln_iot_wan';
	await assert.rejects(stage(idle.config,plan(idle,one)));
	assert(!log.some(row => row[1] === 'wireless')); assert(!current.config.wireless.ln_iot);
	assert(reserved(current.config,profiles[0]));
	fail=null;
	for (const change of [
		s => s.radios.radio0.up = false,
		s => s.config.firewall.ln_iot.input = 'ACCEPT',
		s => s.config.wireless.ln_iot = section('ln_iot','wifi-iface',{ssid:'other admin'})
	]) {
		current=fixture(); log=[]; interrupt=change;
		await assert.rejects(stage(idle.config,plan(idle,one)));
		assert(!log.some(row => row[1] === 'wireless'), 'No SSID write after concurrent changes');
	}
	console.log('Segments checks passed: localization, ACLs, no-op, radio safety, conflicts, isolation, staged activation, key retention, disable and interrupted save.');
}

if (require.main === module) test().catch(e => { console.error(e); process.exitCode = 1; });
