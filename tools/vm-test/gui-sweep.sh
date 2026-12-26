#!/bin/bash
# Open every settings page and every taskbar panel in an installed, logged-in test VM; screenshot each and
# collect the shell warnings it caused. Run as root in the guest; needs /usr/local/bin/u (run as the session user).
out=/var/tmp/sweep; rm -rf $out; mkdir -p $out; chmod 777 $out; cd /
log() { u qs log -c default 2>/dev/null | sed 's/\x1b\[[0-9;]*m//g' | grep -E "WARN|ERROR|TypeError|ReferenceError"; }
step() { # name command...
    local name=$1; shift; before=$(log | wc -l)
    "$@" >>$out/calls.log 2>&1; sleep 4; u grim $out/$name.png
    new=$(log | tail -n +$((before + 1)) | cut -c1-220 | sort | uniq -c)
    [[ -n $new ]] && printf '== %s\n%s\n' "$name" "$new" >> $out/warnings.txt
}
u hyprctl dispatch 'hl.dsp.window.close()' >/dev/null 2>&1; sleep 2
u qs ipc -c default call windoesnot-panels closeAll >/dev/null; u qs ipc -c default call windoesnot-panels toggle settings >/dev/null 2>&1; sleep 5
for c in appearance colors background desktop alignment monitors apps input accessibility power account system \
         security backups updates maintenance winmode info; do
    step settings-$c u qs ipc -c default call windoesnot-settings setCategory $c
done
u qs ipc -c default call windoesnot-panels closeAll >/dev/null; u hyprctl dispatch 'hl.dsp.window.close()' >/dev/null 2>&1; sleep 2
for p in start search calendar audio network bluetooth battery graphics winmode weather nearby printer; do
    step panel-$p u qs ipc -c default call windoesnot-panels toggle $p
    u qs ipc -c default call windoesnot-panels closeAll >/dev/null; sleep 1
done
u python3 /tmp/pop.py > $out/placement.txt 2>&1
for m in false true; do step dark-$m u qs ipc -c default call windoesnot-settings setDarkMode $m; done
step lang-en u qs ipc -c default call windoesnot-settings setLanguage en_US.UTF-8
step lang-en-start u qs ipc -c default call windoesnot-panels toggle start
u qs ipc -c default call windoesnot-panels closeAll >/dev/null
u qs ipc -c default call windoesnot-settings setLanguage de_DE.UTF-8 >/dev/null; sleep 4
coredumpctl --no-pager --no-legend > $out/cores.txt 2>&1
tar czf /tmp/sweep.tgz -C /var/tmp sweep; echo DONE > /tmp/sweep.done
