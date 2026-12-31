// SPDX-License-Identifier: GPL-2.0-only
'use strict';
'require view';
'require form';
'require rpc';
'require uci';

const config = 'ln6001_trust';
const limit = 16;
const getHints = rpc.declare({
	object: 'luci-rpc', method: 'getHostHints', expect: { '': {} }, reject: true
});

function mac(value) {
	return typeof value == 'string' && /^[0-9a-f][02468ace](:[0-9a-f]{2}){5}$/i.test(value)
		&& value != '00:00:00:00:00:00' ? value.toUpperCase() : null;
}

function suggestions(hints) {
	const choices = new Map();
	for (const [ key, host ] of Object.entries(hints || {})) {
		const address = mac(key);
		if (address)
			choices.set(address, typeof host?.name == 'string' ? host.name : '');
	}
	return choices;
}

async function prerequisites() {
	const [ network, firewall ] = await Promise.all([
		uci.callLoad('network'), L.resolveDefault(uci.callLoad('firewall'), null)
	]);
	if (network.lnleaf)
		return { leaf: true, issue: _('Manage trusted devices on the main router.') };

	const iot = network.ln_iot, zone = firewall?.ln_iot;
	const members = L.toArray(zone?.network);
	if (iot?.['.type'] != 'interface' || iot.proto != 'static' || iot.device != 'br-ln_iot' ||
	    iot.auto != '1' || (firewall && (zone?.['.type'] != 'zone' || zone.name != 'ln_iot' ||
	    members.length != 1 || members[0] != 'ln_iot')))
		return { issue: _('Enable IoT under Network segments before allowing access.') };

	const defaults = Object.values(firewall || {}).filter(s => s['.type'] == 'defaults');
	const off = value => value == null || (typeof value == 'string' && /^(0|off|no|false|disabled)$/.test(value));
	if (defaults.length != 1 || !/^(1|on|yes|true|enabled)$/.test(defaults[0].auto_includes ?? '1'))
		return { issue: _('Check the firewall settings and reload this page before allowing access.') };
	if (!off(defaults[0].flow_offloading) || !off(defaults[0].flow_offloading_hw))
		return { issue: _('Turn off both software and hardware flow offloading in Firewall before allowing access.') };
	return {};
}

function validatePairs(rows, active) {
	if (active && !rows.length)
		throw new Error(_('Add a device pair before allowing access.'));
	if (rows.length > limit)
		throw new Error(_('Keep up to 16 device pairs.'));

	const seen = new Set();
	for (const [ index, row ] of rows.entries()) {
		const a = mac(row.client), b = mac(row.device);
		if (!a || !b)
			throw new Error(_('Enter two valid unicast MAC addresses for pair %d.').format(index + 1));
		if (a == b)
			throw new Error(_('Choose two different devices for pair %d.').format(index + 1));
		if (seen.has(a + b))
			throw new Error(_('Pair %d is already listed. Change or remove it.').format(index + 1));
		seen.add(a + b);
	}
}

function signature(sections) {
	return JSON.stringify(sections.map(s => [ s['.name'], s['.type'], s.enabled, s.discovery, s.client, s.device ]).sort());
}

