"""Interpreter audit boundary for the offline bundle and local adapters."""
import os
import sys


def inside(p, root):
    return root is not None and (p == root or p.startswith(root + os.sep))


HOSTS = ('/tmp', '/private/tmp')
ALLOW_STDLIB = (os.path.dirname(os.__file__),)


class SandboxAuditGuard:
    def __init__(self, box, local=False):
        self.box = os.path.abspath(box)
        self.repo = os.path.dirname(os.path.dirname(self.box)) if local else None
        self.read = set()
        self.dirs = set()
        self.runtime = []
        self.counts = {}
        self.rejected = []
        self.files = set()
        self.strict = False
        self.phase = 'bootstrap'
        self.no_read = set()
        if os.path.realpath(self.box) != self.box:
            raise ValueError("box alias")
        sys.addaudithook(self.audit)

    def count(self, code):
        key = self.phase + '/' + code
        self.counts[key] = self.counts.get(key, 0) + 1

    def deny(self, code, path):
        self.count('DENY/' + code)
        self.rejected.append([self.phase, code, str(path)])
        raise PermissionError(code)

    def check(self, path, write=False, listing=False):
        if not isinstance(path, (str, bytes, os.PathLike)):
            self.deny('FD', path)
        path = os.fsdecode(path)
        p = os.path.abspath(path)
        if '..' in path.split(os.sep):
            self.deny('TRAVERSAL', p)
        if inside(p, self.box):
            if p in self.no_read:
                self.deny('SEALED', p)
            if self.repo is None and (write or
                    self.strict and p not in (self.dirs if listing else self.read)):
                self.deny('BOX_POLICY', p)
            code = 'BOX'
        elif not write and any(inside(p, d) for d in ALLOW_STDLIB) and 'site-packages' not in p:
            code = 'ALLOW_STDLIB'
        elif any(inside(p, d) for d in HOSTS):
            self.deny('HOST_TMP_BLOCKED', p)
        elif self.repo and not write and p in (self.dirs if listing else self.read):
            code = 'SOURCE'
        elif self.repo and not write and any(inside(p, d) for d in self.runtime):
            code = 'RUNTIME'
        else:
            self.deny('UNLISTED', p)
        if code in ('BOX', 'SOURCE'):
            if os.path.realpath(p) != p or (os.path.isfile(p) and os.stat(p).st_nlink != 1):
                self.deny('ALIAS', p)
            self.files.add(p)
        self.count('ALLOW/' + code + ('/list' if listing else '/write' if write else '/read'))

    def audit(self, name, args):
        if name == 'open':
            self.check(args[0], bool(args[2] & (os.O_WRONLY | os.O_RDWR | os.O_APPEND |
                                              os.O_CREAT | os.O_TRUNC)))
        elif name in ('os.listdir', 'os.scandir'):
            self.check(args[0] if args[0] is not None else '.', listing=True)
        elif name.startswith(('subprocess.', 'socket.', 'os.exec', 'os.spawn', 'os.posix_spawn',
                              'os.fork', 'pty.', 'shutil.')) or name in (
                'os.system', 'os.chdir', 'os.link', 'os.symlink', 'os.rename', 'os.remove',
                'os.rmdir', 'os.mkdir', 'os.truncate', 'os.chmod', 'os.kill'):
            self.deny(name, '')
        elif name == 'ctypes.dlopen' and args[0]:
            self.check(args[0])

    def probes(self):
        old = self.phase
        self.phase = 'sentinel'
        for path, mode in [('/tmp/W20_NO', 'r'), ('/private/tmp/W20_NO', 'r'),
                           ('/W20_UNKNOWN', 'r'), ('/W20_UNKNOWN', 'w')]:
            try:
                open(path, mode)
            except PermissionError:
                continue
            raise AssertionError('read/write sentinel')
        for name, args in [('os.listdir', ('/W20_UNKNOWN',)), ('subprocess.Popen', ()),
                           ('socket.connect', ())]:
            try:
                sys.audit(name, *args)
            except PermissionError:
                continue
            raise AssertionError(name)
        self.phase = old
