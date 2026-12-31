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
    'width-auto': t('Use automatic widths', '帯域幅を自動調整'),
    'width-fixed': t('Use configured widths', '設定した帯域幅に戻す'),
    leave: t('Leave mesh', 'メッシュから離脱'),
    add: t('Add satellite', '子機を追加'), 'cancel-add': t('Cancel pairing', 'ペアリングを中止')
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
    clients: t('Unplug LAN1 and LAN3 on the satellite before leaving the mesh.', 'メッシュから離脱する前に、子機の LAN1 と LAN3 を抜いてください。'),
    port: t('LAN4 is unavailable. Unplug LAN4 on both routers and try again.',
        'LAN4 を使用できません。両方の機器の LAN4 ケーブルを抜き、もう一度お試しください。'),
    wireless: t('Check that both Wi-Fi radios are available on 5 GHz and 6 GHz.', '5 GHz と 6 GHz の Wi-Fi が両方とも利用できるか確認してください。')
};
const reason = code => Object.hasOwn(reasons, code) ? reasons[code] : reasons.failed;

const disconnect = t('Unplug LAN4 on both routers before pairing or leaving the mesh. Keep the second router’s WAN port unplugged.',
    'ペアリング時と離脱時は、親機と子機の LAN4 ケーブルを抜いてください。子機の WAN ポートには何も接続しないでください。');
const wiring = t('On the satellite, use LAN1 and LAN3 for client devices only and LAN2 for local management. Only the first satellite can use a direct LAN4 connection to the controller.',
    '子機の LAN1 と LAN3 は端末専用、LAN2 は管理用です。親機と LAN4 同士で有線接続できるのは、1 台目の子機だけです。');
const invitation = t('Place one new satellite nearby. Keep its WAN and LAN ports unplugged. Start pairing within five minutes of its first boot after installation or reset. No button press is needed on the satellite.',
    '追加する子機を 1 台だけ親機のそばに置き、WAN と LAN には何も接続しないでください。新規インストールまたは初期化後の初回起動から 5 分以内にペアリングを開始します。子機の操作は不要です。');
const privacy = t('Pair in a private area. Bluetooth proximity cannot verify who owns a nearby router.',
    '近くの機器の所有者は確認できないため、第三者が近くにいない場所で操作してください。');
const signal = p => Number.isFinite(p.signal) && p.signal < 0 ? p.signal + ' dBm' : t('Unavailable', '不明');
const isPeer = p => p && typeof p.address === 'string' && /^([0-9a-f]{2}:){5}[0-9a-f]{2}$/i.test(p.address);

function radioRows(data, bands) {
    const rows = bands.map(band => {
        const width = data.widths?.[band];
        const valid = [20, 40, 80, 160, 320].includes(width) && (band === '6 GHz' || width <= 160);
        return row(band, valid ? width + ' MHz' : t('Width unavailable', '帯域幅不明'));
    });
    return rows;
}

function peerRows(peer) {
    const rows = [];
    const rate = n => Number.isFinite(n) && n > 0 && n <= 100000 ? n.toLocaleString(ja ? 'ja-JP' : 'en-US') + ' Mbit/s' : t('Unavailable', '不明');
    if (peer)
        rows.push(row(t('Signal strength', '信号強度'), signal(peer)),
            row(t('TX rate', '送信レート'), rate(peer.tx)),
            row(t('RX rate', '受信レート'), rate(peer.rx)));
    return rows;
}

