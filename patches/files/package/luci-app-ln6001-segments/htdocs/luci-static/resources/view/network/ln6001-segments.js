// SPDX-License-Identifier: GPL-2.0-only
'use strict';
'require view';
'require form';
'require ui';
'require dom';
'require rpc';
'require uci';
'require validation';

const profiles = [
	{ id: 'ln_iot', title: _('IoT'), band: '2g', subnet: 71, encryption: 'psk2+ccmp', security: 'WPA2' },
	{ id: 'ln_guest', title: _('Guest'), band: '5g', subnet: 72, encryption: 'sae-mixed', security: 'WPA2/WPA3' },
	{ id: 'ln_work', title: _('Work'), band: '5g', subnet: 73, encryption: 'sae', security: 'WPA3' },
	{ id: 'ln_ai', title: _('AI'), band: '5g', subnet: 74, encryption: 'sae-mixed', security: 'WPA2/WPA3' }
];

const getRadios = rpc.declare({
	object: 'luci-rpc', method: 'getWirelessDevices', expect: { '': {} }, reject: true
});

const getInterfaces = rpc.declare({
	object: 'network.interface', method: 'dump', expect: { interface: [] }, reject: true
});

async function snapshot() {
	const [ network, wireless, dhcp, firewall, radios, interfaces ] = await Promise.all([
		uci.callLoad('network'), uci.callLoad('wireless'), uci.callLoad('dhcp'), uci.callLoad('firewall'),
		getRadios(), getInterfaces()
	]);
	return { config: { network, wireless, dhcp, firewall }, radios, interfaces };
}

function availableRadios(state) {
	const wireless = state.config.wireless;
	const ifaces = Object.values(wireless).filter(s => s['.type'] == 'wifi-iface');
	const on = value => /^(1|on|true|yes|enabled)$/i.test(value);
	return Object.keys(state.radios).filter(id => {
		const d = wireless[id], radio = state.radios[id];
		if (!radio.up || radio.pending || radio.disabled || d?.['.type'] != 'wifi-device' ||
		    on(d.disabled) || ![ '2g', '5g' ].includes(d.band))
			return false;

		const active = ifaces.filter(s => s.device == id && !on(s.disabled));
		if (active.some(s => s.mode != 'ap' || +s.multi_ap > 0 || on(s.wds) || s.mld || s.mld_id))
			return false;

		return (radio.interfaces || []).some(i => {
			const index = /^@wifi-iface\[(\d+)\]$/.exec(i.section);
			const s = index ? ifaces[+index[1]] : wireless[i.section];
			return i.ifname && active.includes(s) && !profiles.some(p => p.id == s['.name']);
		});
	});
}

// The bridge has no Ethernet ports. The segment gets no delegated IPv6 prefix.
function records(p, enabled, device, ssid, key, portal) {
	const id = p.id, bridge = 'br-' + id;
	const on = enabled ? '1' : '0', off = enabled ? '0' : '1';
	const wan = { src: id, dest: 'wan', family: 'ipv4' };
	const guest = [];
	if (id == 'ln_guest') {
		// The direct WAN path stays closed if the portal service is unavailable.
		const restricted = enabled && portal;
		wan.enabled = restricted ? '0' : '1';
		guest.push([ 'firewall', 'ln_guest_portal', 'rule', {
			name: 'ln_guest-Portal', src: id, family: 'ipv4', proto: 'tcp', dest_ip: '192.168.72.1',
			dest_port: '8888 8889', target: 'ACCEPT', enabled: restricted ? '1' : '0'
		} ], [ 'firewall', 'ln_guest_consent', 'rule', {
			name: 'ln_guest-Consent', src: id, dest: 'wan', family: 'ipv4', proto: 'all',
			mark: '0x20000000/0x20000000', target: 'ACCEPT', enabled: restricted ? '1' : '0'
		} ]);
	}
	return [
		[ 'firewall', id, 'zone', { name: id, network: [ id ], input: 'REJECT', output: 'ACCEPT', forward: 'REJECT' } ],
		[ 'firewall', id + '_dns', 'rule', {
			name: id + '-DNS', src: id, family: 'ipv4', proto: [ 'tcp', 'udp' ], dest_port: '53', target: 'ACCEPT'
		} ],
		[ 'firewall', id + '_dhcp', 'rule', {
			name: id + '-DHCP', src: id, family: 'ipv4', proto: 'udp', src_port: '68', dest_port: '67', target: 'ACCEPT'
		} ],
		[ 'firewall', id + '_wan', 'forwarding', wan ],
		...guest,
		[ 'network', id + '_br', 'device', { name: bridge, type: 'bridge' } ],
		[ 'network', id, 'interface', {
			proto: 'static', device: bridge, ipaddr: '192.168.' + p.subnet + '.1', netmask: '255.255.255.0',
			delegate: '0', auto: on
		} ],
		[ 'dhcp', id, 'dhcp', {
			interface: id, start: '100', limit: '120', leasetime: '12h', ignore: off, dhcpv4: 'server',
			ra: 'disabled', dhcpv6: 'disabled', ndp: 'disabled'
		} ],
		[ 'wireless', id, 'wifi-iface', {
			device, mode: 'ap', network: id, ssid, key, encryption: p.encryption,
			ieee80211w: p.encryption == 'sae' ? '2' : p.encryption == 'sae-mixed' ? '1' : '0',
			isolate: '1', disabled: off
		} ]
	];
}

