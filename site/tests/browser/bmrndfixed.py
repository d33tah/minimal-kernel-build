"""bmrnd.py's fixed cases."""

# The regression cases of what bmrnd found (plan A3s): (seed, its ops). The
# seed gives the start (kernel, clock, speed, count) and the random choices.
FIXED = (
    # A control picked, then a reload: the URL's first value of the control came back (e9b6bde10).
    (1, "clock reload"), (2, "speed reload"), (1, "count reload"),
    # A replay of a run made on a bzImage from disk with a listed kernel's bytes (no fast-forward), then a reload:
    # the reload fast-forwarded (e9b6bde10, seed 204; the replay's setting was not in its record).
    (2, "disk mark pick replay reload"),
    # The count box picked, a snapshot of a run counted otherwise restored, then a Kernel menu pick: the pick booted
    # with the restored run's box (e9b6bde10, seed 300; a reload booted with the picked one).
    (2, "mark count restore pick"),
    # A random seed (no ops given): hello-os run to its halted end at 2 MiB with a snapshot there, then at 4 MiB and
    # a bookmark of that end: it was tied to the 2 MiB snapshot, and its row said the RAM differs (e7af540f4).
    (536, ""),
    # A random seed: same.img picked, then debian-6.1-686-initrd (the picked initrd stays), then a reload: it booted with
    # the kernel's own initrd.img and its note said "this boot has no initrd" (e7ecba312; seed 723 too).
    (749, ""),
    # A random seed: debian-6.1-686-initrd, its initrd cleared ("no initrd"), then a reload: it booted with initrd.img
    # again (e7ecba312: the URL did not say "none").
    (770, ""),
    # A random seed: deb.bin (debian-6.1-686's bzImage) from disk, then 18 MB picked and Boot pressed: v86 killed the
    # browser tab (a45701db0 and 109c2558a; seed 4076 too). The page now refuses to boot it and says why.
    (4049, ""),
    # A random seed: a rebuild (edit 101), a bookmark, a reload (build numbers start again), a rebuild of other
    # edits (102), whose label is "build 1" again; the row of the first build's run says its build differs from the
    # replay's boot, which is so: the test's model had no replay's boot for a rebuilt run (A3u, model fixed).
    (5006, ""),
    # A random seed: deb.bin (debian-6.1-686's bytes) without an initrd, a bookmark, then debian-6.1-686-initrd picked:
    # the row says it is for debian-6.1-686 (the listed kernel of those bytes without an initrd), which is so; the
    # test's model compared a bzImage from disk by its bytes only (A3u, model fixed).
    (5019, ""),
    # A random seed: hello rebuilt, a bookmark with a snapshot, then the Snapshots tab's Restore of it: the status
    # named the kernel "hello (rebuilt here)", its row "build 1 of hello (made here ...)" (A3u2, page fixed).
    (6057, ""),
    # A3v: records an older page made at 32 MB of debian-6.1-686 (listed or from disk, with a snapshot or not),
    # which this page refuses: rows said "Its Switch in this list loads debian-6.1-686" and "then boot with that
    # size", the Snapshots tab "Boot debian-6.1-686 again and replay", each refused when followed (page fixed).
    (1, "oldrec switch follow snapsw restore replay link"), (2, "oldrec oldrec follow switch link export"),
    (3, "oldrec mark follow replay snaprestore link"),
    # A3v, seed 7200: hello's bzImage from disk, a bookmark in the BIOS, hello picked and rebuilt: the row said
    # "made on hello (from disk), not in this build: made before builds were tracked" without the listed kernel of
    # its bytes, and its Switch "Load the shipped hello (from disk)" (page fixed).
    (5, "disk mark oldrec rebuild"),
    # A3x, a random seed: a run made on hello (fast-forwarded to its entry), then hello's bzImage from disk, then the
    # run's Replay: it replayed on "hello (from disk)", which has no symbols to name the entry, and differed at its end
    # (v86's counter, EIP, RAM, screen). It replays on the listed hello now (page fixed).
    (11011, ""),
    # A3y, seed 14156: hello rebuilt, then a bookmark's link opened in this tab (only its #bm= new, the tab's
    # ?kernel=hello): the link booted the listed hello and the Kernel menu still said "hello (rebuilt here)" (page
    # fixed). Where the site has no build kits (CI) the rebuild is skipped.
    (14156, "count mark reload snaprestore pick link mark reload speed follow replay rebuild linktab linktab"),
)
