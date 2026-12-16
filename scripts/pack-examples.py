#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pack the built examples of one target into a release archive (#584).

The tree must already hold the examples built for the target (scripts/build-examples.py does
that). For every example, and for the theme builder when it has been built for the target, this
copies the program, strips its debug information, adds the files the program reads at run time,
and writes one archive plus its .sha256 next to it:

    <out>/TyControls-<version>-examples-<platform>.7z        (Windows: solid LZMA2, needs 7z)
    <out>/TyControls-<version>-examples-<platform>.tar.xz    (Linux: programs 0755)
    <out>/TyControls-<version>-examples-<platform>.tar.xz    (macOS: .app bundles)
    <out>/<archive>.sha256                                    (sha256sum format)

Inside, every program sits in a folder of its own, the same two levels as in the repository:

    TyControls-<version>-examples-<platform>/
      README.txt, COPYING.*.txt
      classic/<name>/<program>   + languages/, its assets, a copy of themes/ where it looks for one
      modern/<name>/<program>    + ...
      tools/themebuilder/<program> + languages/

Run-time files are the git-tracked files of the example's folder minus source and build files,
minus files the .lpi embeds as resources, minus subfolders that are projects of their own. A
copy of the repository's themes/ goes next to every example whose source looks for a "themes"
folder beside the program.

Usage:
  python scripts/pack-examples.py --cpu x86_64 --os win64
  python scripts/pack-examples.py --cpu i386 --os win32 --only richedit,theming,themebuilder
  python scripts/pack-examples.py --cpu x86_64 --os linux --ws gtk2 --out dist
Exit code 1 (and the list of names) when an example has no built program for the target,
unless --allow-missing is given; also non-zero on bad arguments or a tool that fails.

On macOS every program becomes an .app bundle with its run-time files inside: a downloaded,
unsigned app is started from a read-only copy of the bundle alone, so files beside the bundle
would not be found. The files are in Contents/Resources, and Contents/MacOS has a symbolic link
to each, because the programs look next to the executable. (Plain files next to the executable
would be signed through extended attributes, which a .tar does not carry; a bundle whose seal
is broken is reported as damaged.) Each bundle gets an ad-hoc signature; an arm64 Mac does not
start a program without one.