function matches(config, rows) {
	return rows.every(([ pkg, id, type, opts ]) => {
		const s = config[pkg][id];
		return s?.['.type'] == type && !s['.anonymous'] &&
			Object.keys(s).every(k => k.startsWith('.') || Object.hasOwn(opts, k)) &&
			Object.keys(opts).every(k => opts[k] != null && JSON.stringify(s[k]) == JSON.stringify(opts[k]));
	});
}

// Never adopt partially configured or externally modified networks.
function reserved(config, p) {
	const id = p.id, br = 'br-' + id, w = config.wireless[id];
	const rows = records(p, w?.disabled == '0', w?.device, w?.ssid, w?.key,
		config.firewall.ln_guest_portal?.enabled == '1');
	// Earlier profiles relied on an implicit IPv4 server. Only accept
	// that exact shape, then stage the explicit option on the next save.
	if (config.dhcp[id] && config.dhcp[id].dhcpv4 == null)
		delete rows.find(r => r[0] == 'dhcp')[3].dhcpv4;
	if (rows.some(([ pkg, name ]) => config[pkg][name]) && !matches(config, rows))
		return true;

	const other = (pkg, test) => Object.entries(config[pkg]).some(([ name, s ]) =>
		!rows.some(r => r[0] == pkg && r[1] == name) && test(s));
	const coversBridge = value => value == br || (value.endsWith('+') && br.startsWith(value.slice(0, -1)));

	return other('network', s => s.name == br || s.device == br || s.device == '@' + id ||
			L.toArray(s.ports).includes(br) || s.interface == id) ||
		other('dhcp', s => L.toArray(s.interface).includes(id)) ||
		other('wireless', s => L.toArray(s.network).includes(id)) ||
		other('firewall', s => s.name == id || s.src == id || s.dest == id ||
			L.toArray(s.network).includes(id) || L.toArray(s.device).some(coversBridge) ||
			(s.src == '*' && s.enabled != '0' && (s.target == 'ACCEPT' || s['.type'] == 'forwarding')));
}

function overlaps(state, p) {
	const target = [ 192, 168, p.subnet ];
	function hit(addr, mask, route = false) {
		const [ host, suffix ] = String(addr).split('/');
		const ip = validation.parseIPv4(host);
		if (!ip) return false;
		let bits = suffix ?? mask ?? 32;
		if (String(bits).includes('.')) bits = validation.maskToPrefix(String(bits));
		if (bits == null || !Number.isInteger(+bits) || bits < 0 || bits > 32) return true;
		if (route && +bits == 0) return false;
		for (let i = 0; i < 3 && bits > 0; i++, bits -= 8)
			if ((ip[i] ^ target[i]) >> Math.max(0, 8 - bits))
				return false;
		return true;
	}
	return Object.values(state.config.network).some(s => s['.name'] != p.id &&
		(L.toArray(s.ipaddr).some(addr => hit(addr, s.netmask)) ||
			(s['.type'] == 'route' && hit(s.target, s.netmask, true)))) ||
		state.interfaces.some(s => s.interface != p.id &&
			((s['ipv4-address'] || []).some(a => hit(a.address, a.mask)) ||
			 (s.route || []).some(r => hit(r.target, r.mask, true))));
}

function validSSID(value) {
	return value && value.trim() == value && !/[\x00-\x1f\x7f]/.test(value) &&
		new TextEncoder().encode(value).length <= 32;
}

