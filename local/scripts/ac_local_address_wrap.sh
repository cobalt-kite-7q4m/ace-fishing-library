#!/system/bin/sh
# One exact package only. Android assigns its final name again after preload.
# Removing this early alias prevents the existing verifier from treating the
# temporary <pre-initialized> phase as loss of an already bound game process.
found=0
for arg in "$@"; do
    shift
    case "$arg" in
        --nice-name=com.com2us.acefishing.normal.freefull.google.global.android.common)
            found=$((found + 1)) ;;
        *) set -- "$@" "$arg" ;;
    esac
done
[ "$found" -eq 1 ] || exit 64
[ "$1" = /system/bin/app_process64 ] || exit 65
export AF_LOCAL_ADDRESS_RESERVE=1
export LD_PRELOAD=/data/local/tmp/af-address-reserve.so
exec "$@"