Standard library only. The Windows and Linux archives can be packed on any host; the macOS
one needs a Mac (strip, codesign).
"""
import argparse, glob, hashlib, os, re, shutil, stat, subprocess, sys, tarfile, time
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Files that are only needed to build an example, never to run one.
BUILD_ONLY_EXT = {
    '.pas', '.pp', '.p', '.inc', '.lpr', '.lpi', '.lps', '.lpk', '.lpg', '.lfm', '.lrs', '.res',
    '.rc', '.ico', '.icns', '.manifest', '.o', '.ppu', '.a', '.compiled', '.rsj', '.pot', '.md',
    '.py', '.sh', '.ps1', '.bat', '.cmd',
}
BUILD_ONLY_NAMES = {'.gitignore', '.gitattributes'}
SKIP_DIRS = {'lib', 'backup'}

# The examples the README points to first: (relative folder, English line, Chinese line).
FEATURED = [
    ('classic/demo',
     'about fifty controls in one window; the toolbar switches theme, light and dark, accent color and density',
     '五十多种常用控件放在一个窗口里，工具栏可以切换主题、亮暗、强调色和密度'),
    ('classic/richedit',
     'TyWordpad, a word processor built on TTyRichEdit: RTF, Markdown and HTML, tables, print preview',
     'TyWordpad 写字板，基于 TTyRichEdit，能编辑 RTF，读写 Markdown 和 HTML，带表格和打印预览'),
    ('classic/theming',
     'the theme system: theme files, accent colors, following the system, hot reload',
     '主题系统：主题文件、强调色、跟随系统设置、热重载'),
    ('modern/admin',
     'an admin dashboard in the Modern density: navigation, tables, charts, forms and dialogs',
     '用 Modern 密度做的后台管理：侧边导航、表格、图表、表单和对话框'),
    ('modern/music',
     'a music player with albums, a queue and the bundled WAV tracks',
     '音乐播放器：专辑、播放队列，自带几首 WAV 曲目'),
    ('tools/themebuilder',
     'the theme builder: edit a .tycss theme and watch the controls change as you type',
     '主题编辑器：编辑 .tycss 主题，边改边看控件的效果'),
]


class Project:
    """One example (or the theme builder): <tree>/<group>/<name>/<x>.lpi."""

    def __init__(self, lpi, tree):
        self.lpi = lpi
        self.dir = os.path.dirname(lpi)
        rel = os.path.relpath(self.dir, tree).replace(os.sep, '/')
        if rel.startswith('examples/'):
            rel = rel[len('examples/'):]
        self.rel = rel                        # classic/richedit, modern/admin, tools/themebuilder
        self.group, _, self.name = rel.rpartition('/')
        self.is_tool = rel.startswith('tools/')

    def __repr__(self):
        return self.rel


def find_projects(tree, only=None):
    """Every example .lpi two levels below examples/, then the theme builder. `only` holds
    names ("richedit") or folders ("classic/richedit"); a bare name matches in every group."""
    lpis = sorted(glob.glob(os.path.join(tree, 'examples', '*', '*', '*.lpi')))
    tb = os.path.join(tree, 'tools', 'themebuilder', 'themebuilder.lpi')
    if os.path.isfile(tb):
        lpis.append(tb)
    projects = [Project(p, tree) for p in lpis]
    if only:
        wanted = [w.strip().strip('/') for w in only.split(',') if w.strip()]
        unknown = [w for w in wanted if not any(w in (p.name, p.rel) for p in projects)]
        if unknown:
            raise SystemExit('pack-examples: no such example: ' + ', '.join(unknown))
        projects = [p for p in projects if p.name in wanted or p.rel in wanted]
    return projects


def _lpi_root(lpi):
    return ET.parse(lpi).getroot()


def main_source(lpi):
    """The program's main source (.lpr), as the .lpi lists it."""
    root = _lpi_root(lpi)
    units = root.find('ProjectOptions/Units')
    if units is not None:
        for u in units:
            fn = u.find('Filename')
            if fn is not None and fn.get('Value', '').lower().endswith(('.lpr', '.dpr', '.pas', '.pp')):
                return fn.get('Value')
    found = glob.glob(os.path.join(os.path.dirname(lpi), '*.lpr'))
    return os.path.basename(found[0]) if found else os.path.splitext(os.path.basename(lpi))[0] + '.lpr'


def exe_suffix(target_os):
    return '.exe' if target_os in ('win32', 'win64', 'wince') else ''


def program_path(project, cpu, target_os):
    """Where lazbuild puts the program for cpu-os. With a <Target><Filename> in the .lpi it is
    that path (relative to the project folder); without one Lazarus writes the program into the
    unit output directory, named after the main source (the projects here say
    lib/$(TargetCPU)-$(TargetOS) there). Either way the widgetset is not part of the path."""
    root = _lpi_root(project.lpi)
    co = root.find('CompilerOptions')
    target = co.find('Target/Filename') if co is not None else None
    unit_out = co.find('SearchPaths/UnitOutputDirectory') if co is not None else None

    def expand(s):
        s = re.sub(r'\$\(TargetCPU\)', cpu, s, flags=re.I)
        s = re.sub(r'\$\(TargetOS\)', target_os, s, flags=re.I)
        s = re.sub(r'\$\(ProjPath\)[/\\]?', '', s, flags=re.I)
        return s.replace('\\', '/')

    if target is not None and target.get('Value'):
        rel = expand(target.get('Value'))
    else:
        out = expand(unit_out.get('Value')) if unit_out is not None and unit_out.get('Value') else '.'
        rel = out.rstrip('/') + '/' + os.path.splitext(main_source(project.lpi))[0]
    if '$(' in rel:
        raise SystemExit('pack-examples: %s: cannot expand the program path %r' % (project.rel, rel))
    path = os.path.normpath(os.path.join(project.dir, rel))
    suffix = exe_suffix(target_os)
    if suffix and not path.lower().endswith(suffix):
        path += suffix
    return path


def embedded_resources(project):
    """Files the .lpi links into the program as resources: not needed beside it."""
    root = _lpi_root(project.lpi)
    res = set()
    for r in root.iter():
        if r.tag.startswith('Resource_') and r.get('FileName'):
            res.add(os.path.normpath(os.path.join(project.dir, r.get('FileName'))))
    return res