function validKey(value) {
	return /^[\x20-\x7e]{8,63}$/.test(value) && value.trim() == value;
}

function plan(state, values) {
	const { wireless, firewall } = state.config;
	const radios = availableRadios(state);
	const zones = Object.values(firewall).filter(s => s['.type'] == 'zone' && s.name == 'wan');
	const names = new Set(Object.values(wireless).filter(s => !Object.hasOwn(values, s['.name'])).map(s => s.ssid));
	const rows = [];

	for (const p of profiles) {
		const v = values[p.id], w = wireless[p.id];
		if (!v) continue;
		const enabled = v.enabled == '1';
		if (!enabled && (!w || w.disabled == '1')) continue;
		const device = enabled ? v.device : w.device;
		const ssid = enabled ? v.ssid : w.ssid;
		const key = (enabled && v.key) || w?.key;
		const next = records(p, enabled, device, ssid, key, v.portal == '1');
		if (reserved(state.config, p))
			throw new Error(_('This network is managed elsewhere. Review it under Network.'));
		if (enabled) {
			if (!validSSID(ssid) || names.has(ssid))
				throw new Error(_('Use a unique network name of 1 to 32 bytes.'));
			names.add(ssid);
			if (!validKey(key || ''))
				throw new Error(_('Use 8 to 63 printable ASCII characters without leading or trailing spaces.'));
		}
		if (matches(state.config, next)) continue;
		if (enabled) {
			if (!radios.includes(device) || (p.encryption != 'psk2+ccmp' && !L.hasSystemFeature('hostapd', 'sae')))
				throw new Error(_('Select an available access point that supports this security mode.'));
			if (zones.length != 1 || !L.toArray(zones[0].network).length || L.toArray(zones[0].network).includes('lan'))
				throw new Error(_('Check the WAN firewall zone before enabling a segment.'));
			if (overlaps(state, p))
				throw new Error(_('The subnet 192.168.%d.0/24 is already in use.').format(p.subnet));
		}
		rows.push(...next);
	}
	return rows;
}

async function stage(config, rows) {
	// Disable first. Stage and check the isolation rules before advertising an SSID.
	const isAP = row => row[0] == 'wireless' && row[3].disabled == '0';
	const rank = ([ pkg, id, , opts ]) => {
		if (pkg == 'wireless') return -1;
		if (id == 'ln_guest_wan') return opts.enabled == '1' ? 1 : -1;
		return 0;
	};
	const order = rows.filter(r => !isAP(r));
	async function write(batch) {
		const written = await Promise.allSettled(batch.map(async ([ pkg, id, type, opts ]) => {
			const old = config[pkg][id];
			if (!old) {
				if (await uci.callAdd(pkg, type, id, opts) != id) throw new Error();
			}
			else {
				const diff = Object.fromEntries(Object.entries(opts).filter(([ k, v ]) =>
					JSON.stringify(old[k]) != JSON.stringify(v)));
				if (Object.keys(diff).length) await uci.callSet(pkg, id, diff);
			}
		}));
		if (written.some(r => r.status == 'rejected')) throw new Error();
	}
	for (const phase of [ -1, 0, 1 ])
		await write(order.filter(r => rank(r) == phase));
	const checked = await snapshot();
	if (!matches(checked.config, order)) throw new Error();
	const aps = rows.filter(isAP);
	if (!aps.length) return checked;
	for (const [ , id, , opts ] of aps)
		if (JSON.stringify(config.wireless[id]) != JSON.stringify(checked.config.wireless[id]) ||
		    !availableRadios(checked).includes(opts.device)) throw new Error();
	await write(aps);
	const result = await snapshot();
	if (!matches(result.config, rows)) throw new Error();
	return result;
}

