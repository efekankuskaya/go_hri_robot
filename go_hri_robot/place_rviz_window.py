"""Places the RViz window exactly where rviz/avatar.rviz says, at every start.

RViz itself asks the window manager for the position stored in the config
(Window Geometry: X, Y = top-left of the window frame; Width, Height = client size),
but under WSLg that request is ignored and the window lands at a different X every
time. This helper waits for the RViz window, then moves and resizes it with plain
X11 calls, measures where it really is and corrects until it matches.
The config file is only read, never written.

    ros2 run go_hri_robot place_rviz_window /path/to/avatar.rviz
"""
import ctypes
import os
import sys
import time

import yaml

TIMEOUT_S = 30.0
TOLERANCE_PX = 1

# Xlib's default error handler exits the process (code 1) on any X error. While RViz starts it
# creates and destroys short-lived windows, so asking for the name of one of them can give
# BadWindow: ignore such errors instead (the window is simply skipped).
_XErrorHandler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
_ignore_x_errors = _XErrorHandler(lambda display, event: 0)   # module level: must stay alive


class _X11:
    def __init__(self):
        self.lib = ctypes.cdll.LoadLibrary("libX11.so.6")
        L = self.lib
        L.XSetErrorHandler.restype = ctypes.c_void_p
        L.XSetErrorHandler.argtypes = [_XErrorHandler]
        L.XSetErrorHandler(_ignore_x_errors)
        L.XOpenDisplay.restype = ctypes.c_void_p
        L.XOpenDisplay.argtypes = [ctypes.c_char_p]
        L.XDefaultRootWindow.restype = ctypes.c_ulong
        L.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        L.XQueryTree.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
                                 ctypes.POINTER(ctypes.c_ulong),
                                 ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
                                 ctypes.POINTER(ctypes.c_uint)]
        L.XFetchName.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_char_p)]
        L.XFree.argtypes = [ctypes.c_void_p]
        L.XTranslateCoordinates.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
                                            ctypes.c_int, ctypes.c_int,
                                            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
                                            ctypes.POINTER(ctypes.c_ulong)]
        L.XGetGeometry.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
                                   ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
                                   ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint),
                                   ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint)]
        L.XInternAtom.restype = ctypes.c_ulong
        L.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        L.XGetWindowProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_long,
                                         ctypes.c_long, ctypes.c_int, ctypes.c_ulong,
                                         ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int),
                                         ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
                                         ctypes.POINTER(ctypes.c_void_p)]
        L.XMoveResizeWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_uint, ctypes.c_uint]
        L.XFlush.argtypes = [ctypes.c_void_p]
        L.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.d = L.XOpenDisplay(None)
        if not self.d:
            raise RuntimeError("cannot open the X display (DISPLAY=%r)" % os.environ.get("DISPLAY"))
        self.root = L.XDefaultRootWindow(self.d)

    def children(self, win):
        root, parent = ctypes.c_ulong(), ctypes.c_ulong()
        kids, n = ctypes.POINTER(ctypes.c_ulong)(), ctypes.c_uint()
        if not self.lib.XQueryTree(self.d, win, ctypes.byref(root), ctypes.byref(parent),
                                   ctypes.byref(kids), ctypes.byref(n)):
            return []
        out = [kids[i] for i in range(n.value)]
        if kids:
            self.lib.XFree(kids)
        return out

    def name(self, win):
        p = ctypes.c_char_p()
        if self.lib.XFetchName(self.d, win, ctypes.byref(p)) and p.value is not None:
            s = p.value.decode("utf-8", "replace")
            self.lib.XFree(p)
            return s
        return ""

    def find(self, pred):
        stack, found = [self.root], []
        while stack:
            w = stack.pop()
            if w != self.root and pred(self.name(w)):
                found.append(w)
            stack.extend(self.children(w))
        return found

    def client_rect(self, win):
        """Absolute (x, y) of the client area and its (width, height)."""
        r, x, y = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_int()
        w, h, b, dep = ctypes.c_uint(), ctypes.c_uint(), ctypes.c_uint(), ctypes.c_uint()
        self.lib.XGetGeometry(self.d, win, ctypes.byref(r), ctypes.byref(x), ctypes.byref(y),
                              ctypes.byref(w), ctypes.byref(h), ctypes.byref(b), ctypes.byref(dep))
        ax, ay, child = ctypes.c_int(), ctypes.c_int(), ctypes.c_ulong()
        self.lib.XTranslateCoordinates(self.d, win, self.root, 0, 0, ctypes.byref(ax), ctypes.byref(ay),
                                       ctypes.byref(child))
        return ax.value, ay.value, w.value, h.value

    def frame_extents(self, win):
        """(left, top) of _NET_FRAME_EXTENTS, or (0, 0) if the window manager does not set it."""
        atom = self.lib.XInternAtom(self.d, b"_NET_FRAME_EXTENTS", 1)
        if not atom:
            return 0, 0
        typ, fmt = ctypes.c_ulong(), ctypes.c_int()
        n, rest, data = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p()
        ok = self.lib.XGetWindowProperty(self.d, win, atom, 0, 4, 0, 0, ctypes.byref(typ), ctypes.byref(fmt),
                                         ctypes.byref(n), ctypes.byref(rest), ctypes.byref(data))
        if ok != 0 or not data.value or n.value < 4:
            return 0, 0
        vals = ctypes.cast(data, ctypes.POINTER(ctypes.c_long))
        left, top = int(vals[0]), int(vals[2])
        self.lib.XFree(data)
        return left, top

    def move_resize(self, win, x, y, w, h):
        self.lib.XMoveResizeWindow(self.d, win, x, y, w, h)
        self.lib.XFlush(self.d)

    def close(self):
        self.lib.XCloseDisplay(self.d)