def tracked_files(tree):
    """The repository's tracked files (relative, '/'), or None when the tree is not a git tree."""
    try:
        out = subprocess.run(['git', '-C', tree, 'ls-files', '-z'], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return [p for p in out.stdout.decode('utf-8').split('\0') if p]


def files_below(tree, tracked, rel_dir):
    """Files below <tree>/<rel_dir>, as paths relative to it. Tracked files when the tree is a git
    tree; otherwise everything on disk except the build output folders."""
    rel_dir = rel_dir.strip('/') + '/'
    if tracked is not None:
        return [p[len(rel_dir):] for p in tracked if p.startswith(rel_dir)]
    base = os.path.join(tree, rel_dir)
    result = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith('.')]
        for f in filenames:
            result.append(os.path.relpath(os.path.join(dirpath, f), base).replace(os.sep, '/'))
    return result


def runtime_files(project, tree, tracked):
    """(relative paths of the run-time files, whether the program looks for themes/)."""
    rel_dir = os.path.relpath(project.dir, tree).replace(os.sep, '/')
    files = files_below(tree, tracked, rel_dir)
    embedded = embedded_resources(project)
    # subfolders that are projects of their own (tools/themebuilder/icon builds the icon)
    sub_projects = {os.path.dirname(f) + '/' for f in files
                    if f.lower().endswith('.lpi') and '/' in f}
    wants_themes = False
    keep = []
    for f in files:
        parts = f.split('/')
        low = f.lower()
        ext = os.path.splitext(low)[1]
        if ext in ('.pas', '.pp', '.lpr', '.inc'):
            with open(os.path.join(project.dir, f), 'rb') as h:
                text = h.read().decode('utf-8', 'replace')
            # Dir + 'themes' + PathDelim: the program looks for a themes/ folder next to itself
            # (walking up from the program on a source tree). A bare 'themes' elsewhere (the
            # theme builder compares folder names with it) does not count.
            if re.search(r"\+\s*'themes'|'themes'\s*\+", text, re.I):
                wants_themes = True
        if any(p in SKIP_DIRS for p in parts[:-1]):
            continue
        if any(f.startswith(sp) for sp in sub_projects):
            continue
        if ext in BUILD_ONLY_EXT or parts[-1] in BUILD_ONLY_NAMES:
            continue
        if os.path.normpath(os.path.join(project.dir, f)) in embedded:
            continue
        keep.append(f)
    return sorted(keep), wants_themes


def read_version(tree):
    path = os.path.join(tree, 'source', 'tyControls.Types.pas')
    with open(path, encoding='utf-8') as h:
        m = re.search(r"TyVersion\s*=\s*'([^']+)'", h.read())
    if not m:
        raise SystemExit('pack-examples: could not read TyVersion from ' + path)
    return m.group(1)


def platform_name(cpu, target_os, ws):
    if target_os in ('win64', 'win32'):
        return target_os
    if target_os == 'linux':
        if not ws:
            raise SystemExit('pack-examples: --ws is required for linux (gtk2, qt6, ...)')
        arch = {'aarch64': 'arm64', 'x86_64': 'x86_64', 'i386': 'i386', 'arm': 'arm'}.get(cpu, cpu)
        return 'linux-%s-%s' % (arch, ws)
    if target_os == 'darwin':
        return 'macos-%s' % {'aarch64': 'arm64'}.get(cpu, cpu)
    raise SystemExit('pack-examples: unsupported --os ' + target_os)


def find_tool(given, names, extra):
    """`given`, else the first of `names` on PATH, else the first existing of `extra` (globs)."""
    if given:
        if not os.path.isfile(given) and not shutil.which(given):
            raise SystemExit('pack-examples: not found: ' + given)
        return shutil.which(given) or given
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    for pattern in extra:
        hits = sorted(glob.glob(pattern), reverse=True)
        if hits:
            return hits[0]
    return None


def find_strip(given):
    return find_tool(given, ['strip'], [
        r'C:\lazarus\fpc\*\bin\x86_64-win64\strip.exe',
        r'C:\lazarus\fpc\*\bin\i386-win32\strip.exe',
        r'C:\fpc\*\bin\x86_64-win64\strip.exe',
        '/usr/bin/strip',
    ])


