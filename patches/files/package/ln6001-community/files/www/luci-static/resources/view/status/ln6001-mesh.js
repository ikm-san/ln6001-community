// SPDX-License-Identifier: GPL-2.0-only
'use strict';
'require view';
'require rpc';
'require poll';
'require dom';
'require ui';

const status = rpc.declare({ object: 'ln6001.mesh', method: 'status', reject: true });
const action = rpc.declare({ object: 'ln6001.mesh', method: 'action', params: ['command'], reject: true });
const ja = /^ja\b/i.test(document.documentElement.lang);
const t = (en, jp) => ja ? jp : _(en);
const roles = { off: t('Disabled', '無効'), controller: t('Controller', '親機'), satellite: t('Satellite', '子機') };
const states = {
    idle: t('Idle', '待機中'), pairing: t('Pairing', 'ペアリング中'), error: t('Setup failed', '設定に失敗しました'),
    connected: t('Connected', '接続済み'), degraded: t('Limited connectivity', '一部の接続に問題があります'),
    offline: t('Offline', 'オフライン'), waiting: t('Setting up the connection', '接続を準備しています')
};
const paths = { none: t('None', 'なし'), ethernet: t('Ethernet', '有線 LAN'), wireless: 'Wi-Fi' };
const sync = {
    idle: t('Idle', '待機中'), pending: t('Pending', '反映待ち'),
    applied: t('Applied', '反映済み'), error: t('Failed', '同期に失敗しました')
};

function row(label, value, header = false) {
    const cell = (text) => E(header ? 'th' : 'td', { 'class': header ? 'th left' : 'td left' },
        [ document.createTextNode(text) ]);
    return E('tr', { 'class': 'tr' }, [ cell(label), cell(value) ]);
}

const labels = {
    pair: t('Pair', 'ペアリングする'), cancel: t('Cancel pairing', 'ペアリングを中止'),
    leave: t('Leave mesh', 'メッシュから離脱')
};
const reasons = {
    timeout: t('Pairing timed out. Start again on the main router.', '時間切れです。親機からやり直してください。'),
    unsupported: t('This router or Wi-Fi configuration cannot use mesh.', 'この機器または Wi-Fi 設定ではメッシュを利用できません。'),
    busy: t('The router is busy. Try again in a moment.', '処理中です。しばらくしてからやり直してください。'),
    overlap: t('Several routers are pairing. Start pairing on just one main router.',
        '複数の親機がペアリング中です。親機を 1 台だけペアリング待ちにしてください。'),
    failed: t('Setup failed. Check both routers and try again.', '設定に失敗しました。両方のルーターを確認してやり直してください。'),
    invalid: t('Check the Wi-Fi settings on both routers before trying again.', '両方のルーターの Wi-Fi 設定を確認してやり直してください。'),
    interrupt: t('Setup was interrupted. Check both routers before trying again.', '設定が中断されました。両方のルーターを確認してやり直してください。'),
    port: t('LAN4 is unavailable. Unplug LAN4 on both routers and try again.',
        'LAN4 を使用できません。両方の機器の LAN4 ケーブルを抜き、もう一度お試しください。'),
    wireless: t('Check that both Wi-Fi radios are available on 5 GHz and 6 GHz.', '5 GHz と 6 GHz の Wi-Fi が両方とも利用できるか確認してください。')
};
const reason = code => Object.hasOwn(reasons, code) ? reasons[code] : reasons.failed;

const disconnect = t('Unplug LAN4 on both routers before pairing or leaving the mesh. Keep the second router’s WAN port unplugged.',
    'ペアリング時と離脱時は、親機と子機の LAN4 ケーブルを抜いてください。子機の WAN ポートには何も接続しないでください。');
const wiring = t('Pairing reserves LAN4 on both routers. For a wired link, connect their LAN4 ports directly after pairing. The other LAN ports on the second router are for local management only.',
    'ペアリングすると、両方の LAN4 がメッシュ専用になります。有線でつなぐ場合は、ペアリング完了後に LAN4 同士を直接接続します。子機のほかの LAN ポートは子機の管理専用です。');

