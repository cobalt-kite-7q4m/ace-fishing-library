#!/system/bin/sh
# All map/plan/probe operations stay in the owned guest. The original probe
# still verifies the full DEX method before any temporary compatibility write.
set -u
guest=/data/local/tmp/acefishing-fast-probe
package=com.com2us.acefishing.normal.freefull.google.global.android.common
self_test=0
live=0
stage=identity
reject() {
    printf '{"guest_coordinator_verified":false,"reason":"%s"}\n' "$1"
    exit 2
}
if [ "$#" = 2 ] && [ "$2" = --live-local ]; then
    live=1
    set -- "$1"
fi
if [ "$#" = 1 ] && { [ "$1" = --self-test ] || [ "$1" = --self-test-live ]; }; then
    self_test=1
    [ "$1" != --self-test-live ] || live=1
    sleep 60 >/dev/null 2>&1 </dev/null &
    pid=$!
elif [ "$#" = 1 ]; then
    pid=$1
    case "$pid" in ''|*[!0-9]*) reject invalid_pid;; esac
    [ "$pid" -ge 100 ] || reject invalid_pid
    actual=$(tr '\000' '\n' <"/proc/$pid/cmdline" | head -n 1)
    [ "$actual" = "$package" ] || reject cmdline_identity_mismatch
else
    reject invalid_arguments