def find_7z(given):
    return find_tool(given, ['7z', '7za', '7zz'], [
        r'C:\Program Files\7-Zip\7z.exe',
        r'C:\Program Files (x86)\7-Zip\7z.exe',
    ])


def readme(version, platform, cpu, target_os, ws, programs, bundled=()):
    """README.txt: English, then Chinese. `programs` maps a project folder to its program's
    path inside the archive; only the featured ones that are in the archive are listed."""
    if target_os.startswith('win'):
        bits = '64' if target_os == 'win64' else '32'
        where_en, where_zh = 'Windows (%s-bit)' % bits, 'Windows %s 位' % bits
        start_en, start_zh = 'start a program by double-clicking it', '双击程序就能运行'
        sign_en = ('The programs are not signed. The first time you start one, Windows SmartScreen '
                   'may say "Windows protected your PC". Click "More info", then "Run anyway".')
        sign_zh = ('程序没有数字签名。第一次运行时，Windows SmartScreen 可能提示'
                   '“Windows 已保护你的电脑”，点“更多信息”，再点“仍要运行”。')
    elif target_os == 'darwin':
        chip_en = 'Apple silicon' if cpu == 'aarch64' else 'Intel'
        chip_zh = 'Apple 芯片' if cpu == 'aarch64' else 'Intel 芯片'
        where_en, where_zh = 'macOS (%s)' % chip_en, 'macOS（%s）' % chip_zh
        start_en, start_zh = 'start an app by double-clicking it', '双击 app 就能运行'
        sign_en = ('The apps are not signed by a registered developer, so macOS refuses the first '
                   'start. Either open System Settings > Privacy & Security after that refusal and '
                   'click "Open Anyway", or clear the download mark of the whole folder once in '
                   'Terminal: xattr -dr com.apple.quarantine <the unpacked folder>')
        sign_zh = ('这些 app 没有用注册开发者的证书签名，第一次打开会被 macOS 拦下。被拦之后到'
                   '“系统设置 > 隐私与安全性”里点“仍要打开”；或者在终端里把整个文件夹的下载标记'
                   '一次清掉：xattr -dr com.apple.quarantine <解压出来的文件夹>')
    else:
        lib = {'gtk2': 'GTK 2', 'qt5': 'Qt 5', 'qt6': 'Qt 6'}.get(ws, ws)
        where_en, where_zh = 'Linux %s with %s' % (cpu, lib), 'Linux %s %s' % (cpu, lib)
        start_en, start_zh = 'start a program from its folder', '在程序所在的文件夹里运行它'
        pas_en = ' and libqt%spas' % ws[2:] if ws.startswith('qt') and not bundled else ''
        pas_zh = '和 libqt%spas' % ws[2:] if ws.startswith('qt') and not bundled else ''
        sign_en = ('The programs are not signed. They need the %s libraries%s. If a program does '
                   'not start, run it from a terminal to see which library is missing.' % (lib, pas_en))
        sign_zh = ('程序没有数字签名。运行前要装好 %s 的库%s。程序打不开时，在终端里运行它，'
                   '就能看到缺了哪个库。' % (lib, pas_zh))
        if bundled:
            names = ', '.join(bundled)
            sign_en += (' The lib folder holds %s, the binding between the programs and %s; keep it '
                        'where it is. It is built, unchanged, from the Lazarus sources '
                        '(lcl/interfaces/%s/cbindings, https://gitlab.com/freepascal.org/lazarus/lazarus) '
                        'and is under the LGPL 3 with a linking exception.' % (names, lib, ws))
            sign_zh += ('lib 文件夹里的 %s 是程序和 %s 之间的绑定库，请留在原处。它由 Lazarus 源码'
                        '（lcl/interfaces/%s/cbindings，https://gitlab.com/freepascal.org/lazarus/lazarus）'
                        '原样编译，许可证是带链接例外的 LGPL 3。' % (names, lib, ws))
    picks = [(programs[rel], en, zh) for rel, en, zh in FEATURED if rel in programs]
    en = ['TyControls %s examples for %s' % (version, where_en), '']
    en += _wrap('These are the example programs of TyControls %s, built for %s and ready to run. '
                'TyControls is a library of themed controls for Lazarus and Free Pascal; each '
                'program here shows part of it.' % (version, where_en)) + ['']
    if target_os == 'darwin':
        en += _wrap('Nothing needs to be installed: unpack the archive anywhere and %s. Each app '
                    'carries the files it reads (languages, themes, assets) inside.' % start_en) + ['']
    else:
        en += _wrap('Nothing needs to be installed: unpack the archive anywhere and %s. Keep each '
                    'program together with the files next to it (languages, themes, assets): it reads '
                    'them while it runs.' % start_en) + ['']
    en += _wrap(sign_en) + ['']
    if picks:
        en += ['Good ones to open first:', '']
        for path, line, _ in picks:
            en += ['  ' + path] + ['      ' + l for l in _wrap(line, 72)]
        en += ['']
    en += _wrap('The programs show Chinese on a Chinese system and English everywhere else.') + ['']
    en += ['Source code and documentation: https://github.com/TyControls/TyControls']
    zh = ['TyControls %s 示例程序（%s）' % (version, where_zh), '']
    gap = ' ' if ord(where_zh[-1]) < 0x2E80 else ''    # "Linux x86_64 Qt 6 编译" / "64 位编译"
    zh += _wrap('这是 TyControls %s 的示例程序，已经为 %s%s编译好，可以直接运行。'
                'TyControls 是给 Lazarus 和 Free Pascal 用的一套带主题的控件库，'
                '每个程序演示其中一部分。' % (version, where_zh, gap)) + ['']
    if target_os == 'darwin':
        zh += _wrap('不用安装：把压缩包解到任意位置，%s。每个 app 运行时要读的文件'
                    '（languages、themes、assets 等）都在它自己里面。' % start_zh) + ['']
    else:
        zh += _wrap('不用安装：把压缩包解到任意位置，%s。程序旁边的文件'
                    '（languages、themes、assets 等）运行时要读，请和程序放在一起。' % start_zh) + ['']
    zh += _wrap(sign_zh) + ['']
    if picks:
        zh += ['可以先看这几个：', '']
        for path, _, line in picks:
            zh += ['  ' + path] + ['      ' + l for l in _wrap(line, 72)]
        zh += ['']
    zh += ['系统语言是中文时界面显示中文，其他情况显示英文。', '']
    zh += ['源码和文档：https://github.com/TyControls/TyControls']
    lines = en + ['', '', '-' * 72, '', ''] + zh + ['']
    eol = '\r\n' if target_os.startswith('win') else '\n'
    return eol.join(lines)


