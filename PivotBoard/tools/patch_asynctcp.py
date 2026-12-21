# PlatformIO pre-build script: patches the downloaded AsyncTCP so that running out of
# memory while accepting a browser connection refuses that connection instead of
# aborting the whole board.
#
# Why: AsyncTCP's accept callback runs in the lwIP task and creates the connection with
# std::make_shared, the one allocation there without std::nothrow. With TLS up the heap
# can be short for a moment; std::bad_alloc then reached std::terminate -> abort ->
# reboot (seen in a core dump, 2026-12-14).
import os

Import("env")  # noqa: F821  (provided by PlatformIO)

MARK = "// PIVOT patch: no abort on out of memory"
OLD = "  e->impl = std::make_shared<AsyncClientImpl>(nullptr);\n"
NEW = (
    "  try {  " + MARK + "\n"
    "    e->impl = std::make_shared<AsyncClientImpl>(nullptr);\n"
    "  } catch (...) {\n"
    "    async_tcp_log_e(\"_accept failed: out of memory\");\n"
    "    delete e;\n"
    "    tcp_abort(pcb);\n"
    "    return ERR_ABRT;\n"
    "  }\n"
)


def patch():
    libdeps = os.path.join(env.subst("$PROJECT_LIBDEPS_DIR"), env.subst("$PIOENV"))  # noqa: F821
    path = os.path.join(libdeps, "AsyncTCP", "src", "AsyncTCP.cpp")
    if not os.path.isfile(path):
        print("patch_asynctcp: AsyncTCP not installed yet (%s); build again after install" % path)
        return
    with open(path, encoding="utf-8", newline="") as f:
        src = f.read()
    if MARK in src:
        return
    if src.count(OLD) != 1:
        raise SystemExit("patch_asynctcp: the AsyncTCP accept code changed; update tools/patch_asynctcp.py")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(src.replace(OLD, NEW))
    print("patch_asynctcp: patched %s" % path)


patch()
