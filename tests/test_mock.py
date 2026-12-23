import os, pathlib, tempfile, subprocess, time, json
root=pathlib.Path(__file__).resolve().parents[1]
src=(root/'files/opt/bin/warpscout-keenetic').read_text()
cfg=(root/'files/opt/etc/warpscout/conf.d/warp.conf').read_text().replace('TUNNEL=Wireguard0','TUNNEL=Wireguard3').replace("WAN=''", 'WAN=eth3').replace("PEER='bmXOC+F1FxEMF9dyiK2H5/1SUtzH0JuVo51h2wPfgyo='", "PEER='test-peer-public-key='")
peer='test-peer-public-key='
for mode in ('healthy','recover','rollback','mismatch','disabled','wan-down','warm-start','startup-transient','late-recovery','tunnel-restart','flapping','no-periodic','no-save','lock-scan','lock-recover','periodic','no-periodic-warm',
             'wan-late','retry-restore','scan-timeout','scan-backoff','stop-recovery','stop-scan'):
    with tempfile.TemporaryDirectory() as d:
        r=pathlib.Path(d); b=r/'bin'; b.mkdir(); e=r/'etc/warpscout'; e.mkdir(parents=True)
        (e/'account.json').write_text('{}')
        config=cfg.replace('CHECK_INTERVAL=30','CHECK_INTERVAL=1')
        if mode=='wan-late': config+='\nWAN_PING_TARGETS=192.0.2.1\n'
        if mode in ('no-periodic','no-periodic-warm'): config=config.replace('SCAN_INTERVAL=43200','SCAN_INTERVAL=0')
        if mode in ('periodic','scan-backoff'): config=config.replace('SCAN_INTERVAL=43200','SCAN_INTERVAL=1')
        if mode=='no-save': config=config.replace('SAVE_CONFIG=yes','SAVE_CONFIG=no').replace('RECOVERY_DELAY=10','RECOVERY_DELAY=7').replace('FAIL_THRESHOLD=3','FAIL_THRESHOLD=2')
        (e/'keenetic.conf').write_text(config)
        (r/'endpoint').write_text('188.114.97.14:2408')
        (r/'mode').write_text(mode)
        (r/'commands').write_text('')
        (r/'ping-count').write_text('0')
        (r/'status-count').write_text('0')
        if mode in ('warm-start','startup-transient','late-recovery','tunnel-restart','periodic','no-periodic-warm'):
            (r/'run/Wireguard3').mkdir(parents=True)
            (r/'run/Wireguard3/cache-key').write_text('eth3 '+peer+' -p awg -n 1 -jt 2 10\n')
            (r/'run/Wireguard3/endpoints').write_text('8.6.112.3:2408\n')
            (r/'run/Wireguard3/last-scan').write_text(str(int(float(pathlib.Path('/proc/uptime').read_text().split()[0])) - (2 if mode in ('periodic','no-periodic-warm') else 0)))
        prog=r/'daemon'
        prog.write_text(src.replace('/opt',d).replace('/tmp/warpscout-keenetic',d+'/run').replace('/bin/ndmc',str(b/'ndmc')))
        def mock(name,content):
            p=b/name; p.write_text('#!/bin/sh\n'+content); p.chmod(0o755)
        mock('ndmc',f'''
case "$2" in
 "show interface Wireguard3")
   if [ "$(cat "{r}/mode")" = disabled ]; then echo "state: down"; else echo "state: up"; fi
   printf 'public-key: {peer}\\nenabled: yes\\n'
   n=$(cat "{r}/status-count"); n=$((n+1)); echo "$n" > "{r}/status-count"
   if [ "$(cat "{r}/mode")" = flapping ]; then echo "uptime: $((200-n))"; elif [ "$(cat "{r}/mode")" = tunnel-restart ] && [ "$n" -gt 2 ]; then echo "uptime: $((n-2))"; else echo "uptime: $((100+n))"; fi
   ep=$(cat "{r}/endpoint")
   [ "$(cat "{r}/mode")" != mismatch ] || ep=188.114.97.14:2408
   printf 'remote-port: %s\\nremote-endpoint-address: %s\\n' "${{ep##*:}}" "${{ep%:*}}";;
 "show running-config")
   printf 'interface Wireguard3\\n    wireguard peer {peer}\\n        endpoint %s\\n' "$(cat "{r}/endpoint")";;
 "interface Wireguard3 wireguard peer {peer} endpoint "*)
   if [ "{mode}" = retry-restore ] && [ "${{2##* }}" = 188.114.97.14:2408 ] && [ ! -f "{r}/retried" ]; then
       touch "{r}/retried"; exit 1
   fi
   echo "${{2##* }}" > "{r}/endpoint"; echo "set ${{2##* }}" >> "{r}/commands"; rm -f "{r}/restarted";;
 "interface Wireguard3 down") echo "down" >> "{r}/commands"; touch "{r}/down";;
 "interface Wireguard3 up") echo "up" >> "{r}/commands"; [ ! -f "{r}/down" ] || touch "{r}/restarted"; rm -f "{r}/down";;

 "system configuration save") echo "save" >> "{r}/commands";;
 *) exit 1;;
esac
''')
        mock('ping',f'''
if [ "$2" = eth3 ]; then
    if [ "{mode}" = wan-late ]; then [ "$7" = 192.0.2.1 ] && [ "$(cat "{r}/status-count")" -ge 5 ]; exit $?; fi
    [ "{mode}" != wan-down ]; exit $?
fi
n=$(cat "{r}/ping-count"); n=$((n+1)); echo "$n" > "{r}/ping-count"
case "$(cat "{r}/mode")" in
 healthy|warm-start|no-periodic|lock-scan|periodic|no-periodic-warm|scan-*) exit 0;;
 startup-transient) [ "$n" -gt 6 ]; exit $?;;
 late-recovery) [ "$n" -gt 8 ]; exit $?;;
 tunnel-restart) [ "$n" -le 2 ] || [ "$n" -gt 8 ]; exit $?;;
 recover|mismatch|flapping|no-save|lock-recover|wan-late) [ "$(cat "{r}/endpoint")" = 8.6.112.3:2408 ] && [ -f "{r}/restarted" ]; exit $?;;
 *) exit 1;;
esac
''')
        scan=f'echo scan >> "{r}/scans"\n'
        if mode=='scan-backoff':
            mock('cut',f'echo $(( $(cat "{r}/status-count") * 1000 ))')
            scan+=f'[ "$(wc -l < "{r}/scans")" -eq 7 ] || exit 1\n'
        mock('warpscout', scan+"echo '"+json.dumps({'working':[{'endpoint':'8.6.112.3:2408','measured':True,'torn':False,'loss_pct':0},{'endpoint':'8.6.112.5:2408','measured':True,'torn':False,'loss_pct':1}]})+"'")
        if mode in ('scan-timeout','stop-scan'):
            mock('warpscout',f'echo $$ > "{r}/scanner"; trap "" TERM; exec /bin/sleep 30')
        mock('logger',f'echo "$*" >> "{r}/log"')
        mock('sleep',f'''echo "$1" >> "{r}/sleeps"
case "{mode}:$1" in
    scan-timeout:300) exec /bin/sleep 0.2;;
    *:300|stop-recovery:10|stop-scan:1) exec /bin/sleep 30;;
esac
exec /bin/sleep 0.05''')
        lock=None
        if mode in ('lock-scan','lock-recover'):
            import fcntl
            (r/'run').mkdir(exist_ok=True)
            lock=open(r/'run'/('scan.lock' if mode=='lock-scan' else 'recovery.lock'),'w')
            fcntl.flock(lock,fcntl.LOCK_EX)
        proc=subprocess.Popen(['sh',str(prog),str(e/'keenetic.conf')],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            target = 3 if mode=='no-save' else 4 if mode in ('recover','flapping','wan-late') else 6 if mode in ('rollback','mismatch','retry-restore') else 0
            deadline=time.monotonic()+6
            while time.monotonic()<deadline:
                if mode=='stop-recovery' and (r/'restarted').exists(): break
                if mode=='stop-scan' and (r/'scanner').exists(): break
                if mode=='scan-backoff':
                    if (r/'log').exists() and (r/'log').read_text().count('retry in')>=7: break
                    time.sleep(0.05)
                    continue
                if target:
                    if len((r/'commands').read_text().splitlines()) >= target: break
                elif int((r/'status-count').read_text() or 0) >= 10:
                    break
                time.sleep(0.05)
            time.sleep(0.15)
            if mode.startswith('stop-'):
                proc.terminate()
                proc.wait(timeout=2)
            commands=(r/'commands').read_text().splitlines()
            result=(r/'endpoint').read_text().strip()
            if mode in ('recover','flapping','wan-late'): assert commands==['set 8.6.112.3:2408','down','up','save'] and result=='8.6.112.3:2408', (mode,commands,result)
            elif mode=='no-save': assert commands==['set 8.6.112.3:2408','down','up'] and result=='8.6.112.3:2408'
            elif mode in ('rollback','mismatch','retry-restore','stop-recovery'): assert commands==['set 8.6.112.3:2408','down','up','set 188.114.97.14:2408','down','up'] and result=='188.114.97.14:2408', (mode,commands,result)
            else: assert not commands, (mode,commands)
            if mode=='retry-restore': assert (r/'retried').exists()
            if mode=='wan-down': assert not (r/'scans').exists()
            if mode=='wan-late': assert (r/'log').read_text().count('Health check failed')==3
            if mode=='scan-timeout': assert 'Scan timed out' in (r/'log').read_text() and 'retry in 60' in (r/'log').read_text()
            if mode in ('stop-scan','scan-timeout'):
                assert not pathlib.Path('/proc', (r/'scanner').read_text().strip()).exists()
            if mode=='scan-backoff':
                delays=[int(line.split()[-2]) for line in (r/'log').read_text().splitlines() if 'retry in' in line]
                assert delays[:7]==[60,120,240,480,900,900,60], delays
            if mode in ('warm-start','startup-transient','late-recovery','tunnel-restart','lock-scan','no-periodic-warm'): assert not (r/'scans').exists(), (mode, 'unexpected scan')
            if mode in ('healthy','recover','rollback','mismatch','warm-start','startup-transient','late-recovery','tunnel-restart','flapping'): assert (r/'run/Wireguard3/endpoints').read_text().strip()=='8.6.112.3:2408'
            if mode in ('recover','rollback','mismatch','flapping'): assert '10' in (r/'sleeps').read_text().splitlines()
            if mode=='periodic': assert (r/'scans').exists()
            if mode=='no-periodic': assert (r/'scans').read_text().splitlines()==['scan']
            if mode=='no-save': assert '7' in (r/'sleeps').read_text().splitlines()
            print(mode, 'PASS', commands, flush=True)
        finally:
            proc.terminate(); _, err=proc.communicate(timeout=3)
            if lock: lock.close()
            if err: print(err.decode())