def _width(text):
    return sum(2 if ord(c) > 0x2E7F else 1 for c in text)


def _wrap(text, width=80):
    """Wraps at spaces, and between two CJK characters; a line never starts with CJK
    punctuation. Widths count a CJK character as two columns."""
    tokens = re.findall(r'[\u2E80-\uFFEF]|[^\s\u2E80-\uFFEF]+|\s+', text)
    out, line = [], ''
    for t in tokens:
        if t.isspace():
            if line:
                line += ' '
            continue
        if line and _width(line.rstrip() + t) > width and t not in '，。、；：）”！？':
            carry = ''
            while line and line[-1] in '（“':     # an opening bracket goes with what it opens
                carry, line = line[-1] + carry, line[:-1]
            out.append(line.rstrip())
            line = carry
        line += t
    if line.strip():
        out.append(line.rstrip())
    return out


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def make_7z(sevenzip, staging_parent, root_name, archive):
    if os.path.exists(archive):
        os.remove(archive)          # "7z a" adds to an existing archive
    cmd = [sevenzip, 'a', '-t7z', '-m0=lzma2', '-mx=9', '-ms=on', '-mmt=on', '-bd', '-bso0',
           archive, root_name]
    r = subprocess.run(cmd, cwd=staging_parent, capture_output=True)
    if r.returncode != 0:
        sys.stderr.write(r.stdout.decode('utf-8', 'replace') + r.stderr.decode('utf-8', 'replace'))
        raise SystemExit('pack-examples: 7z failed with exit code %d' % r.returncode)