function widthRows(data) {
    if (!['auto', 'fixed'].includes(data.width_mode)) return [];
    const auto = data.width_mode === 'auto';
    const rows = [row(t('Backhaul width', 'バックホールの帯域幅'),
        auto ? t('Automatic', '自動調整') : t('Wi-Fi settings', 'Wi-Fi の設定に従う'))];
    const state = {
        monitoring: t('Monitoring signal and airtime', '電波強度と混雑状況を測定中'),
        waiting: t('Waiting for an idle, stable link', '接続が安定し、通信が少なくなるまで待機中'),
        settling: t('Checking the new width', '変更後の接続を確認中'),
        failed: t('Could not verify the change. Restoring the previous width.',
            '変更後の接続を確認できないため、元の帯域幅に戻します。')
    };
    if (Object.hasOwn(state, data.width_state))
        rows.push(row(t('Adjustment', '調整状況'), state[data.width_state]));
    const load = data.width_busy;
    if (auto && Array.isArray(load) && load.length === 2 &&
        load.every(v => Number.isInteger(v) && v >= 0 && v <= 100))
        rows.push(row(t('Estimated other airtime', '他の通信による推定使用率'),
            '5 GHz ' + load[0] + '% / 6 GHz ' + load[1] + '%'));
    return rows;
}

function memberRows(data) {
    const rows = [];
    for (const m of data.satellites) {
        const wired = m.transport === 'ethernet';
        const bands = ['5 GHz', '6 GHz'].filter(b => m.links.includes(b));
        const peer = m.peers.find(isPeer);
        const online = wired || bands.length > 0;
        const path = wired ? paths.ethernet : (online ? bands.join(' / ') : states.offline);
        const title = t('Satellite ', '子機 ') + m.slot;
        rows.push(row(title, path, true));
        if (online && peer) {
            rows.push(row(t('MAC address', 'MAC アドレス'), peer.address));
        }
        if (!wired)
            rows.push(...radioRows(data, bands), ...peerRows(peer));
        if (online)
            rows.push(row(t('Wi-Fi settings sync', 'Wi-Fi 設定の同期'), sync[m.sync]));
    }
    return rows;
}

