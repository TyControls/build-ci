#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Start every program of an unpacked archive (the examples, or the theme builder) and check
that it shows a window.

Linux, under xvfb-run:
    xvfb-run -a -s "-screen 0 1920x1200x24" python3 smoke-launch.py <unpacked archive folder>
macOS, in the runner's own desktop session (winlist is scripts/winlist.swift, compiled):
    python3 smoke-launch.py --winlist ./winlist <unpacked archive folder>

A program passes when, within --timeout seconds, it is still running and owns a window of a
usable size on the screen. On macOS it must then also quit when it is asked to, the way the
Dock asks (TyControls/TyControls#588: a bundle whose programs could not be closed passed the
window check). On Linux xdotool finds the windows by the _NET_WM_PID that GTK and
Qt both set; on macOS winlist prints the window server's list, which names the owning process.
A program fails when it exits on its own (a missing shared library ends it at once; its output
is printed) or shows nothing. Only processes started here are ended, by their own PID.

With --shots <folder> the screen is saved as a PNG while each program named in --shoot has
its window up (ImageMagick's import on Linux, screencapture on macOS), so a person can look at
what the build draws.

What this does not catch: anything after the first window. A program that falls back quietly
when a run-time file is missing still passes.
"""
import argparse, os, plistlib, shutil, signal, subprocess, sys, tempfile, time


def apps_below(root):
    """macOS: the executable of every <x>.app below the folder, at any depth."""
    found = []
    for dirpath, dirnames, _ in os.walk(root):
        dirnames.sort()
        for app in [d for d in dirnames if d.endswith('.app')]:
            dirnames.remove(app)                  # nothing to look for inside a bundle
            contents = os.path.join(dirpath, app, 'Contents')
            with open(os.path.join(contents, 'Info.plist'), 'rb') as h:
                exe = os.path.join(contents, 'MacOS', plistlib.load(h)['CFBundleExecutable'])
            if os.path.isfile(exe):
                found.append(exe)
    return found


def programs_below(root):
    """ELF executables below the folder, at any depth: <group>/<name>/<program> in the examples
    archive, <program> at the top of the theme builder's. The lib folder holds libraries."""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        if dirpath == root and 'lib' in dirnames:
            dirnames.remove('lib')
        for f in sorted(filenames):
            path = os.path.join(dirpath, f)
            if os.path.isfile(path) and not os.path.islink(path) and os.access(path, os.X_OK):
                with open(path, 'rb') as h:
                    if h.read(4) == b'\x7fELF':
                        found.append(path)
    return found


WINLIST = None


def windows_of(pid):
    """[(id, width, height)] of the on-screen windows the process owns."""
    if WINLIST:
        r = subprocess.run([WINLIST], capture_output=True, text=True)
        result = []
        for line in r.stdout.splitlines():
            f = line.split()          # pid layer width height
            if len(f) == 4 and f[0] == str(pid) and f[1] == '0':
                result.append(('-', int(f[2]), int(f[3])))
        return result
    r = subprocess.run(['xdotool', 'search', '--onlyvisible', '--pid', str(pid)],
                       capture_output=True, text=True)
    result = []
    for wid in r.stdout.split():
        g = subprocess.run(['xdotool', 'getwindowgeometry', '--shell', wid],
                           capture_output=True, text=True)
        vals = dict(l.split('=', 1) for l in g.stdout.splitlines() if '=' in l)
        try:
            result.append((wid, int(vals['WIDTH']), int(vals['HEIGHT'])))
        except (KeyError, ValueError):
            pass
    return result


def screenshot(path):
    if sys.platform == 'darwin':
        cmd = ['screencapture', '-x', path]
    else:
        cmd = ['import', '-window', 'root', path]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=60)
        return r.returncode == 0 and os.path.isfile(path)
    except (OSError, subprocess.TimeoutExpired):
        return False


def quits(proc, timeout=10):
    """macOS: asks the program to quit; True when it has ended by itself."""
    subprocess.run([WINLIST, 'quit', str(proc.pid)], capture_output=True)
    try:
        proc.wait(timeout)
        return True
    except subprocess.TimeoutExpired:
        return False


def end(proc):
    if proc.poll() is None:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(10)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root', help='the unpacked archive folder (the one holding README.txt)')
    ap.add_argument('--timeout', type=int, default=30)
    ap.add_argument('--winlist', help='macOS: the compiled scripts/winlist.swift')
    ap.add_argument('--shots', help='folder for screenshots')
    ap.add_argument('--shoot', default='demo,TyWordpad,admin,music,themebuilder,grid_example',
                    help='program names to take a screenshot of (comma-separated)')
    a = ap.parse_args()
    global WINLIST
    if sys.platform == 'darwin':
        if not a.winlist or not os.path.isfile(a.winlist):
            raise SystemExit('smoke-launch: --winlist <compiled winlist.swift> is required on macOS')
        WINLIST = os.path.abspath(a.winlist)
        programs = apps_below(a.root)
    else:
        if not os.environ.get('DISPLAY'):
            raise SystemExit('smoke-launch: no DISPLAY; run under xvfb-run')
        if not shutil.which('xdotool'):
            raise SystemExit('smoke-launch: xdotool is not installed')
        programs = programs_below(a.root)
    if not programs:
        raise SystemExit('smoke-launch: no programs below ' + a.root)
    bad, ok = [], 0
    shoot = {n.strip() for n in a.shoot.split(',') if n.strip()} if a.shots else set()
    if a.shots:
        os.makedirs(a.shots, exist_ok=True)
    for path in programs:
        rel = os.path.relpath(path, a.root)
        log = tempfile.TemporaryFile()
        proc = subprocess.Popen([path], cwd=os.path.dirname(path), stdout=log, stderr=subprocess.STDOUT)
        shown, closed, took = None, True, 0
        t0 = time.time()
        try:
            while time.time() - t0 < a.timeout:
                time.sleep(0.5)
                if proc.poll() is not None:
                    break
                big = [w for w in windows_of(proc.pid) if w[1] >= 50 and w[2] >= 30]
                if big:
                    shown = big[0]
                    took = time.time() - t0
                    if os.path.basename(path) in shoot:
                        time.sleep(3)          # let it finish its first paint
                        if proc.poll() is None:
                            shot = os.path.join(a.shots, os.path.basename(path) + '.png')
                            print('        screenshot %s' % ('saved' if screenshot(shot) else 'FAILED'))
                    break
            if shown and WINLIST:
                time.sleep(1)
                closed = quits(proc)
        finally:
            code = proc.poll()
            end(proc)
        log.seek(0)
        output = log.read().decode('utf-8', 'replace').strip().splitlines()
        log.close()
        if shown and closed:
            ok += 1
            print('  ok  %-44s %4.1fs  %dx%d' % (rel, took, shown[1], shown[2]), flush=True)
        elif shown:
            bad.append(rel)
            print('FAIL  %-44s shows a window, but does not quit when asked to' % rel, flush=True)
        else:
            why = ('exited on its own with code %s' % code) if code is not None else \
                  ('no window after %d s' % a.timeout)
            bad.append(rel)
            print('FAIL  %-44s %s' % (rel, why), flush=True)
            for l in output[-8:]:
                print('        ' + l)
    print('smoke: %d of %d programs opened a window%s' %
          (ok, len(programs), ' and quit when asked to' if WINLIST else ''))
    if bad:
        print('failed: ' + ' '.join(bad))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