def make_tar_xz(staging_parent, root_name, archive, programs):
    """A .tar.xz whose modes do not depend on the host: directories and programs 0755, every
    other file 0644, owner root. Works the same when run on Windows."""
    if os.path.exists(archive):
        os.remove(archive)
    program_set = {os.path.normcase(os.path.abspath(p)) for p in programs}
    entries = []
    for dirpath, dirnames, filenames in os.walk(os.path.join(staging_parent, root_name)):
        dirnames.sort()
        entries.append(dirpath)
        # a symbolic link to a folder: os.walk lists it and does not go into it
        entries += [os.path.join(dirpath, d) for d in dirnames if os.path.islink(os.path.join(dirpath, d))]
        entries += [os.path.join(dirpath, f) for f in sorted(filenames)]
    with tarfile.open(archive, 'w:xz', preset=9, format=tarfile.PAX_FORMAT) as tar:
        for path in entries:
            arcname = os.path.relpath(path, staging_parent).replace(os.sep, '/')
            info = tar.gettarinfo(path, arcname)
            if info.isdir():
                info.mode = 0o755
            elif os.path.normcase(os.path.abspath(path)) in program_set:
                info.mode = 0o755
            else:
                info.mode = 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = 'root'
            if info.isfile():
                with open(path, 'rb') as f:
                    tar.addfile(info, f)
            else:
                tar.addfile(info)


INFO_PLIST = '''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleExecutable</key><string>%(exe)s</string>
  <key>CFBundleName</key><string>%(exe)s</string>
  <key>CFBundleIdentifier</key><string>%(ident)s</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleSignature</key><string>????</string>
  <key>CFBundleShortVersionString</key><string>%(version)s</string>
  <key>CFBundleVersion</key><string>%(version)s</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
</dict>
</plist>
'''


def write_bundle_info(app_dir, exe_name, rel, version):
    """Contents/Info.plist and PkgInfo of an .app whose executable is already in place."""
    ident = 'io.github.tycontrols.examples.' + re.sub(r'[^A-Za-z0-9]+', '-', rel).strip('-').lower()
    contents = os.path.join(app_dir, 'Contents')
    with open(os.path.join(contents, 'Info.plist'), 'w', encoding='utf-8', newline='\n') as h:
        h.write(INFO_PLIST % {'exe': exe_name, 'ident': ident, 'version': version})
    with open(os.path.join(contents, 'PkgInfo'), 'w', newline='\n') as h:
        h.write('APPL????')


STRIP_FORMS = set()      # the strip options that worked, for the summary


def strip_program(strip, path, target_os):
    """Removes the debug information and the symbols a program does not need to run."""
    if target_os == 'darwin':
        # Apple's strip: no --strip-all. Plain strip takes the most; it refuses some programs
        # ("symbols referenced by indirect symbol table entries"), -x and -S take less.
        tries = [[strip, path], [strip, '-x', path], [strip, '-S', path]]
    else:
        tries = [[strip, '--strip-all', path]]
    for cmd in tries:
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode == 0:
            STRIP_FORMS.add(' '.join(cmd[1:-1]) or '(no option)')
            return
    sys.stderr.write(r.stderr.decode('utf-8', 'replace'))
    raise SystemExit('pack-examples: strip failed on %s' % path)


def sign_bundle(app_dir, exe_path):
    """Ad-hoc signature, after everything is in the bundle. The whole bundle when codesign takes
    it; otherwise the executable alone, which is what an arm64 Mac insists on."""
    r = subprocess.run(['codesign', '--force', '--deep', '-s', '-', app_dir], capture_output=True)
    if r.returncode == 0:
        return 'bundle'
    first = r.stderr.decode('utf-8', 'replace').strip()
    r = subprocess.run(['codesign', '--force', '-s', '-', exe_path], capture_output=True)
    if r.returncode != 0:
        sys.stderr.write(first + '\n' + r.stderr.decode('utf-8', 'replace'))
        raise SystemExit('pack-examples: codesign failed on %s' % app_dir)
    return 'executable only (%s)' % first.splitlines()[-1] if first else 'executable only'