return view.extend({
	load: snapshot,

	render(state) {
		this.state = state;
		this.mount = E('div');
		return this.handleReset();
	},

	async handleReset() {
		this.notice?.remove();
		const state = this.state, radios = availableRadios(state);
		const data = {}, sections = {};
		for (const p of profiles) {
			const w = state.config.wireless[p.id];
			data[p.id] = {
				enabled: w?.disabled == '0' ? '1' : '0',
				portal: state.config.firewall.ln_guest_portal?.enabled || '0',
				ssid: w?.ssid || 'LN6001-' + p.id.slice(3),
				device: w?.device || radios.find(id => state.config.wireless[id].band == p.band) || radios[0]
			};
		}
		const m = new form.JSONMap(data, _('Wi-Fi Segments'),
			_('Each network has its own IPv4 subnet and DHCP. Clients can reach the WAN only and are isolated from one another. Applying changes may interrupt Wi-Fi.'));
		m.readonly = !L.hasViewPermission();
		for (const p of profiles) {
			const id = p.id, w = state.config.wireless[id];
			const s = m.section(form.NamedSection, id, id, p.title,
				_('%s · 192.168.%d.0/24').format(p.security, p.subnet));
			if (reserved(state.config, p)) {
				s.option(form.DummyValue, 'conflict', _('Unavailable')).cfgvalue = () =>
					_('This network is managed elsewhere. Review it under Network.');
				continue;
			}

			sections[id] = s;
			const enabled = s.option(form.Flag, 'enabled', _('Enable network'));
			enabled.rmempty = false;
			if (!radios.length && data[id].enabled != '1') enabled.readonly = true;

			const device = s.option(form.ListValue, 'device', _('Access point'));
			device.depends('enabled', '1');
			device.rmempty = false;
			for (const radio of radios)
				device.value(radio, state.config.wireless[radio].band == '2g' ? _('2.4 GHz') : _('5 GHz'));
			if (w && !radios.includes(w.device)) device.value(w.device, _('Unavailable'));

			const name = s.option(form.Value, 'ssid', _('Network name'));
			name.depends('enabled', '1');
			name.rmempty = false;
			name.validate = (sid, value) => validSSID(value) || _('Use a unique network name of 1 to 32 bytes.');

			const key = s.option(form.Value, 'key', _('Wi-Fi password'), w ?
				_('Leave blank to keep the current password.') : _('Use 8 to 63 printable ASCII characters without leading or trailing spaces.'));
			key.depends('enabled', '1');
			key.password = true;
			key.rmempty = !!w;
			key.validate = (sid, value) => (!value && !!w) || validKey(value) ||
				_('Use 8 to 63 printable ASCII characters without leading or trailing spaces.');
			if (id == 'ln_guest') {
				const portal = s.option(form.Flag, 'portal', _('Guest captive portal'),
					_('Require guests to accept before going online. If the portal stops, guests lose Internet access.'));
				portal.depends('enabled', '1');
				portal.rmempty = false;
			}
		}

		this.map = m;
		this.sections = sections;
		const panel = await m.render();
		for (const [ id, s ] of Object.entries(sections)) {
			for (const o of s.children) {
				const field = panel.querySelector('[id="' + o.cbid(id) + '"]');
				const input = field?.querySelector('input:not([type="hidden"]), select');
				if (input) input.setAttribute('aria-label', s.title + ' · ' + o.title);
				if (o.password && input) input.autocomplete = 'new-password';
			}
		}
		dom.content(this.mount, [
			radios.length ? null : E('div', { class: 'alert-message warning' }, [
				_('Start a standalone 2.4 or 5 GHz access point under Wireless before enabling a segment.')
			]),
			panel
		]);
		return this.mount;
	},

	async handleSave() {
		if (!L.hasViewPermission() || this.saving) return false;
		this.notice?.remove();
		this.saving = true;
		let writing = false;
		try {
			this.map.checkDepends();
			await this.map.parse();
			const values = {};
			for (const [ id, section ] of Object.entries(this.sections))
				values[id] = section.formvalue(id);

			const current = await snapshot();
			if (JSON.stringify(current.config) != JSON.stringify(this.state.config))
				throw new Error(_('Settings have changed. Reload this page before saving.'));
			const rows = plan(current, values);
			if (!rows.length) return true;
			writing = true;
			this.state = await stage(current.config, rows);
			await this.handleReset();
			await ui.changes.init();
			return true;
		}
		catch (e) {
			if (writing) await L.resolveDefault(ui.changes.init());
			const message = writing ? _('Saving stopped. Review and revert pending changes before retrying.') : e.message;
			this.notice = ui.addNotification(null, E('p', {}, [ document.createTextNode(message) ]), 'error');
			this.notice.setAttribute('role', 'alert');
			this.notice.scrollIntoView({ block: 'nearest' });
			return false;
		}
		finally {
			this.saving = false;
		}
	},

	async handleSaveApply(ev, mode) {
		if (await this.handleSave()) ui.changes.apply(mode == '0');
	}
});
