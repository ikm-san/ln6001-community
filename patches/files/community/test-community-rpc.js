// SPDX-License-Identifier: GPL-2.0-only
// Run with Node.js. Set UC=/path/to/ucode to repeat the fixtures with ucode.
// Only the filesystem and process boundary are replaced. There is no network.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { spawnSync } = require('node:child_process');
const app = process.argv[2] || path.join(__dirname, '..', 'package', 'luci-app-ln6001-tools');
const file = path.resolve(app, 'root/usr/libexec/rpcd/ln6001.community');
const original = fs.readFileSync(file, 'utf8');
const js = original.replace(/^#!.*\n/, '').replace("import { popen, readfile } from 'fs';", '');
const fixture = {
    '/tmp/sysinfo/board_name': 'linksys,ln6001\n',
    '/etc/openwrt_version': 'r0-396cb99-seg6-270101\n',
    '/proc/uptime': '3600.24 8550.12\n',
    '/proc/meminfo': 'MemTotal: 1024000 kB\nMemAvailable:  65536 kB\nMemFree: 123 kB\n',
    '/sys/class/net/br-ln_ai/operstate': 'down\n',
    '/sys/class/net/br-ln_iot/operstate': 'up\n',
    '/sys/class/net/br-lnsai/operstate': 'up\n',
    '/var/run/ln6001-internet': '3599 3\n',
    '/var/run/ln6001-mesh/uplink': '3590 2\n'
};
const originalRelease = {
    tag_name: '270101',
    name: 'LN6001 OpenWrt Community Firmware 270101',
    html_url: 'https://github.com/ikm-san/ln6001-community/releases/tag/270101',
    draft: false, prerelease: false, body: 'SECRET body'
};
const mesh = { role: 'controller', state: 'connected', transport: 'wireless', sync: 'idle',
    ssid: 'SECRET SSID', reason: 'SECRET password', peers: [{address: '02:ff:ff:ff:ff:ff'}] };
const look = 'https://api.github.com/repos/ikm-san/ln6001-community/releases/latest';
const status = '/usr/libexec/rpcd/ln6001.mesh call status';
const cases = [];
const add = (method, expected, inputs = {}) => cases.push({ method, expected, ...inputs });
add('list', {info:{}, check:{}, report:{}});
add('info', {model:'LN6001', build:'development', date:'270101'});
for (const [v,date] of [['r0-ece869f-rc4-20261228','261228'], ['r0-30e256f-ble2-261230','261230'],
    ['r0-30e256f-sqm1-261231','261231'], ['r0-396cb99-270101','270101'], ['r0-00af111-280229','280229']])
    add('info', {model:'LN6001',build:'release',date}, {files:{'/etc/openwrt_version':v}});
for (const v of ['r0-30e256f-sqm2-261231','r0-396cb99-test-270101','r0-396cb99-seg30-x-270101'])
    add('info', {model:'LN6001',build:'development',date:v.slice(-6)}, {files:{'/etc/openwrt_version':v}});
for (const v of ['r0-396cb99-270229','r0-396cb99-270000','r0-396cb99-271332','r0-396cb99-270101\nSECRET','x'.repeat(110),''])
    add('info', {model:'LN6001',build:'unknown'}, {files:{'/etc/openwrt_version':v}});
for (const method of ['info','report','check','other'])
    add(method, {error:'unsupported'}, {files:{'/tmp/sysinfo/board_name':'linksys,ln6001-other'}});
add('check',{latest:'270101'});
for(const bad of [{draft:true},{draft:0},{draft:null},{prerelease:true},{prerelease:'false'},
    {tag_name:270101},{tag_name:'packages-v1'}, {name:'LN6001 OpenWrt Community Firmware 270102'},
    {name:'LN6001 Community 270101'},{html_url:'https://github.com.evil.invalid/releases/tag/270101'},
    {html_url:originalRelease.html_url+'?next=SECRET'}, {html_url:originalRelease.html_url+'#release'},
    {html_url:originalRelease.html_url.replace('https:','http:')},
    {html_url:originalRelease.html_url.replace('ikm-san','other')},
    {html_url:originalRelease.html_url.replace('ln6001-community','other')}])
    add('check',{error:'invalid'},{release:bad});
for(const tag of ['270229','270101/','270101\n','990431','020101','\u0000','v270101']){
    const rel = {...originalRelease, tag_name:tag,
        name:'LN6001 OpenWrt Community Firmware '+tag,
        html_url:'https://github.com/ikm-san/ln6001-community/releases/tag/'+tag};
    add('check',{error:'invalid'},{release:rel});
}
for(const code of ['403','429']) add('check',{error:'limited'},{code});
for(const code of ['301','302','307','308','404','500']) add('check',{error:'unavailable'},{code});
for(const raw of ['','[]','null','bad','<script>SECRET</script>','false'])
    add('check',{error:'invalid'},{raw});
for(const rc of [6,7,28,60,63]) add('check',{error:'unavailable'},{rc});
add('check',{error:'unavailable'},{oversize:true});
add('check',{error:'unavailable'},{missing:true});

const report = {model:'LN6001',build:'development',date:'270101',uptime:'1h to 1d',
    available_memory:'64 to 256 MiB',mesh_role:'controller',mesh_state:'connected',
    backhaul:'wireless',wifi_sync:'idle',internet_probe:'dual',ai_bridge:'down',iot_bridge:'up'};
add('report',report);
add('report',{...report,mesh_role:'satellite',internet_probe:'ipv6',ai_bridge:'up',iot_bridge:'unknown'},
    {mesh:{role:'satellite'}});
add('report',{...report,mesh_role:'satellite',internet_probe:'unknown',ai_bridge:'up',iot_bridge:'unknown'},
    {mesh:{role:'satellite'},files:{'/var/run/ln6001-mesh/uplink':'3540 1'}});
for(const [data,probe] of [['3420 3','unknown'],['3421 1','ipv4'],['3601 0','unknown'],['3600 0','neither'],
    ['3600 2','ipv6'],['3600 4','unknown'],['3600 1\nSECRET','unknown']])
    add('report',{...report,internet_probe:probe},{files:{'/var/run/ln6001-internet':data}});
add('report',{...report,mesh_role:'unknown',mesh_state:'unknown',backhaul:'unknown',wifi_sync:'unknown',
    internet_probe:'unknown',ai_bridge:'unknown',iot_bridge:'unknown',available_memory:'unknown',uptime:'unknown'},
    {mesh:{role:'SECRET',transport:'__proto__',state:['connected'],sync:'192.0.2.4'},files:{
        '/proc/meminfo':'SECRET', '/proc/uptime':'SECRET',
        '/sys/class/net/br-ln_ai/operstate':'SECRET', '/sys/class/net/br-ln_iot/operstate':'up\nSECRET'}});
for(const fault of [{rc:1},{missing:true},{raw:'not json'},{oversize:true}])
    add('report',{...report,mesh_role:'unknown',mesh_state:'unknown',backhaul:'unknown',wifi_sync:'unknown',
        internet_probe:'unknown'},fault);

function verify(t, run) {
    const files = {...fixture,...t.files};
    const args = t.method === 'list' ? ['list'] : ['call',t.method];
    const raw = t.raw ?? JSON.stringify(t.method === 'check' ? {...originalRelease,...t.release} : {...mesh,...t.mesh});
    const output = raw + (t.oversize ? ' '.repeat(131076) : '') + (t.method === 'check' ? (t.code || '200') : '');
    const [result, commands] = run({files,args,output,rc:t.rc||0,missing:!!t.missing});
    assert.deepEqual(result,t.expected,'case '+(cases.indexOf(t)+1)+' '+t.method+' received '+JSON.stringify(result));
    assert(!/SECRET|02:ff:|192\.0\.2/.test(JSON.stringify(result)));
    if(t.expected.error === 'unsupported' || ['list','info'].includes(t.method))
        assert.deepEqual(commands,[]);
    else if(t.method === 'report')
        assert.deepEqual(commands,[status]);
    else {
        assert.equal(commands.length,1);
        const cmd = commands[0];
        assert(cmd.startsWith('/usr/bin/curl -q '));
        assert(cmd.endsWith(' '+look));
        assert.equal((cmd.match(/https:\/\//g)||[]).length,1);
        assert(!/--location|--insecure|--data|--user |--netrc|Authorization|cookie|[|;&$]/.test(cmd));
        for(const s of ["--proto '=https'",'--max-redirs 0','--connect-timeout 3','--max-time 7','--max-filesize 131072'])
            assert(cmd.includes(s));
    }
}

function runJS({args,files,output,rc,missing}) {
    const commands = [];
    let result;
    vm.runInNewContext(js,{
        ARGV:args, printf:(_,v)=>result=JSON.parse(JSON.stringify(v)),
        popen:cmd=>{commands.push(cmd);return missing?null:{read:n=>output.slice(0,n),close:()=>rc};},
        readfile:(p,n)=>files[p]?.slice(0,n)??null,
        type:v=>v===null?'null':Array.isArray(v)?'array':typeof v,
        match:(v,r)=>v.match(r), length:v=>v.length, substr:(s,i,l)=>s.substr(i,l),
        int:parseInt, index:(a,v)=>a.indexOf(v), trim:v=>v.trim(), json:JSON.parse
    },{timeout:1000});
    return [result,commands];
}

function runUC(test) {
    const src = js.replace("printf('%J\\n', dispatch());", "printf('%J\\n', [dispatch(), commands]);")
        .replace(/\bARGV\b/g, 'fixture.args');
    const mock = 'const fixture = '+JSON.stringify(test)+';\n'+
        'const commands = [];\n'+
        'function readfile(path, limit) {return substr(fixture.files[path], 0, limit);}\n'+
        'function popen(cmd) {push(commands, cmd); if (fixture.missing) return null;\n'+
        'return {read:function(n){return substr(fixture.output,0,n);},close:function(){return fixture.rc;}};}\n';
    const p = spawnSync(process.env.UC,['-'],{input:mock+src,encoding:'utf8',timeout:3500});
    assert.equal(p.status,0,p.stderr?.slice(-750));
    return JSON.parse(p.stdout);
}
for (const t of cases) verify(t,runJS);
if(process.env.UC) for (const t of cases) verify(t,runUC);
console.log(cases.length, 'RPC fixtures passed with Node.js' + (process.env.UC?' and ucode':''));