def main(argv=None):
    ap = argparse.ArgumentParser(description='Pack the built examples of one target into an archive.')
    ap.add_argument('--cpu', required=True, help='FPC target CPU: x86_64, i386, aarch64')
    ap.add_argument('--os', required=True, dest='target_os', help='FPC target OS: win64, win32, linux, darwin')
    ap.add_argument('--ws', help='LCL widgetset (linux: gtk2, qt6); names the platform only')
    ap.add_argument('--out', default=os.path.join(REPO, 'dist'), help='output folder (default dist/)')
    ap.add_argument('--tree', default=REPO, help='the source tree with the built examples (default: this one)')
    ap.add_argument('--strip', help='strip executable (default: on PATH or in the Lazarus install)')
    ap.add_argument('--no-strip', action='store_true', help='pack the programs as built (testing only)')
    ap.add_argument('--7z', dest='sevenzip', help='7z executable (default: on PATH or Program Files)')
    ap.add_argument('--only', help='comma-separated names or group/name folders to pack (testing)')
    ap.add_argument('--allow-missing', action='store_true',
                    help='pack what has been built instead of failing on examples with no program')
    ap.add_argument('--keep-staging', action='store_true', help='keep the unpacked folder next to the archive')
    ap.add_argument('--bundle-lib', action='append', default=[],
                    help='linux: a shared library to ship in lib/ (libQt6Pas.so.6 for qt6); every '
                         'program gets a run path to it, which needs patchelf; repeatable')
    a = ap.parse_args(argv)

    tree = os.path.abspath(a.tree)
    platform = platform_name(a.cpu, a.target_os, a.ws)
    is_darwin = a.target_os == 'darwin'
    if is_darwin and sys.platform != 'darwin':
        raise SystemExit('pack-examples: the macOS archive is packed on a Mac (strip, codesign)')
    version = read_version(tree)
    root_name = 'TyControls-%s-examples-%s' % (version, platform)
    is_windows = a.target_os.startswith('win')
    archive = os.path.join(os.path.abspath(a.out), root_name + ('.7z' if is_windows else '.tar.xz'))

    strip = None if a.no_strip else find_strip(a.strip)
    if not a.no_strip and not strip:
        raise SystemExit('pack-examples: no strip found; pass --strip <path>')
    sevenzip = find_7z(a.sevenzip) if is_windows else None
    if is_windows and not sevenzip:
        raise SystemExit('pack-examples: no 7z found; pass --7z <path>')

    projects = find_projects(tree, a.only)
    built, missing = [], []
    for p in projects:
        exe = program_path(p, a.cpu, a.target_os)
        if os.path.isfile(exe):
            built.append((p, exe))
        elif p.is_tool:
            print('note: %s has not been built for %s-%s, left out' % (p.rel, a.cpu, a.target_os))
        else:
            missing.append((p, exe))
    if missing:
        print('no program built for %s-%s:' % (a.cpu, a.target_os))
        for p, exe in missing:
            print('  %-24s (expected %s)' % (p.rel, os.path.relpath(exe, tree)))
        if not a.allow_missing:
            print('%d of %d examples missing; build them or pass --allow-missing' %
                  (len(missing), len([p for p in projects if not p.is_tool])))
            return 1
    if not built:
        print('nothing to pack')
        return 1

    os.makedirs(a.out, exist_ok=True)
    staging_parent = os.path.join(os.path.abspath(a.out), '.staging-' + platform)
    if os.path.exists(staging_parent):
        shutil.rmtree(staging_parent)
    staging = os.path.join(staging_parent, root_name)
    os.makedirs(staging)
    tracked = tracked_files(tree)
    themes = files_below(tree, tracked, 'themes')

    size_built = size_stripped = 0
    programs, readme_programs = [], {}
    for p, exe in built:
        dest_dir = os.path.join(staging, *p.rel.split('/'))
        app_dir = None
        if is_darwin:
            # <program>.app/Contents/MacOS/<program>; the run-time files in Contents/Resources
            app_dir = os.path.join(dest_dir, os.path.basename(exe) + '.app')
            exe_dir = os.path.join(app_dir, 'Contents', 'MacOS')
            dest_dir = os.path.join(app_dir, 'Contents', 'Resources')
            os.makedirs(exe_dir)
        else:
            exe_dir = dest_dir
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(exe_dir, os.path.basename(exe))
        shutil.copy2(exe, dest)
        size_built += os.path.getsize(dest)
        if strip:
            strip_program(strip, dest, a.target_os)
        if not is_windows:
            os.chmod(dest, os.stat(dest).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        size_stripped += os.path.getsize(dest)
        programs.append(dest)
        readme_programs[p.rel] = p.rel + '/' + os.path.basename(exe) + ('.app' if is_darwin else '')
        files, wants_themes = runtime_files(p, tree, tracked)
        for f in files:
            d = os.path.join(dest_dir, *f.split('/'))
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copy2(os.path.join(p.dir, *f.split('/')), d)
        if wants_themes:
            for f in themes:
                d = os.path.join(dest_dir, 'themes', *f.split('/'))
                os.makedirs(os.path.dirname(d), exist_ok=True)
                shutil.copy2(os.path.join(tree, 'themes', *f.split('/')), d)
        signed = ''
        if is_darwin:
            # the programs look next to the executable: one link there for each file and folder
            for name in sorted(os.listdir(dest_dir)):
                os.symlink('../Resources/' + name, os.path.join(exe_dir, name))
            write_bundle_info(app_dir, os.path.basename(exe), p.rel, version)
            signed = '  signed: ' + sign_bundle(app_dir, dest)
        print('%-24s %-22s %6.1f MB  %3d file(s)%s%s' % (
            p.rel, os.path.basename(exe), os.path.getsize(dest) / 1e6, len(files),
            '  + themes/' if wants_themes else '', signed))

    bundled = []
    if a.bundle_lib:
        if a.target_os != 'linux':
            raise SystemExit('pack-examples: --bundle-lib is for linux')
        patchelf = shutil.which('patchelf')
        if not patchelf:
            raise SystemExit('pack-examples: --bundle-lib needs patchelf')
        lib_dir = os.path.join(staging, 'lib')
        os.makedirs(lib_dir)
        for lib in a.bundle_lib:
            if not os.path.isfile(lib):
                raise SystemExit('pack-examples: no such library: ' + lib)
            # under the name given (the soname the programs ask for), as a plain file
            d = os.path.join(lib_dir, os.path.basename(lib))
            shutil.copyfile(os.path.realpath(lib), d)
            if strip:
                subprocess.run([strip, '--strip-unneeded', d], check=True)
            bundled.append(os.path.basename(lib))
            print('%-24s %-22s %6.1f MB' % ('lib', os.path.basename(lib), os.path.getsize(d) / 1e6))
        for dest in programs:
            up = os.path.relpath(lib_dir, os.path.dirname(dest)).replace(os.sep, '/')
            r = subprocess.run([patchelf, '--set-rpath', '$ORIGIN/' + up, dest], capture_output=True)
            if r.returncode != 0:
                sys.stderr.write(r.stderr.decode('utf-8', 'replace'))
                raise SystemExit('pack-examples: patchelf failed on %s' % dest)

    for lic in sorted(glob.glob(os.path.join(tree, 'COPYING*'))):
        shutil.copy2(lic, os.path.join(staging, os.path.basename(lic)))
    with open(os.path.join(staging, 'README.txt'), 'wb') as h:
        h.write(readme(version, platform, a.cpu, a.target_os, a.ws, readme_programs, bundled).encode('utf-8'))

    t0 = time.time()
    if is_windows:
        make_7z(sevenzip, staging_parent, root_name, archive)
    else:
        make_tar_xz(staging_parent, root_name, archive, programs)
    digest = sha256_of(archive)
    with open(archive + '.sha256', 'wb') as h:
        h.write(('%s  %s\n' % (digest, os.path.basename(archive))).encode('ascii'))

    tree_size = sum(os.lstat(os.path.join(d, f)).st_size for d, _, fs in os.walk(staging) for f in fs)
    print('')
    print('%d program(s): %.1f MB as built, %.1f MB stripped; packed tree %.1f MB' % (
        len(programs), size_built / 1e6, size_stripped / 1e6, tree_size / 1e6))
    if is_darwin and STRIP_FORMS:
        print('strip took: ' + ', '.join(sorted(STRIP_FORMS)))
    print('%s  %.1f MB  (%.0f s)' % (archive, os.path.getsize(archive) / 1e6, time.time() - t0))
    print('sha256 %s' % digest)
    if a.keep_staging:
        print('staging kept: %s' % staging)
    else:
        shutil.rmtree(staging_parent)
    if missing:
        print('packed with %d example(s) missing (--allow-missing): %s' %
              (len(missing), ', '.join(p.rel for p, _ in missing)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
