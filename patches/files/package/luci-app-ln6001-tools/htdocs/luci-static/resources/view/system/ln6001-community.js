// SPDX-License-Identifier: GPL-2.0-only
'use strict';
'require view';
'require rpc';

const localInfo = rpc.declare({ object: 'ln6001.community', method: 'info', reject: true });
const check = rpc.declare({ object: 'ln6001.community', method: 'check', reject: true, nobatch: true });
const report = rpc.declare({ object: 'ln6001.community', method: 'report', reject: true, nobatch: true });
const notes = 'https://github.com/ikm-san/ln6001-community/releases/tag/';

function validTag(tag) {
    if (typeof tag !== 'string' || tag.length !== 6 || !/^\d{6}$/.test(tag))
        return false;
    const year = 2000 + Number(tag.slice(0, 2));
    const month = Number(tag.slice(2, 4));
    const day = Number(tag.slice(4));
    return year >= 2026 && month >= 1 && month <= 12 && day >= 1 &&
        day <= new Date(Date.UTC(year, month, 0)).getUTCDate();
}

function current(data) {
    if (data?.model !== 'LN6001' || !validTag(data.date) ||
        !['release', 'development'].includes(data.build))
        return { build: 'unknown', date: 'unknown' };
    return { build: data.build, date: data.date };
}

function installed(data) {
    const local = current(data);
    if (local.build === 'unknown')
        return _('Installed version unavailable.');
    if (local.build === 'development')
        return _('Installed test build based on %s.').format(local.date);
    return _('Installed version %s.').format(local.date);
}

function compare(data, tag) {
    const local = current(data);
    if (local.build === 'unknown')
        return _('Latest release %s. The installed version could not be compared.').format(tag);
    if (local.build === 'development')
        return _('Latest release %s. Test builds cannot be compared by date.').format(tag);
    if (local.date > tag)
        return _('The installed version is newer than the latest release, %s.').format(tag);
    if (local.date === tag)
        return _('Your version matches the latest release, %s.').format(tag);
    return _('A newer release is available (%s).').format(tag);
}

// Rebuild the entire report from typed fields. Neither extra RPC keys nor
// free-form strings can reach the preview, the file name or the file contents.
function snapshot(data) {
    if (data?.model !== 'LN6001' || data.error)
        return null;
    const local = current(data);
    const bridge = ['up', 'down', 'dormant', 'lowerlayerdown'];
    const value = (key, allowed) => allowed.includes(data[key]) ? data[key] : 'unknown';
    return JSON.stringify({
        product: 'LN6001 Community Firmware',
        build: local.build,
        version: local.date,
        uptime: value('uptime', ['under 1h', '1h to 1d', '1d to 7d', '7d or more']),
        available_memory: value('available_memory', ['under 64 MiB', '64 to 256 MiB', '256 MiB or more']),
        mesh_role: value('mesh_role', ['off', 'controller', 'satellite']),
        mesh_state: value('mesh_state', ['idle', 'pairing', 'error', 'connected', 'degraded', 'offline', 'waiting']),
        backhaul: value('backhaul', ['none', 'ethernet', 'wireless']),
        wifi_sync: value('wifi_sync', ['idle', 'pending', 'applied', 'error']),
        internet_probe: value('internet_probe', ['neither', 'ipv4', 'ipv6', 'dual']),
        ai_bridge: value('ai_bridge', bridge),
        iot_bridge: value('iot_bridge', bridge)
    }, null, 2) + '\n';
}

function download(text) {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
    try {
        const link = E('a', { href: url, download: 'ln6001-diagnostics.txt', hidden: '' });
        document.body.appendChild(link);
        link.click();
        link.remove();
    }
    finally {
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
}

function action(label, run) {
    const button = E('button', { type: 'button', 'class': 'cbi-button cbi-button-action' }, label);
    button.addEventListener('click', async () => {
        if (button.hasAttribute('aria-disabled'))
            return;
        // Preserve keyboard focus while preventing a second concurrent request.
        button.setAttribute('aria-disabled', 'true');
        try { await run(); }
        finally { button.removeAttribute('aria-disabled'); }
    });
    return button;
}

function releases(data) {
    const version = E('p', {}, installed(data));
    const message = E('div', { role: 'status' });
    const links = E('div');
    const button = action(_('Check for updates'), async () => {
        links.replaceChildren();
        message.textContent = _('Checking GitHub…');
        const [info, result] = await Promise.all([
            L.resolveDefault(localInfo(), null), L.resolveDefault(check(), null)
        ]);
        version.textContent = installed(info);
        if (result?.error === 'limited') {
            message.textContent = _('GitHub is limiting requests. Try again later.');
            return;
        }
        if (result?.error === 'invalid' || (result && !result.error && !validTag(result.latest))) {
            message.textContent = _('The release information did not match LN6001 Community Firmware. Try again later.');
            return;
        }
        if (!result || result.error || !validTag(result.latest)) {
            message.textContent = _('Could not check for updates. If you use mesh, try on the main router. Otherwise, check your internet connection and try again.');
            return;
        }
        message.textContent = compare(info, result.latest);
        links.appendChild(E('a', {
            href: notes + result.latest, target: '_blank', rel: 'noopener noreferrer',
            referrerpolicy: 'no-referrer'
        }, _('View release notes on GitHub')));
    });

    return E('div', { 'class': 'cbi-section' }, [
        E('h3', {}, _('Firmware updates')),
        version,
        E('p', {}, _('The router contacts GitHub only when you check. It does not download or install firmware.')),
        E('p', {}, [button]), message, links
    ]);
}

function diagnostics() {
    const message = E('div', { role: 'status' });
    const output = E('div');
    const preview = action(_('Preview report'), async () => {
        output.replaceChildren();
        message.textContent = _('Reading router status…');
        const text = snapshot(await L.resolveDefault(report(), null));
        if (!text) {
            message.textContent = _('Could not read router status. Try previewing the report again.');
            return;
        }
        const content = E('pre', { tabindex: '0', 'aria-label': _('Report preview') });
        content.textContent = text;
        const save = action(_('Download report'), () => {
            try { download(text); }
            catch (e) { message.textContent = _('Download failed. Copy the text below instead.'); }
        });
        output.append(content, save);
        message.textContent = _('Review this text before attaching it to a GitHub issue.');
        preview.textContent = _('Refresh preview');
    });

    return E('div', { 'class': 'cbi-section' }, [
        E('h3', {}, _('Diagnostic report')),
        E('p', {}, _('Preview the firmware version, system health, mesh and network status. The report excludes logs, addresses, network names and passwords. Nothing is uploaded.')),
        E('p', {}, [preview]), message, output
    ]);
}

return view.extend({
    load: function() {
        return L.resolveDefault(localInfo(), null);
    },

    render: function(data) {
        return E([E('h2', {}, _('Community Firmware')), releases(data), diagnostics()]);
    },

    handleSaveApply: null,
    handleSave: null,
    handleReset: null
});
