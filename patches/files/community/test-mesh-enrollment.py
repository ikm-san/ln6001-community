#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the release and additional enrollment paths with local sockets only."""
import os
from pathlib import Path
import socket
import subprocess as sp
import tempfile

base = Path(__file__).resolve().parents[1] / "package/ln6001-community"
lib = base / "files/usr/libexec"
source = (base / "src/ble.c").read_text()
# Stub the HCI controller and L2CAP transport. Keep both peers' actual
# service advertisements, discovery filters, enrollment and confirmation.
adapter = r"""
static int data_fd, advert_fd, listen_fd;
static bool management(byte op, const void *arg, unsigned n)
{
    if (op == REMOVE || op == STOP) return true;
    if (op != ADD || n != 42) return false;
    byte v[45] = {0};
    v[6]=1;
    v[7]=-34;
    v[12]=31;
    memcpy(v+14, (const byte *)arg+11,31);
    return send(advert_fd,v,sizeof(v),0)==sizeof(v);
}
#define command management
"""
radio = r"""
static int scan(struct peer *p, byte role, int seconds)
{
    byte v[45];
    if (!ready(advert_fd, POLLIN, now()+seconds*1000) ||
        recv(advert_fd,v,sizeof(v),MSG_TRUNC)!=sizeof(v)) return FAILED;
    if (getenv("FAR")) v[7]=-60;
    int rc=found(p,v,sizeof(v),role);
    if (rc || !p->seen) return rc;
    if (getenv("OVERLAP")) v[0]++;
    return found(p,v,sizeof(v),role);
}
static int connect_mock(struct peer *p)
{
    return send(listen_fd,&p->role,1,0)==1 ? data_fd : -1;
}
static int accept_mock(int fd)
{
    byte b;
    return recv(fd,&b,1,MSG_TRUNC)==1 ? data_fd : -1;
}
#define discover scan
#define dial connect_mock
#define listen_le() listen_fd
#define accept4(fd,a,b,c) accept_mock(fd)
"""
driver = r"""
int main(int argc, char **argv)
{
    if (argc!=5) return 5;
    alarm(8);
    signal(SIGPIPE,SIG_IGN);
    data_fd=atoi(argv[2]);
    advert_fd=atoi(argv[3]);
    listen_fd=atoi(argv[4]);
    return enroll(!strcmp(argv[1],"leaf"),false,!strcmp(argv[1],"add"));
}
"""
for label, text in (("static bool quiet(", adapter), ("static int enroll(", radio)):
    assert source.count(label) == 1
    source = source.replace(label, text + label)
source = source.split("int main(")[0] + driver
invite = b"2" + b"0123456789ab" + b"a"*48 + b"02:10:20:30:40:50"
assert len(invite) == 78


