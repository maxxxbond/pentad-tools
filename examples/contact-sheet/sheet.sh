# The current folder is the one for results. The pictures come as arguments.
set -e
label=""
[ -n "$PENTAD_names" ] && label="%f"
montage -label "$label" "$@" -tile "${PENTAD_columns}x" -geometry 240x240+8+8 "contact sheet.png"
echo "{\"ok\":true,\"summary\":\"$# pictures on one page.\"}"
