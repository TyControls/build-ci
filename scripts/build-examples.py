#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build every example, and the theme builder, for one target with lazbuild (#584).

Always with a PRIVATE Lazarus config (--pcp) and --skip-dependencies:
  - lazbuild rewrites the package links of the config it runs with. Without --pcp that is the
    machine-wide one, and the user's IDE then builds whichever tree was linked last.
  - Without --skip-dependencies a private config has no record of LCL and LazUtils being built,
    so lazbuild rebuilds them inside the Lazarus install, under every other build on the machine.
LCL, LazUtils, BGRABitmap and the other packages of the Lazarus install must therefore already
be compiled for the target. A package that is not (on an i386 Lazarus tree, Printer4Lazarus for
instance) can be given with --extra-package: copy it somewhere private, and it is linked and
built into its own folder before this tree's packages.

Steps:
  1. the private config: environmentoptions.xml copied in (from --env-options, by default the
     user's own Lazarus config) when it has none yet; links to BGRABitmap, the --extra-package
     packages and this tree's packages (tycontrols*.lpk);
  2. those packages built with -B, in dependency order;
  3. every project built with -B, --jobs at a time, each job on a copy of the config (lazbuild
     rewrites packagefiles.xml on every run, and two runs sharing one config tread on each
     other). A project passes when lazbuild exits 0 AND the program is where
     scripts/pack-examples.py will look for it.

Usage (this machine):
  python scripts/build-examples.py --pcp E:/tmp/pcp-win64 --cpu x86_64 --os win64
  python scripts/build-examples.py --pcp E:/tmp/pcp-win32 --cpu i386 --os win32 \\
      --lazbuild D:/fpcupdeluxe/lazarus/lazbuild.exe --lazarusdir D:/fpcupdeluxe/lazarus \\
      --env-options D:/fpcupdeluxe/config_lazarus/environmentoptions.xml \\
      --extra-package E:/tmp/printers/printer4lazarus.lpk
Exit code 1 when a package or a project failed; the first error lines of each are printed and
the whole logs are in --log-dir.

Standard library only; nothing here assumes Windows.
"""
import argparse, concurrent.futures, glob, importlib.util, os, re, shutil, subprocess, sys, time
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def _load_packer():
    spec = importlib.util.spec_from_file_location('pack_examples', os.path.join(HERE, 'pack-examples.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


packer = _load_packer()


def default_env_options():
    if os.name == 'nt':
        return os.path.join(os.environ.get('LOCALAPPDATA', ''), 'lazarus', 'environmentoptions.xml')
    return os.path.expanduser('~/.lazarus/environmentoptions.xml')


def bgra_from_config(config_dir):
    """BGRABitmapPack's .lpk as the given Lazarus config links it, or None."""
    pf = os.path.join(config_dir, 'packagefiles.xml')
    if not os.path.isfile(pf):
        return None
    try:
        root = ET.parse(pf).getroot()
    except ET.ParseError:
        return None
    for item in root.iter():
        name = item.find('Name')
        fn = item.find('Filename')
        if name is not None and fn is not None and name.get('Value', '').lower() == 'bgrabitmappack':
            if os.path.isfile(fn.get('Value', '')):
                return fn.get('Value')
    return None


def tree_packages(tree):
    """The tree's runtime and design-time packages, each after the ones it requires."""
    lpks = sorted(glob.glob(os.path.join(tree, '*.lpk')))
    names = {os.path.splitext(os.path.basename(p))[0].lower(): p for p in lpks}
    needs = {}
    for name, path in names.items():
        root = ET.parse(path).getroot()
        req = {e.get('Value', '').lower() for e in root.iter('PackageName')}
        needs[name] = req & set(names)
    order, done = [], set()

    def visit(n, stack=()):
        if n in done:
            return
        if n in stack:
            raise SystemExit('build-examples: package cycle at ' + n)
        for d in sorted(needs[n]):
            visit(d, stack + (n,))
        done.add(n)
        order.append(names[n])

    for n in sorted(names):
        visit(n)
    return order


ERR = re.compile(r'(Error|Fatal):|^Error |error: ', re.I)


def first_errors(text, n=5):
    lines = [l.strip() for l in text.splitlines() if ERR.search(l) and 'SetupCompiler' not in l]
    return lines[:n]


class Lazbuild:
    def __init__(self, exe, lazarusdir, target_args):
        self.exe = exe
        self.lazarusdir = lazarusdir
        self.target_args = target_args

    def run(self, pcp, args, log):
        cmd = [self.exe, '--pcp=' + pcp]
        if self.lazarusdir:
            cmd.append('--lazarusdir=' + self.lazarusdir)
        cmd += args
        t0 = time.time()
        r = subprocess.run(cmd, capture_output=True)
        out = (r.stdout + r.stderr).decode('utf-8', 'replace')
        if log:
            with open(log, 'w', encoding='utf-8') as h:
                h.write(' '.join(cmd) + '\n\n' + out)
        return r.returncode, out, time.time() - t0

    def build(self, pcp, target, log):
        """-B --skip-dependencies, always. Never call lazbuild without both of these and --pcp."""
        return self.run(pcp, ['--skip-dependencies', '-B'] + self.target_args + [target], log)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Build the examples and the theme builder for one target.')
    ap.add_argument('--pcp', required=True, help='private Lazarus config folder (created when missing)')
    ap.add_argument('--lazbuild', default='lazbuild', help='lazbuild executable (default: on PATH)')
    ap.add_argument('--lazarusdir', help='the Lazarus tree to build against (default: from the config)')
    ap.add_argument('--env-options', help="environmentoptions.xml to start the config from "
                    "(default: the user's own Lazarus config); used only when the config has none")
    ap.add_argument('--bgra', help='bgrabitmappack.lpk (default: the one the --env-options config links)')
    ap.add_argument('--extra-package', action='append', default=[],
                    help='a package to link and build first (a private copy of one the Lazarus tree '
                         'has not compiled for the target); repeatable')
    ap.add_argument('--cpu', required=True, help='target CPU: x86_64, i386, aarch64')
    ap.add_argument('--os', required=True, dest='target_os', help='target OS: win64, win32, linux, darwin')
    ap.add_argument('--ws', help='widgetset: win32, gtk2, qt6, cocoa (default: the platform default)')
    ap.add_argument('--compiler', help='the FPC compiler for a cross target')
    ap.add_argument('--jobs', type=int, default=max(1, min(8, (os.cpu_count() or 2) // 2)),
                    help='projects built at once')
    ap.add_argument('--only', help='comma-separated names or group/name folders to build')
    ap.add_argument('--no-packages', action='store_true', help="skip step 2 (the tree's packages are built)")
    ap.add_argument('--tree', default=REPO, help='the source tree (default: this one)')
    ap.add_argument('--log-dir', help='where the build logs go (default: <pcp>-logs)')
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(line_buffering=True)   # progress shows up in a log as it happens

    tree = os.path.abspath(a.tree)
    pcp = os.path.abspath(a.pcp)
    log_dir = os.path.abspath(a.log_dir or pcp.rstrip('/\\') + '-logs')
    jobs_dir = pcp.rstrip('/\\') + '-jobs'
    exe = shutil.which(a.lazbuild) or a.lazbuild
    if not os.path.isfile(exe):
        raise SystemExit('build-examples: lazbuild not found: ' + a.lazbuild)
    target_args = ['--cpu=' + a.cpu, '--os=' + a.target_os]
    if a.ws:
        target_args.append('--ws=' + a.ws)
    if a.compiler:
        target_args.append('--compiler=' + a.compiler)
    lb = Lazbuild(exe, a.lazarusdir, target_args)
    os.makedirs(pcp, exist_ok=True)
    os.makedirs(log_dir, exist_ok=True)

    # ---- 1. the private config ----
    env_src = a.env_options or default_env_options()
    if not os.path.isfile(os.path.join(pcp, 'environmentoptions.xml')):
        if os.path.isfile(env_src):
            shutil.copy2(env_src, pcp)
            print('config: %s (environment options from %s)' % (pcp, env_src))
        else:
            print('config: %s (no environmentoptions.xml to start from; lazbuild defaults)' % pcp)
    bgra = a.bgra or bgra_from_config(os.path.dirname(env_src))
    links = ([bgra] if bgra else []) + [os.path.abspath(p) for p in a.extra_package]
    pkgs = tree_packages(tree)
    for lpk in links + pkgs:
        rc, out, _ = lb.run(pcp, ['--add-package-link', lpk], None)
        if rc != 0:
            print('could not link %s:\n%s' % (lpk, out))
            return 1
    if not bgra:
        print('note: no BGRABitmap package given or found; relying on the config having it')

    # ---- 2. packages ----
    failed = []
    if not a.no_packages:
        for lpk in [os.path.abspath(p) for p in a.extra_package] + pkgs:
            name = os.path.basename(lpk)
            rc, out, secs = lb.build(pcp, lpk, os.path.join(log_dir, 'pkg-' + name + '.log'))
            print('%-4s %-40s %5.0f s' % ('ok' if rc == 0 else 'FAIL', 'package ' + name, secs))
            if rc != 0:
                for l in first_errors(out):
                    print('       ' + l)
                print('a package failed; not building the examples')
                return 1

    # ---- 3. projects ----
    projects = packer.find_projects(tree, a.only)
    if os.path.exists(jobs_dir):
        shutil.rmtree(jobs_dir)
    os.makedirs(jobs_dir)

    def job(p):
        tag = p.rel.replace('/', '-')
        cfg = os.path.join(jobs_dir, tag)
        shutil.copytree(pcp, cfg)
        try:
            rc, out, secs = lb.build(cfg, p.lpi, os.path.join(log_dir, tag + '.log'))
        finally:
            shutil.rmtree(cfg, ignore_errors=True)
        program = packer.program_path(p, a.cpu, a.target_os)
        errors = first_errors(out)
        if rc == 0 and not os.path.isfile(program):
            errors = ['lazbuild succeeded but the program is not at %s' % os.path.relpath(program, tree)]
            rc = -1
        return p, rc, secs, errors

    t0 = time.time()
    print('building %d project(s) for %s-%s%s, %d at a time' % (
        len(projects), a.cpu, a.target_os, ('-' + a.ws) if a.ws else '', a.jobs))
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, a.jobs)) as pool:
        futures = [pool.submit(job, p) for p in projects]
        for f in concurrent.futures.as_completed(futures):
            p, rc, secs, errors = f.result()
            print('%-4s %-40s %5.0f s' % ('ok' if rc == 0 else 'FAIL', p.rel, secs))
            if rc != 0:
                failed.append(p.rel)
                for l in errors or ['(no error line; see the log)']:
                    print('       ' + l)
    shutil.rmtree(jobs_dir, ignore_errors=True)
    print('%d built, %d failed (%.0f s); logs in %s' % (
        len(projects) - len(failed), len(failed), time.time() - t0, log_dir))
    if failed:
        print('failed: ' + ' '.join(failed))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