function commandFor(data) {
    if (!data || !Object.hasOwn(roles, data.role) || !Object.hasOwn(states, data.state) ||
        !Object.hasOwn(paths, data.transport) || !Object.hasOwn(sync, data.sync) ||
        !Array.isArray(data.links) || !Array.isArray(data.peers))
        return null;
    if (data.state === 'pairing' || data.state === 'waiting')
        return 'cancel';
    return data.role === 'off' ? 'pair' : 'leave';
}

function details(data, command, admin) {
    const paragraph = msg => E('p', {}, msg);
    if (!command)
        return paragraph(t('Mesh status is unavailable. Retrying automatically.',
            'メッシュの状態を取得できません。自動的に再試行します。'));

    const parts = [];
    if (data.state === 'error' || data.reason)
        parts.push(paragraph(reason(data.reason)));

    if (command === 'pair') {
        if (data.state !== 'error')
            parts.push(paragraph(t('Mesh is off.', 'メッシュは無効です。')));
        if (admin) {
            parts.push(E('h3', {}, t('Connect two routers', 'ルーターを 2 台接続する')));
            parts.push(E('ol', {}, [
                E('li', {}, disconnect),
                E('li', {}, t('Place the new satellite next to the main router. It listens for Bluetooth during the first five minutes after a clean installation or factory reset.',
                    '子機を親機のすぐそばに置きます。子機は新規インストール後または初期化後の初回起動時に、5 分間だけ Bluetooth で親機を探します。')),
                E('li', {}, t('On the main router only, briefly press WPS once or select Pair. The satellite joins automatically.',
                    '親機の WPS ボタンを短く 1 回押すか、親機で「ペアリングする」を選びます。子機の操作は不要です。'))
            ]));
            parts.push(paragraph(t('Pair in a private area. Bluetooth proximity cannot verify who owns a nearby router.',
                '近くの機器の所有者は確認できないため、第三者が近くにいない場所で操作してください。')));
            parts.push(paragraph(t('For ordinary WPS with a Wi-Fi client, hold WPS for 3–8 seconds before mesh setup. After setup, press it briefly.',
                'Wi-Fi 端末を WPS で接続するには、メッシュ設定前はボタンを 3～8 秒間長押しし、設定後は短く押します。')));
            parts.push(paragraph(wiring));
        }
        return E('div', {}, parts);
    }

    if (command === 'cancel') {
        parts.push(paragraph(data.role === 'controller' && data.state === 'pairing'
            ? t('Waiting for a nearby satellite. Leave its WAN port unplugged. No button press is needed on it.',
                '近くの子機を待っています。子機の WAN ポートには何も接続せず、ボタンも押さずにお待ちください。')
            : t('Pairing is in progress. Keep both routers powered on.', 'ペアリング中です。両方のルーターの電源を入れたままお待ちください。')));
        return E('div', {}, parts);
    }

    const online = data.state === 'connected' || data.state === 'degraded';
    const fields = [
        row(t('Status', '状態'), states[data.state]),
        row(t('This router', 'この機器の役割'), roles[data.role]),
        row(t('Router connection', 'ルーター間の接続'), online ? paths[data.transport] : paths.none)
    ];
    const bands = ['5 GHz', '6 GHz'].filter(b => data.links.includes(b));
    if (online && data.transport === 'wireless' && bands.length)
        fields.push(row(t('Active bands', '使用中の周波数帯'), bands.join(' / ')));
    fields.push(row(t('Wi-Fi settings sync', 'Wi-Fi 設定の同期'), sync[data.sync]));
    parts.push(E('table', { 'class': 'table' }, fields));

    const peers = (online ? data.peers : []).filter(p => p && typeof p.address === 'string' &&
        /^([0-9a-f]{2}:){5}[0-9a-f]{2}$/i.test(p.address));
    parts.push(E('h3', {}, t('Connected nodes', '接続中のノード')));
    if (peers.length && data.transport === 'ethernet')
        parts.push(E('table', { 'class': 'table' }, peers.map(p => row(t('MAC address', 'MAC アドレス'), p.address))));
    else if (peers.length)
        parts.push(E('table', { 'class': 'table' }, [
            row(t('MAC address', 'MAC アドレス'), t('Signal strength', '信号強度'), true),
            ...peers.map(p => row(p.address, Number.isFinite(p.signal) && p.signal < 0
                ? p.signal + ' dBm' : t('Unavailable', '不明')))
        ]));
    else
        parts.push(paragraph(t('No nodes connected.', '接続中のノードはありません。')));
    if (admin && data.transport !== 'ethernet')
        parts.push(paragraph(wiring));
    return E('div', {}, parts);
}

