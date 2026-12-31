// SPDX-License-Identifier: GPL-2.0-only
'use strict';
'require view';
'require form';
'require dom';
'require ui';
'require rpc';
'require uci';

const queue = 'ln6001_ipoe';
const getInterfaces = rpc.declare({
	object: 'network.interface', method: 'dump', expect: { interface: [] }, reject: true
});
const getStartup = rpc.declare({
	object: 'rc', method: 'list', expect: { '': {} }, reject: true
});

function kbit(value) {
	if (typeof value != 'string' || !/^\d{1,5}(?:\.\d{1,3})?$/.test(value)) return 0;
	const rate = Math.round(Number(value) * 1000);
	return rate >= 100 && rate <= 10000000 ? rate : 0;
}

function limits(v) {
	const down = kbit(v.down), up = kbit(v.up);
	if (!down || !up || ![ '90', '85' ].includes(v.percent) || ![ '38', '42' ].includes(v.overhead))
		return null;
	return {
		download: String(Math.floor(down * v.percent / 100)),
		upload: String(Math.floor(up * v.percent / 100))
	};
}

function preset(v) {
	const rates = limits(v);
	if (!rates || ![ '0', '1' ].includes(v.enabled))
		throw new Error(_('Check both measured speeds and the preset.'));

	// Shape the outer WAN once. It already carries the IPv6 encapsulation.
	// piece_of_cake redirects all protocols to the IFB for the download limit.
	return {
		ln6001_preset: '1', ln6001_percent: v.percent, ln6001_down: v.down, ln6001_up: v.up,
		enabled: v.enabled, interface: 'wan', qdisc: 'cake', script: 'piece_of_cake.qos',
		...rates, qdisc_advanced: '1', qdisc_really_really_advanced: '1', iqdisc_opts: 'ingress',
		linklayer: 'ethernet', linklayer_advanced: '1', linklayer_adaptation_mechanism: 'cake',
		overhead: v.overhead, tcMPU: '84'
	};
}

function fields(q) {
	if (!q) return { enabled: '0', percent: '90', overhead: '42', down: '', up: '' };
	const v = { enabled: q.enabled, percent: q.ln6001_percent, overhead: q.overhead,
		down: q.ln6001_down, up: q.ln6001_up };
	if (q['.type'] != 'queue' || ![ '0', '1' ].includes(v.enabled) || !limits(v)) return null;
	const expected = preset(v);
	// A saved queue edited in SQM QoS belongs to its owner. Never restore
	// preset values over a changed rate, device or custom qdisc option.
	if (Object.keys(expected).some(k => expected[k] !== q[k]) ||
	    Object.keys(q).some(k => k[0] != '.' && !Object.hasOwn(expected, k) &&
	        ![ 'debug_logging', 'verbosity' ].includes(k))) return null;
	return v;
}

function unavailable(sqm, net, firewall, interfaces, startup) {
	const on = value => /^(1|true|yes|on|enabled)$/i.test(value);
	if (net.lnleaf) return _('Set up SQM on the main router.');
	if (Object.entries(sqm).some(([ id, q ]) =>
	    id != queue && q['.type'] == 'queue' && q.enabled !== '0'))
		return _('Review the other queues in SQM QoS before enabling a preset.');
	if (Object.values(firewall).some(s => s['.type'] == 'defaults' && on(s.flow_offloading_hw)))
		return _('Turn off hardware flow offloading in Firewall before enabling a preset.');
	if (!on(startup?.sqm?.enabled))
		return _('Enable sqm under System > Startup, then reload this page.');

	const ports = Object.values(net).filter(s => s['.type'] == 'device' && s.type == 'bridge');
	const direct = [ 'wan', 'wan6' ].filter(id => net[id]?.['.type'] == 'interface' &&
		[ 'dhcp', 'dhcpv6', 'static' ].includes(net[id].proto));
	const shared = direct.every(id => {
		const n = net[id];
		return (n.device == 'wan' || (id == 'wan6' && n.device == '@wan' && net.wan?.device == 'wan')) &&
			!interfaces.some(i => i.interface == id && i.up && i.l3_device != 'wan');
	});
	const uplink = interfaces.some(i => direct.includes(i.interface) && i.up && !i.pending && i.l3_device == 'wan');
	if (!shared || !uplink || ports.some(s => [s.ports].flat().includes('wan')) ||
	    [ net.wan, net.wan6 ].some(n => n?.proto == 'pppoe'))
		return _('Connect IPoE to the WAN port and reload. For a different uplink, use SQM QoS.');
	return '';
}

async function snapshot() {
	const [ sqm, network, firewall, interfaces, startup ] = await Promise.all([
		uci.callLoad('sqm'), uci.callLoad('network'), uci.callLoad('firewall'),
		getInterfaces(), getStartup()
	]);
	const q = sqm[queue], values = fields(q);
	const blocked = values ? unavailable(sqm, network, firewall, interfaces, startup)
		: _('This queue has custom settings. Manage it in SQM QoS.');
	return { q, values, blocked };
}

function changes(state, v) {
	if (!state.values || ![ '0', '1' ].includes(v.enabled))
		throw new Error(_('Review the queue in SQM QoS.'));
	if (v.enabled == '0') return state.q?.enabled == '1' ? { enabled: '0' } : {};
	if (state.blocked) throw new Error(state.blocked);
	return Object.fromEntries(Object.entries(preset(v)).filter(([ k, val ]) => state.q?.[k] !== val));
}

