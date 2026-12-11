#!/bin/sh
# Write site/kernels.json listing every site/kernels/<name>/bzImage, with
# kernels/<name>/symbols.json, disasm.json, dwarf/ and src/ (gen-symbols.py,
# gen-disasm.py, gen-dwarf.js, gen-src.js), kernels/<name>/initrd.img (the initrd the
# page loads with that kernel) and the members of kernels/<name>/meta.json
# (label, cmdline, ram) when present, and the bzImage's SHA-256. A directory with a file "base"
# (holding another kernel's name) and no bzImage is a variant of that
# kernel: same bzImage and symbol files, its own initrd and meta.json.
# The page offers them in its kernel dropdown; the first one boots first.
set -eu
cd "$(dirname "$0")"
{
	printf '{"kernels": ['
	sep=
	seen=
	# hello first: the page boots the first entry.
	for d in kernels/hello kernels/*; do
		case " $seen " in *" $d "*) continue ;; esac
		seen="$seen $d"
		name=${d#kernels/}
		src=$d
		[ -f "$d/base" ] && src=kernels/$(cat "$d/base")
		f=$src/bzImage
		[ -f "$f" ] || continue
		# "sha256": the bzImage's bytes, so a copy of it loaded from disk is
		# known as this kernel (filekey.js).
		extra=", \"sha256\": \"$(sha256sum "$f" | cut -d' ' -f1)\""
		[ -f "$src/symbols.json" ] && extra="$extra, \"symbols\": \"$src/symbols.json\""
		[ -f "$src/disasm.json" ] && extra="$extra, \"disasm\": \"$src/disasm.json\""
		[ -f "$src/src/index.json" ] && extra="$extra, \"src\": \"$src/src/\""
		[ -f "$src/dwarf/index.json" ] && extra="$extra, \"dwarf\": \"$src/dwarf/\""
		# "initrd_sha256": its bytes, so an initrd from disk with them is known
		# as this entry's own (filekey.js rdEntryOf: two entries of one bzImage).
		[ -f "$d/initrd.img" ] && extra="$extra, \"initrd\": \"$d/initrd.img\", \"initrd_sha256\": \"$(sha256sum "$d/initrd.img" | cut -d' ' -f1)\""
		# "min_ram": the least RAM the page boots it with (kernel-ram.py), so a
		# record made at less by an older page says so before it boots (A3u).
		extra="$extra, \"min_ram\": $(python3 kernel-ram.py "$f")"
		# Per-kernel defaults (label, cmdline, ram): kernels/<name>/meta.json,
		# a flat JSON object whose members are copied into the entry.
		meta=$d/meta.json
		if [ -f "$meta" ]; then
			members=$(tr -d '\n' < "$meta" | sed 's/^[[:space:]]*{//; s/}[[:space:]]*$//')
			[ -n "$members" ] && extra="$extra, $members"
		fi
		printf '%s\n  {"name": "%s", "path": "%s"%s}' "$sep" "$name" "$f" "$extra"
		sep=,
	done
	printf '\n]}\n'
} > kernels.json
cat kernels.json