return view.extend({
	async load() {
		const state = await prerequisites();
		if (!state.leaf)
			state.hints = suggestions(await L.resolveDefault(getHints(), {}));
		return state;
	},

	render(state) {
		if (state.leaf) {
			this.handleSave = this.handleSaveApply = this.handleReset = null;
			return E('div', {}, [ E('h2', {}, _('Trusted Devices')), E('p', {}, state.issue) ]);
		}

		const m = new form.Map(config, _('Trusted Devices'),
			_('Each main LAN client can start TCP and UDP connections to its paired IoT device. The IoT device can reply. AI devices stay isolated.'));
		if (!L.hasViewPermission()) m.readonly = true;

		const main = m.section(form.NamedSection, 'main', 'settings');
		const enabled = main.option(form.Flag, 'enabled', _('Allow access'),
			state.issue || _('Connect both devices first so the router can learn their addresses. If a device is asleep, wake it and try again.'));
		const discovery = main.option(form.Flag, 'discovery', _('Smart Home Discovery'),
			_('Allow AirPlay and HomeKit service queries only for permitted pairs. Turning off access also turns off discovery.'));
		enabled.default = discovery.default = '0';
		enabled.rmempty = discovery.rmempty = false;
		enabled.forcewrite = discovery.forcewrite = true;

		const pairs = m.section(form.TypedSection, 'pair', _('Device pairs'),
			_('Select or enter the MAC addresses for up to 16 pairs. On iPhone, choose Fixed for Private Wi-Fi Address on this network.'));
		pairs.anonymous = true;
		pairs.addremove = true;
		pairs.addbtntitle = _('Add pair');
		pairs.delbtntitle = _('Remove pair');

		function writeChanged(sid, option, value) {
			if (m.data.get(config, sid, option) !== value)
				m.data.set(config, sid, option, value);
		}
		const client = pairs.option(form.Value, 'client', _('Main LAN client MAC address'));
		const device = pairs.option(form.Value, 'device', _('IoT device MAC address'));
		for (const field of [ client, device ]) {
			field.rmempty = false;
			field.forcewrite = true;
			field.validate = (sid, value) => !!mac(value) || _('Enter a unicast MAC address with six groups of two hexadecimal digits separated by colons.');
			field.write = (sid, value) => {
				if (mac(m.data.get(config, sid, field.option)) != mac(value))
					m.data.set(config, sid, field.option, mac(value));
			};
		}

		const input = (field, sid) => m.findElement('id', field.cbid(sid))?.querySelector('input');
		function syncDiscovery() {
			const box = input(discovery, 'main');
			if (!box) return;
			const on = enabled.formvalue('main') == '1';
			box.disabled = !!m.readonly || !on;
			if (!on) box.checked = false;
		}
		enabled.onchange = syncDiscovery;
		enabled.write = (sid, value) => writeChanged(sid, 'enabled', value);
		discovery.write = (sid, value) => writeChanged(sid, 'discovery',
			enabled.formvalue(sid) == '1' ? value : '0');

		// Keep LuCI's text inputs and validation even when host hints are unavailable.
		const render = m.renderContents.bind(m);
		m.renderContents = async () => {
			const root = await render();
			// Keep the native Japanese Reset label legible on small phones.
			root.appendChild(E('style', {}, '@media(max-width:375px){#cbi-ln6001_trust~.cbi-page-actions>.cbi-button-reset{padding-inline:0}}'));
			const ids = pairs.cfgsections();
			const add = root.querySelector('.cbi-button-add');
			if (add) add.disabled = !!m.readonly || ids.length >= limit;
			if (state.issue && enabled.formvalue('main') != '1')
				input(enabled, 'main').disabled = true;
			syncDiscovery();
			for (const flag of [ enabled, discovery ])
				input(flag, 'main')?.setAttribute('aria-label', flag.title);
			const suggest = !m.readonly && state.hints.size && ids.length;
			if (suggest)
				root.appendChild(E('datalist', { id: 'ln6001-trust-hints' }, Array.from(state.hints,
					([ value, label ]) => E('option', { value, label: label || value }))));
			for (const [ index, id ] of ids.entries()) {
				for (const field of [ client, device ]) {
					const el = input(field, id);
					el.setAttribute('aria-label', _('Pair %d, %s').format(index + 1, field.title));
					el.autocomplete = 'off';
					if (suggest) el.setAttribute('list', 'ln6001-trust-hints');
				}
				root.querySelector('button[data-section-id="' + id + '"]')?.setAttribute(
					'aria-label', _('Remove pair %d').format(index + 1));
			}
			return root;
		};

		// TypedSection normally saves on add/remove. Keep incomplete rows local until Save.
		async function edit(remove) {
			if (m.readonly || !L.hasViewPermission()) return;
			const ids = pairs.cfgsections();
			if (remove ? !ids.includes(remove) : ids.length >= limit) return;
			for (const flag of [ enabled, discovery ])
				flag.cfgvalue('main', remove && ids.length == 1 ? '0' : flag.formvalue('main'));
			for (const id of ids)
				for (const field of [ client, device ])
					field.cfgvalue(id, field.formvalue(id));

			if (remove) m.data.remove(config, remove);
			const focusId = remove ? ids[ids.indexOf(remove) + 1] || ids[ids.indexOf(remove) - 1] : m.data.add(config, 'pair');
			const root = await m.renderContents();
			(focusId ? input(client, focusId) : root.querySelector('.cbi-button-add'))?.focus();
		}
		pairs.handleAdd = () => edit(null);
		pairs.handleRemove = id => edit(id);
		m.reset = () => {
			m.data.unload(config);
			return m.render();
		};

		const load = m.load.bind(m), parse = m.parse.bind(m);
		let baseline;
		m.load = async () => {
			await load();
			baseline = signature(m.data.sections(config));
		};
		m.parse = async () => {
			if (m.readonly || !L.hasViewPermission())
				throw new Error(_('These settings are read-only.'));
			const [ current, saved ] = await Promise.all([ prerequisites(), uci.callLoad(config) ]);
			const active = enabled.formvalue('main') == '1';
			if (current.leaf || (active && current.issue)) throw new Error(current.issue);
			if (saved.main?.['.type'] != 'settings' || signature(Object.values(saved)) != baseline)
				throw new Error(_('Settings have changed. Reload this page before saving.'));
			validatePairs(pairs.cfgsections().map(id => pairs.formvalue(id)), active);
			return parse();
		};
		return m.render();
	}
});