def read_geometry(rviz_config):
    with open(rviz_config, "r", encoding="utf-8") as f:
        g = yaml.safe_load(f)["Window Geometry"]
    return int(g["X"]), int(g["Y"]), int(g["Width"]), int(g["Height"])


def log(msg):
    print(f"[place_rviz_window] {msg}", flush=True)


def place(x11, win, fx, fy, w, h):
    """Move the window until its client area is at frame position (fx, fy) + frame extents."""
    time.sleep(1.0)                       # let the window manager finish its own placement first
    left, top = x11.frame_extents(win)
    tx, ty = fx + left, fy + top          # wanted absolute position of the client area
    rx, ry = tx, ty
    for _ in range(6):
        x11.move_resize(win, rx, ry, w, h)
        time.sleep(0.3)
        ax, ay, aw, ah = x11.client_rect(win)
        if abs(ax - tx) <= TOLERANCE_PX and abs(ay - ty) <= TOLERANCE_PX and (aw, ah) == (w, h):
            return True, (ax, ay, aw, ah)
        rx, ry = rx + (tx - ax), ry + (ty - ay)
    return False, x11.client_rect(win)


def main(argv=None):
    argv = [a for a in (sys.argv[1:] if argv is None else argv) if not a.startswith("-")]
    if not argv:
        log("usage: place_rviz_window /path/to/avatar.rviz")
        return 2
    cfg = os.path.realpath(argv[0])
    try:
        fx, fy, w, h = read_geometry(cfg)
        x11 = _X11()
    except Exception as e:                # never break the launch because of the window position
        log(f"skipped: {e}")
        return 0
    want = os.path.basename(cfg)
    is_rviz = lambda n: n.endswith(" - RViz") and want in n   # title: "<config path>[*] - RViz"
    deadline = time.time() + TIMEOUT_S
    try:
        old = set(x11.find(is_rviz))      # RViz windows that were already open: wait for the new one
        wins = []
        while time.time() < deadline and not wins:
            wins = [w_ for w_ in x11.find(is_rviz) if w_ not in old]
            if not wins:
                time.sleep(0.2)
        if not wins:
            wins = [w_ for w_ in x11.find(is_rviz)]
            if not wins:
                log(f"no RViz window for {want} after {TIMEOUT_S:.0f} s")
                return 0
        for win in wins:
            ok, rect = place(x11, win, fx, fy, w, h)
            log(("placed" if ok else "could not place exactly") +
                f": client area at +{rect[0]}+{rect[1]}, size {rect[2]}x{rect[3]} "
                f"(config X={fx} Y={fy} Width={w} Height={h})")
        return 0
    finally:
        x11.close()


if __name__ == "__main__":
    sys.exit(main())