function confirmChange(command, button, submit) {
    const pair = command === 'pair';
    const close = () => { ui.hideModal(); button.focus(); };
    const cancel = E('button', {
        type: 'button', 'class': 'btn cbi-button', 'data-modal-cancel': '1', click: close
    }, t('Cancel', 'キャンセル'));
    const proceed = E('button', {
        type: 'button', 'class': 'btn cbi-button ' + (pair ? 'cbi-button-apply' : 'cbi-button-negative'),
        click: () => { close(); submit(); }
    }, labels[command]);
    ui.showModal(pair ? t('Pair this router?', 'ペアリングしますか？') :
        t('Leave the mesh?', 'メッシュから離脱しますか？'), [
        E('p', {}, pair
            ? t('Wi-Fi will disconnect briefly. Both routers will use the main router’s Wi-Fi names and passwords on all bands.',
                'Wi-Fi が一時的に切断されます。全周波数帯で親機の Wi-Fi 名とパスワードを両方の機器に適用します。')
            : t('Wi-Fi will disconnect briefly. The controller keeps its current Wi-Fi names and passwords. The satellite restores its own settings.',
                'Wi-Fi が一時的に切断されます。親機は現在の Wi-Fi 名とパスワードを引き続き使います。子機はペアリング前の設定に戻ります。')),
        E('p', {}, disconnect),
        ...(pair ? [ E('p', {}, wiring) ] : []),
        E('div', { 'class': 'right', keydown: ev => {
            if (ev.key === 'Tab') {
                ev.preventDefault();
                (ev.target === cancel ? proceed : cancel).focus();
            }
        } }, [ cancel, ' ', proceed ])
    ]);
    cancel.focus();
}

return view.extend({
    load() {
        return L.resolveDefault(status(), null);
    },
    render(data) {
        const admin = L.hasViewPermission() === true;
        const body = E('div');
        const message = E('p', { role: 'status' });
        const controls = E('div');
        const button = E('button', { type: 'button', 'class': 'btn cbi-button' });
        let current, busy = false, serial = 0;

        const update = next => {
            const cmd = commandFor(next);
            if (cmd !== current)
                message.textContent = '';
            current = cmd;
            dom.content(body, [ details(next, cmd, admin) ]);
            if (cmd && admin && !button.parentNode) controls.appendChild(button);
            else if (!cmd) button.remove();
            button.disabled = busy || !cmd;
            button.textContent = labels[cmd] || '';
            button.classList.toggle('cbi-button-action', cmd === 'pair');
        };
        const refresh = async () => {
            const request = ++serial;
            const next = await this.load();
            if (request === serial)
                update(next);
        };
        const apply = async command => {
            if (busy || !admin || command !== current)
                return;
            busy = true;
            ++serial;
            button.disabled = true;
            message.textContent = t('Request in progress…', '処理中です…');
            const result = await L.resolveDefault(action(command), null);
            await refresh();
            busy = false;
            button.disabled = !current;
            message.textContent = !result
                ? t('Could not confirm the request. Check the router before trying again.',
                    '結果を確認できません。再試行する前に機器の状態を確認してください。')
                : result.ok === true ? '' : reason(result.reason);
            if (current)
                button.focus();
        };
        if (admin) {
            button.addEventListener('click', () => {
                const cmd = current;
                if (!cmd || busy) return;
                if (cmd === 'cancel') apply(cmd);
                else confirmChange(cmd, button, () => apply(cmd));
            });
        }
        update(data);
        poll.add(() => busy ? Promise.resolve() : refresh(), 5);
        return E('div', {}, [
            E('h2', {}, t('Mesh', 'メッシュ')),
            E('div', { 'class': 'cbi-section' }, [ body, message, controls ])
        ]);
    },
    handleSaveApply: null,
    handleSave: null,
    handleReset: null
});
