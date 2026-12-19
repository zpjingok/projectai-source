"""Single-process allowlist. Bootstrap uses only the interpreter and os."""
import os
import sys

join = os.path.join
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.dirname(os.path.dirname(ROOT))
META = 'work/evo_pkg13_ev37_master_archive_v1/evidence/'
EXTERNAL = (META+'full_trial_master_ledger.json',
            META+'exclusion_and_negative_heritage.json',
            'work/evo_p55_rc2p1_early_closure_v1/src/v43_spa_adapter.py')
FILES = ('contract/D1_2_1_CLOSE.md', 'contract/D1_2_1_ANTIGRAVITY.md',
         'SCOPE.json', 'commands.txt', 'verify.py', 'REPORT.md',
         'src/audit_hook.py', 'src/frozen.py', 'src/run_v43_rev1.py',
         'src/v43_spa_adapter_v2.py', 'src/fixtures.py', 'src/checks.py',
         'tests/test_v43.py', 'evidence/summary.json', 'evidence/audit.json',
         'evidence/checks.json')
MANIFEST = 'ARTIFACT_MANIFEST.json'
HOSTS = tuple(os.path.realpath(os.sep+s) for s in ('tmp', 'private/tmp'))


def inside(path, root):
    return path == root or path.startswith(root + os.sep)


class SandboxAuditGuard:
    def __init__(self, sandbox=ROOT, repo_root=BASE, local=False):
        self.box, self.repo = sandbox, repo_root
        self.allowed = {join(sandbox, f) for f in FILES+(MANIFEST,)}
        self.external = {join(repo_root, f) for f in EXTERNAL} if local else set()
        self.outputs = {join(sandbox, f) for f in FILES if f.startswith('evidence/')
                        or f == 'REPORT.md'} if local else set()
        self.libs = tuple(os.path.realpath(p) for p in sys.path
                          if p.startswith(sys.base_prefix) and 'site-packages' not in p)
        self.counts = {}

    def classify(self, path, write=False):
        if isinstance(path, int):
            return 'FD_BLOCKED'
        raw = os.fsdecode(path)
        p = os.path.abspath(raw)
        if '..' in raw.split(os.sep):
            return 'TRAVERSAL'
        if os.path.realpath(p) != p:
            return 'SYMLINK'
        if not write and p.endswith(".pyc") and inside(p,self.box):
            return "DENY_CACHE"
        if not write and p == os.sep + "dev/urandom":
            return "DENY_ENTROPY"
        if inside(p, self.box):
            if os.path.isfile(p) and os.stat(p).st_nlink != 1:
                return 'HARDLINK'
            if write:
                return 'ALLOW_OUTPUT' if p in self.outputs else 'WRITE_BLOCKED'
            return 'ALLOW_PACKAGE' if p in self.allowed else 'READ_BLOCKED'
        if not write and p in self.external:
            return 'ALLOW_SOURCE'
        if inside(p, self.repo):
            return 'WRITE_OUTSIDE_SANDBOX' if write else 'READ_BLOCKED'
        if any(inside(p, t) for t in HOSTS):
            return 'HOST_TMP_BLOCKED'
        if not write and p.endswith(('.py', '.pyc', '.so', '.pyd')) and any(
                inside(p, base) for base in self.libs) and 'site-packages' not in p:
            return 'ALLOW_STDLIB'
        return 'WRITE_OUTSIDE_SANDBOX' if write else 'READ_BLOCKED'

    def __call__(self, event, args):
        if event == 'open':
            path, mode, flags = args
            code = self.classify(path, bool(flags & (os.O_WRONLY | os.O_RDWR |
                                                       os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
        elif event in ('os.listdir', 'os.scandir'):
            if args[0] in (ROOT, join(ROOT,'src'), join(ROOT,'tests'),
                           join(ROOT,'contract'), join(ROOT,'evidence')):
                code = 'ALLOW_DIRECTORY'
            elif isinstance(args[0], str) and any(inside(args[0], b) for b in self.libs):
                code = 'ALLOW_STDLIB'
            else:
                code = 'READ_BLOCKED'
        elif event.startswith(('socket.', 'subprocess.', 'ctypes.', 'shutil.', 'os.')):
            code = 'PROCESS_OR_IO_BLOCKED'
        else:
            return
        self.counts[code] = self.counts.get(code, 0) + 1
        if not code.startswith('ALLOW'):
            raise PermissionError(code)


def install(local=False):
    if not sys.flags.isolated or not sys.dont_write_bytecode:
        raise RuntimeError('require -I -B')
    if os.path.realpath(ROOT) != ROOT:
        raise PermissionError('SYMLINK')
    guard = SandboxAuditGuard(local=local)
    sys.addaudithook(guard)
    return guard