fi
stamp=$(awk '{print $22}' "/proc/$pid/stat")
[ -n "$stamp" ] || reject process_identity_unreadable
plan="$guest/plan.txt"
raw="$guest/guard-maps-$pid.private.txt"
ordered="$guest/guard-plan-$pid.private.txt"
unordered="$guest/guard-unsorted-$pid.private.txt"
stopped=0
cleanup_done=0
same_process() {
    [ -r "/proc/$pid/stat" ] && [ "$(awk '{print $22}' "/proc/$pid/stat")" = "$stamp" ]
}
restore() {
    if [ "$stopped" = 1 ] && same_process; then kill -CONT "$pid" 2>/dev/null; fi
    stopped=0
}
cleanup() {
    [ "$cleanup_done" = 0 ] || return
    cleanup_done=1
    restore
    if [ "$self_test" = 1 ]; then
        if same_process; then kill -CONT "$pid" 2>/dev/null; kill -TERM "$pid" 2>/dev/null; fi
        wait "$pid" 2>/dev/null || true
        if ! same_process; then printf '{"control_cleanup_verified":true}\n'; fi
    fi
    rm -f "$raw" "$ordered" "$unordered" "$plan"
}
finish() {
    result=$1
    if [ "$result" != 0 ]; then
        printf '{"guest_coordinator_verified":false,"stage":"%s","exit_status":%s}\n' "$stage" "$result"
    fi
    cleanup
    trap - EXIT HUP INT TERM
    exit "$result"
}
trap cleanup EXIT
trap 'finish 124' HUP INT TERM
make_plan() {
    # Keep 64-bit addresses as their original hex strings. Lengths fit 32 bits.
    awk '
      $2 ~ /^r/ {
        split($1,a,"-");start=("0x" a[1])+0;len=("0x" a[2])+0-start;path=$6;
        if(start<4096 || len<4096 || len>1073741824 || len==20930560) next;
        if(path ~ /^\/(system|vendor)\// || path ~ /^\/dev\/kgsl/) next;
        if(path ~ /libil2cpp\.so|libunity\.so|\/base\.vdex/) next;
        priority=($0 ~ /dalvik-large object/)?0:1;
        printf "%d %.0f %s %x 0\n",priority,len,a[1],len
      }' "$raw" >"$unordered" || return 3
    sort -n -k1,1 -k2,2 "$unordered" >"$ordered" || return 3
    awk '{print $3,$4,$5}' "$ordered" >"$plan" || return 3
    [ -s "$plan" ]
}
if [ "$self_test" = 1 ]; then
    cat >"$raw" <<'MAPS'
00001000-00002000 r--p 00000000 00:00 0 /data/local/control.bin
00002000-00003000 ---p 00000000 00:00 0 /data/local/inaccessible
00004000-40004000 r--p 00000000 00:00 0 /data/local/large-control.bin
00005000-00006000 r-xp 00000000 00:00 0 /system/lib64/libc.so
00006000-00007000 r-xp 00000000 00:00 0 /data/app/game/libil2cpp.so
7ff700000000-7ff700001000 rw-p 00000000 00:00 0 [anon:dalvik-large object space]
MAPS
    make_plan || finish 4
    expected=$(printf '%s\n' '7ff700000000 1000 0' '00001000 1000 0' '00004000 40000000 0')
    [ "$(cat "$plan")" = "$expected" ] || finish 4
fi
attempt=0
while [ "$attempt" -lt 40 ] && same_process; do
    attempt=$((attempt+1))
    if [ "$live" = 0 ]; then
        stage=pause
        stopped=1
        kill -STOP "$pid" || finish 3
        checks=0
        until grep -q '^State:.*T' "/proc/$pid/status"; do
            checks=$((checks+1))
            if [ "$checks" -ge 20 ] || ! same_process; then
                state=$(awk '$1=="State:" {print $2}' "/proc/$pid/status" 2>/dev/null)
                tracer=$(awk '$1=="TracerPid:" {print $2}' "/proc/$pid/status" 2>/dev/null)
                case "$tracer" in ''|*[!0-9]*) tracer=0;; esac
                printf '{"pause_state":"%s","tracer_pid":%s}\n' "$state" "$tracer"
                finish 3
            fi
            sleep .01
        done
    fi
    stage=maps
    cat "/proc/$pid/maps" >"$raw" || finish 3
    stage=plan
    make_plan || finish 3
    stage=probe
    if [ "$live" = 1 ]; then
        # Existing probe's full-method read-only match comes before the narrow
        # four-byte detection-return adapter. No SIGSTOP or tracer mutation.
        output=$("$guest/af-guard-policy-probe" "$pid" "$plan" --read-only)
        code=$?
        printf '%s\n' "$output"
        [ "$code" = 0 ] || finish "$code"
        if [ "$self_test" = 1 ]; then
            [ "$output" = '{"matched":false}' ] && same_process || finish 4
            printf '{"guest_coordinator_self_test":true,"read_only_first":true,"live_mode":true,"probe_found_no_game_dex":true,"plan_fixture_verified":true}\n'
            finish 0
        fi
        case "$output" in
            *'"matched":true'*'"baseline_read_only":true'*)
                output=$("$guest/af-guard-policy-probe" "$pid" "$plan" --drop-detected)
                code=$?
                printf '%s\n' "$output"
                [ "$code" = 0 ] || finish "$code"
                case "$output" in
                    *'"written_bytes":4'*'"verified":true'*'"drop_detection_callbacks":true'*)
                        printf '{"guest_coordinator_verified":true,"live_mode":true,"attempts":%s}\n' "$attempt"
                        finish 0;;
                esac;;
        esac
        sleep .15
        continue
    fi
    output=$("$guest/af-guard-policy-probe" "$pid" "$plan")
    code=$?
    stage=resume
    restore
    printf '%s\n' "$output"
    [ "$code" = 0 ] || finish "$code"
    if [ "$self_test" = 1 ]; then
        [ "$output" = '{"matched":false}' ] && same_process || finish 4
        if grep -q '^State:.*T' "/proc/$pid/status"; then finish 4; fi
        printf '{"guest_coordinator_self_test":true,"paused_and_resumed":true,"probe_found_no_game_dex":true,"plan_fixture_verified":true}\n'
        finish 0
    fi
    case "$output" in
        *'"verified":true'*'"compact_event_block":true'*)
            printf '{"guest_coordinator_verified":true,"attempts":%s}\n' "$attempt"
            finish 0;;
    esac
    sleep .15
done
printf '{"guest_coordinator_verified":false,"reason":"bounded_probe_ended"}\n'
finish 4