def exchange(mode, body=b"", flag=None):
    links = [socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET) for _ in range(3)]
    running = []
    try:
        for i, role in enumerate((mode, "leaf")):
            fds = [pair[i].fileno() for pair in links]
            env = {"PATH": os.environ["PATH"]}
            if i and flag:
                env[flag] = "1"
            running.append(sp.Popen(["./trial", role, *map(str, fds)], pass_fds=fds,
                                    stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE,
                                    cwd=tmp, env=env))
        for pair in links:
            for fd in pair:
                fd.close()
        out = [p.communicate(body if not i else b"", timeout=10)[0].split()
               for i, p in enumerate(running)]
        status = tuple(p.returncode for p in running)
        if flag or (mode == "add" and len(body) != 78):
            assert all(s in (2, 3, 4) for s in status) and not any(out), status
            if flag:
                assert status[1] == (3 if flag == "OVERLAP" else 2)
            return
        assert status == (0, 0)
        assert len(out[0]) == 2 and out[0][0] == b"controller" and out[1][0] == b"satellite"
        assert out[0][1] == out[1][1] and len(bytes.fromhex(out[0][1].decode())) == 30
        assert out[1][2:] == ([body] if mode == "add" else [])
        return out[0][1]
    finally:
        for p in running:
            if p.poll() is None:
                p.kill()
                p.wait()
        for pair in links:
            for fd in pair:
                fd.close()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "trial.c").write_text(source)
    sp.run(["cc", "-Wall", "-Werror", "-Wno-unused-function", "trial.c",
            "-lcrypto", "-o", "trial"], cwd=tmp, check=True)
    samples = [exchange("pair"), exchange("add", invite), exchange("add", b"3"+invite[1:])]
    assert len(set(samples)) == 3
    for flag in ("OVERLAP", "FAR"):
        exchange("add", invite, flag)
    for broken in (invite[:-1], invite + b"x"):
        exchange("add", broken)
    print("PASS original and additional enrollment, both slots, distance, overlap and incomplete exchange")

    # Only the test directory can be used by this shell fixture.
    group = (lib / "ln6001-mesh-group").read_text()
    group = group.replace("/usr/libexec/ln6001-ble add", "./answer")
    group = group.replace("/sys/class/net/", "sys/").replace("/var/run/netns/", "ns/")
    (root / "group").write_text(group)
    (root / "answer").write_text("""#!/bin/sh
cat >provided
case "$(cat outcome)" in
    pass) cat reply;;
    overlap) exit 3;;
    timeout) exit 2;;
    *) exit 4;;
esac
""")
    (root / "answer").chmod(0o700)
    (root / "expected").write_bytes(invite)
    (root / "reply").write_bytes(b"controller " + samples[1] + b"\n")
    (root / "other").write_bytes(b"controller " + samples[2] + b"\n")
    (root / "fixture").write_text(r"""set -eu
umask 077
. ./group
# Simulate a real cancellation from another invocation at both disk syncs.
cancel_from_rpc() (
    exec 9>"$dir/action"
    flock -n 9 && request_member cancel-add
)
sync() {
    case "${timing:-}" in
        before)
            if [ ! -d saved/node2 ]; then cancel_from_rpc || exit 71; fi;;
        after)
            if [ -d saved/node2 ] && cancel_from_rpc; then exit 72; fi;;
    esac
}
dir=$PWD
saved=$PWD/saved
mkdir saved
now=100
slot=1
role=controller
running() { return 0; }
clean_uci() { test ! -e dirty; }
regional() { return 0; }
fronts_up() { return 0; }
radio_drop() { :; }
get() {
    case "$1" in
        *.ssid) echo LNlink-0123456789ab;;
        *.key) printf '%048d' 0 | tr 0 a;;
        *.macaddr) echo 02:10:20:30:40:50;;
        *) return 1;;
    esac
}
tick() {
    poll_add
    for unused in $(seq 1 100); do
        [ -n "$add_job" ] || break
        sleep .02
        poll_add
    done
    test -z "$add_job"
}
new_request() {
    echo "$1" >outcome
    request_member add
    if request_member add; then exit 21; fi
    tick
}
test "$(next_slot)" = 2
mkdir -p ns/lnradio2
test "$(next_slot)" = 3
rmdir ns/lnradio2
echo satellite >saved/active
if request_member add; then exit 22; fi
echo controller >saved/active
echo paired >profile
echo 02:aa:ab:ac:ad:ae >saved/mld
touch dirty
if request_member add; then exit 23; fi
rm dirty
for result in timeout overlap failed;do
    new_request "$result"
    test "$result" = "$add_reason"
    test ! -e node2 && test ! -e saved/node2 && test ! -e invitation
done
new_request pass
cmp expected provided
parse_invite "$(cat provided)"
test "$slot" = 2
test "$suffix" = 0123456789ab
test "$group_key" = "$(get key.key)"
test "$(cat join.mld)" = "$(get test.macaddr)"
if parse_invite "1$(cut -c2- expected)"; then exit 24;fi
if parse_invite "$(cut -c2- expected)"; then exit 25;fi
slot=1
test -f node2/mld
request_member cancel-add
poll_add
test ! -e node2 && test ! -e saved/node2 && test ! -e add
new_request pass
now=$add_until
poll_add
test "$add_reason" = timeout
test ! -e node2
new_request pass
head -c 32 /dev/zero | base64 | tr -d '\n' >node2/peer
timing=before
if save_member node2; then echo 'canceled save took effect' >&2; exit 27; fi
test ! -e saved/node2
test ! -e node2/registered
poll_add
test ! -e saved/node2.new
test ! -e node2
new_request pass
timing=after
for n in 2 3; do
    test "$adding" = "$n"
    head -c 32 /dev/zero | base64 | tr -d '\n' >"node$n/peer"
    save_member "node$n"
    if cancel_from_rpc; then echo 'late cancellation acknowledged' >&2; exit 28;fi
    test -s "saved/node$n/secret"
    test -e "node$n/registered"
    timing=
    end_add ""
    if [ "$n" = 2 ]; then
        new_request pass
        test "$add_reason" = invalid
        test ! -e node3
        mv other reply
        new_request pass
    fi
done
test ! -e add
if request_member add; then exit 26; fi
mv node2 old2
mv node3 old3
mkdir saved/node2.new
load_members
test ! -e saved/node2.new
for n in 2 3;do
    test -f "node$n/registered"
    cmp "node$n/mld" "old$n/mld"
    cmp "node$n/secret" "old$n/secret"
done
test "$(cat saved/mld)" = 02:aa:ab:ac:ad:ae
echo 'PASS UCI and slot guards, cancellation before and after registration, retry, timeout, duplicate rejection, capacity and resume'
""")
    sp.run(["sh", "-e", "fixture"], cwd=root, check=True, timeout=20)