return view.extend({
	load() {
		return L.resolveDefault(snapshot(), null);
	},

	render(state) {
		this.state = state;
		this.mount = E('div');
		return this.handleReset();
	},

	addFooter() {
		// Let the native actions wrap before Bootstrap truncates Japanese Reset.
		const footer = this.super('addFooter', []);
		const actions = footer.querySelector('.cbi-page-actions');
		actions.style.flexWrap = 'wrap';
		for (const button of actions.querySelectorAll('button'))
			button.style.minWidth = 'max-content';
		return footer;
	},

	async handleReset() {
		this.notice?.remove();
		const state = this.state;
		const issue = state ? state.blocked : _('Could not read the SQM settings. Reload this page to try again.');
		const m = new form.JSONMap({ line: { ...state?.values } }, _('IPoE SQM presets'),
			_('CAKE limits both IPv4 and IPv6 at the WAN port. Shaping can reduce peak speed and increase CPU use.'));
		m.readonly = !L.hasViewPermission() || !!issue && state?.values?.enabled != '1';
		const s = m.section(form.NamedSection, 'line', 'line');
		this.map = m;
		this.section = s;
		if (state?.values && (!issue || state.values.enabled == '1')) {
			const on = s.option(form.Flag, 'enabled', _('Enable CAKE on WAN'));
			on.rmempty = false;
			if (!issue) {
				const profile = s.option(form.ListValue, 'percent', _('Preset'),
					_('Enter measured speeds from a wired test with SQM off. The preset leaves room for fluctuations.'));
				profile.value('90', _('IPoE (90%)'));
				profile.value('85', _('MAP-E / DS-Lite (85%)'));
				const down = s.option(form.Value, 'down', _('Download (Mbit/s)'));
				const up = s.option(form.Value, 'up', _('Upload (Mbit/s)'));
				for (const o of [ down, up ])
					o.validate = (sid, value) => !!kbit(value) ||
						_('Enter 0.1 to 10000 Mbit/s with up to three decimal places.');
				const framing = s.option(form.ListValue, 'overhead', _('Ethernet overhead'),
					_('Allow one VLAN tag if unsure. The WAN port already counts the outer IPv6 header.'));
				framing.value('42', _('One VLAN tag (42 bytes)'));
				framing.value('38', _('Untagged (38 bytes)'));
				const output = E('span', { 'aria-live': 'polite' });
				const result = s.option(form.DummyValue, 'limits', _('CAKE limits'));
				result.renderWidget = () => output;
				this.preview = () => {
					const rates = limits(s.formvalue('line'));
					output.textContent = rates
						? _('Download %s kbit/s, upload %s kbit/s').format(rates.download, rates.upload)
						: _('Enter both measured speeds.');
				};
				for (const o of [ profile, down, up, framing, result ]) {
					o.depends('enabled', '1');
					if (o != result) o.rmempty = false;
				}
			}
		}
		const panel = await m.render();
		for (const o of s.children) {
			const field = panel.querySelector('[id="' + o.cbid('line') + '"]');
			const input = field?.querySelector('input:not([type="hidden"]), select');
			if (input) input.setAttribute('aria-label', o.title);
			if (input?.type == 'text') {
				input.inputMode = 'decimal';
				// Pasting on a phone does not necessarily emit a keyup event.
				input.addEventListener('input', () => o.getUIElement('line')?.triggerValidation());
			}
		}
		if (!issue) {
			panel.addEventListener('input', this.preview);
			panel.addEventListener('change', this.preview);
			this.preview();
		}
		dom.content(this.mount, [ panel,
			issue ? E('div', { class: 'alert-message warning', role: 'alert' }, [ issue ]) : null,
			E('p', {}, [ E('a', { href: L.url('admin/network/sqm') }, _('Open SQM QoS')) ])
		]);
		return this.mount;
	},

	async handleSave() {
		if (!L.hasViewPermission() || this.map.readonly || this.saving) return false;
		this.notice?.remove();
		this.saving = true;
		let writing = false;
		try {
			this.map.checkDepends();
			await this.map.parse();
			const v = this.section.formvalue('line');
			const current = await snapshot();
			if (JSON.stringify(current.q) !== JSON.stringify(this.state.q))
				throw new Error(_('The queue changed. Reload this page before saving.'));
			const diff = changes(current, v);
			if (!Object.keys(diff).length) return true;
			writing = true;
			if (current.q) await uci.callSet('sqm', queue, diff);
			else if (await uci.callAdd('sqm', 'queue', queue, diff) != queue) throw new Error();
			const stored = await snapshot();
			if (!stored.values || Object.keys(diff).some(k => stored.q?.[k] !== diff[k])) throw new Error();
			this.state = stored;
			await this.handleReset();
			await ui.changes.init();
			return true;
		}
		catch (e) {
			if (writing) await L.resolveDefault(ui.changes.init());
			const text = writing ? _('Saving stopped. Review and revert pending changes before retrying.') : e.message;
			this.notice = ui.addNotification(null, E('p', {}, [ document.createTextNode(text) ]), 'error');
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