function commandFor(data) {
    if (!data || !Object.hasOwn(roles, data.role) || !Object.hasOwn(states, data.state) ||
        !Object.hasOwn(paths, data.transport) || !Object.hasOwn(sync, data.sync) ||
        !Array.isArray(data.links) || !Array.isArray(data.peers))
        return null;
    if (data.state === 'pairing' || data.state === 'waiting')
        return 'cancel';
    if (data.role === 'controller' && data.satellites != null) {
        if (!Array.isArray(data.satellites) || data.satellites.length > 3 ||
            !data.satellites.every((m, i, group) => m && [1, 2, 3].includes(m.slot) &&
                (i === 0 ? m.slot === 1 : m.slot > group[i - 1].slot) &&
                Array.isArray(m.peers) && Array.isArray(m.links) && Object.hasOwn(sync, m.sync)))
            return null;
        if (data.adding === 'pairing')
            return 'cancel-add';
    }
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
            parts.push(E('h3', {}, t('Pair the first satellite', '1 台目の子機を接続する')));
            parts.push(E('ol', {}, [
                E('li', {}, disconnect),
                E('li', {}, t('Place the new satellite next to the main router. It listens for Bluetooth during the first five minutes after a clean installation or factory reset.',
                    '子機を親機のすぐそばに置きます。子機は新規インストール後または初期化後の初回起動時に、5 分間だけ Bluetooth で親機を探します。')),
                E('li', {}, t('On the main router only, briefly press WPS once or select Pair. The satellite joins automatically.',
                    '親機の WPS ボタンを短く 1 回押すか、親機で「ペアリングする」を選びます。子機の操作は不要です。'))
            ]));
            parts.push(paragraph(privacy));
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

    if (data.role === 'controller' && data.satellites?.length) {
        parts.push(E('table', { 'class': 'table' }, [
            row(t('This router', 'この機器の役割'), roles.controller),
            ...widthRows(data),
            ...memberRows(data)
        ]));
        if (command === 'cancel-add')
            parts.push(paragraph(t('Pairing a new satellite. Leave the satellite untouched.', '子機を追加しています。子機の操作は不要です。')));
        else {
            if (data.adding && data.adding !== 'idle')
                parts.push(paragraph(reason(data.adding)));
            if (admin && data.can_add === true)
                parts.push(paragraph(t('To add another satellite, select Add satellite or hold WPS on this router for 3–8 seconds. A short press starts ordinary WPS.',
                    '子機を追加するには「子機を追加」を選ぶか、親機の WPS ボタンを 3～8 秒間長押しします。短く押すと通常の WPS が始まります。')));
        }
        if (admin) parts.push(paragraph(wiring));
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
        fields.push(...radioRows(data, bands));
    fields.push(row(t('Wi-Fi settings sync', 'Wi-Fi 設定の同期'), sync[data.sync]));
    parts.push(E('table', { 'class': 'table' }, fields));

    const peers = (online ? data.peers : []).filter(isPeer);
    parts.push(E('h3', {}, t('Connected nodes', '接続中のノード')));
    if (peers.length && data.transport === 'ethernet')
        parts.push(E('table', { 'class': 'table' }, peers.map(p => row(t('MAC address', 'MAC アドレス'), p.address))));
    else if (peers.length)
        parts.push(E('table', { 'class': 'table' }, peers.flatMap(p => [
            row(t('MAC address', 'MAC アドレス'), p.address),
            ...peerRows(p)
        ])));
    else
        parts.push(paragraph(t('No nodes connected.', '接続中のノードはありません。')));
    if (data.role === 'satellite') {
        parts.push(E('h3', {}, t('LAN ports', 'LAN ポート')));
        if (data.ports === 'managed')
            parts.push(E('table', { 'class': 'table' }, [
                row('LAN1 / LAN3', t('Client devices only', '端末専用')),
                row('LAN2', t('Local management', '子機の管理用')),
                row('LAN4', data.slot === 1 ? t('Direct link to controller', '親機との直結用') : t('Reserved', '予約済み'))
            ]));
        else if (data.ports === 'local')
            parts.push(paragraph(t('LAN1–3 are still local. To enable client access on a standard configuration, unplug LAN1 and LAN3, finish pending changes and restart this satellite.',
                'LAN1～3 はまだ管理用です。標準構成で端末を接続するには、LAN1 と LAN3 を抜き、未適用の変更を反映してから子機を再起動してください。')));
        else
            parts.push(paragraph(t('Port status is unavailable. Keep LAN2 for local management.', 'ポートの状態を取得できません。子機の管理には LAN2 を使用してください。')));
    }
    return E('div', {}, parts);
}

function confirmChange(command, button, submit) {
    const pair = command === 'pair', add = command === 'add';
    const widths = command === 'width-auto' || command === 'width-fixed';
    const close = () => { ui.hideModal(); button.focus(); };
    const cancel = E('button', {
        type: 'button', 'class': 'btn cbi-button', 'data-modal-cancel': '1', click: close
    }, t('Cancel', 'キャンセル'));
    const proceed = E('button', {
        type: 'button', 'class': 'btn cbi-button ' + ((pair || add || widths) ? 'cbi-button-apply' : 'cbi-button-negative'),
        click: () => { close(); submit(); }
    }, labels[command]);
    const actions = E('div', { 'class': 'right', keydown: ev => {
        if (ev.key === 'Tab') {
            ev.preventDefault();
            (ev.target === cancel ? proceed : cancel).focus();
        }
    } }, [ cancel, ' ', proceed ]);
    if (widths) {
        ui.showModal(labels[command], [
            E('p', {}, command === 'width-auto'
                ? t('If the signal stays weak or a channel stays busy, the controller can narrow 5 GHz to 80 MHz and 6 GHz to 160 MHz. It restores the configured widths when conditions improve.',
                    '電波が弱い状態や混雑が続くと、親機は 5 GHz 帯を 80 MHz 幅、6 GHz 帯を 160 MHz 幅まで狭めます。状況が改善すると設定した帯域幅に戻ります。')
                : t('Automatic adjustment will stop. The configured widths will take effect when the link is idle.',
                    '自動調整を停止します。通信が少なくなってから、設定した帯域幅に戻ります。')),
            E('p', {}, t('The same radios serve Wi-Fi devices. A change can interrupt connections while the router checks for radar.',
                '端末用の Wi-Fi と同じ無線を使います。帯域幅の変更やレーダーの確認中は、接続が一時的に途切れることがあります。')),
            actions
        ]);
        cancel.focus();
        return;
    }
    ui.showModal(add ? t('Add a satellite?', '子機を追加しますか？') : pair ? t('Pair this router?', 'ペアリングしますか？') :
        t('Leave the mesh?', 'メッシュから離脱しますか？'), [
        E('p', {}, add ? invitation : pair
            ? t('Wi-Fi will disconnect briefly. Both routers will use the main router’s Wi-Fi names and passwords on all bands.',
                'Wi-Fi が一時的に切断されます。全周波数帯で親機の Wi-Fi 名とパスワードを両方の機器に適用します。')
            : t('Wi-Fi will disconnect briefly. The controller keeps its current Wi-Fi names and passwords. The satellite restores its own settings.',
                'Wi-Fi が一時的に切断されます。親機は現在の Wi-Fi 名とパスワードを引き続き使います。子機はペアリング前の設定に戻ります。')),
        E('p', {}, add ? privacy : disconnect),
        ...(!pair && !add ? [ E('p', {}, t('Disconnect LAN1 and LAN3 on the satellite. Leaving on the controller removes all satellite registrations.',
            '子機の LAN1 と LAN3 を抜いてください。親機で離脱すると、すべての子機の登録が解除されます。')) ] : []),
        ...(pair ? [ E('p', {}, wiring) ] : []),
        actions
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
        const buttons = new Map();
        let current = [], busy = false, serial = 0, revision = 0;

        const update = next => {
            const cmd = commandFor(next);
            const actions = admin && cmd ? [ cmd ] : [];
            if (admin && cmd === 'leave' && next.role === 'controller' &&
                next.can_add === true && next.satellites?.length && next.satellites.length < 3)
                actions.unshift('add');
            if (admin && cmd === 'leave' && next.role === 'controller' && next.satellites?.length &&
                ['auto', 'fixed'].includes(next.width_mode) && next.width_state !== 'settling' &&
                (next.width_mode === 'auto' || (next.transport === 'wireless' && next.state === 'connected')))
                actions.unshift(next.width_mode === 'auto' ? 'width-fixed' : 'width-auto');
            dom.content(body, [ details(next, cmd, admin) ]);
            if (actions.join() === current.join())
                return;
            revision++;
            message.textContent = '';
            const focused = controls.contains(document.activeElement);
            current = actions;
            buttons.clear();
            dom.content(controls, []);
            for (const command of actions) {
                const primary = command === 'pair' || command === 'add';
                const button = E('button', {
                    type: 'button', 'class': 'btn cbi-button' + (primary ? ' cbi-button-action' : '')
                }, labels[command]);
                button.disabled = busy;
                button.addEventListener('click', () => {
                    if (busy || !current.includes(command)) return;
                    const opened = revision;
                    if (command === 'cancel' || command === 'cancel-add') apply(command, opened);
                    else confirmChange(command, button, () => apply(command, opened));
                });
                if (buttons.size) controls.appendChild(document.createTextNode(' '));
                controls.appendChild(button);
                buttons.set(command, button);
            }
            if (focused) buttons.get(current[0])?.focus();
        };
        const refresh = async () => {
            const request = ++serial;
            const next = await this.load();
            if (request === serial) update(next);
        };
        const apply = async (command, opened) => {
            if (busy || !admin || revision !== opened || !current.includes(command))
                return;
            busy = true;
            ++serial;
            buttons.forEach(button => { button.disabled = true; });
            message.textContent = t('Request in progress…', '処理中です…');
            const result = await L.resolveDefault(action(command), null);
            await refresh();
            busy = false;
            buttons.forEach(button => { button.disabled = false; });
            message.textContent = !result
                ? t('Could not confirm the request. Check the router before trying again.',
                    '結果を確認できません。再試行する前に機器の状態を確認してください。')
                : result.ok === true ? '' : reason(result.reason);
            (buttons.get(command) || buttons.get(current[0]))?.focus();
        };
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
