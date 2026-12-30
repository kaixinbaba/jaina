import re
import sys
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch


class NoAuthError(Exception):
    pass


class NoNodeError(Exception):
    pass


def load_jaina():
    kazoo = ModuleType('kazoo')
    kazoo.exceptions = ModuleType('kazoo.exceptions')
    kazoo.exceptions.NoAuthError = NoAuthError
    kazoo.exceptions.NoNodeError = NoNodeError
    log = ModuleType('log')
    # Jaina imports cmd as a top-level package; pdb may have loaded stdlib cmd.
    with patch.dict(sys.modules, {'kazoo': kazoo, 'kazoo.exceptions': kazoo.exceptions, 'log': log}):
        for name in list(sys.modules):
            if name.partition('.')[0] in ('cmd', 'view', 'util'):
                del sys.modules[name]
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'jaina'))
        try:
            from cmd.ls_ import LsCommand
            from view.tree_ import TreeViewHandler
            return LsCommand, TreeViewHandler, log
        finally:
            sys.path.pop(0)


LsCommand, TreeViewHandler, log = load_jaina()
MTIME = 1600000000000
MIXED = {'/': ['ok1', 'locked', 'ok2'], '/ok1': [], '/locked': None, '/ok2': []}


def render(nodes, *flags):
    def get_children(path, watch, with_stat):
        children = nodes[path]
        if children is None:
            raise NoAuthError()
        if not with_stat:
            return children
        v, c, a = (12, 3, 456) if children else (7, 89, 0)
        return children, SimpleNamespace(version=v, cversion=c, aversion=a,
                                         mtime=MTIME, numChildren=len(children))

    output = []
    log.log = output.append
    cli = SimpleNamespace(chroot='/', client=SimpleNamespace(get_children=get_children))
    command = LsCommand('ls')
    opt, arg = command.parse_tokens(['ls', *flags])
    model = command.process(opt, arg, cli)
    TreeViewHandler('tree').handle(model)
    return output[0]


def visible(text):
    # log.log receives Rich markup before the console renders it.
    text = re.sub(r'\x1b\[[0-9;]*m', '', text)
    return re.sub(r'\[/?(?:green|blue|purple|white)\]', '', text).replace(r'\[', '[')


def test_mixed_siblings_align_with_stats():
    _, ok1, locked, ok2 = visible(render(MIXED, '-s', '-R')).splitlines()
    stamp = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(MTIME / 1000))
    prefix = f'v:7  c:89 a:0    {stamp} [0] '
    assert ok1 == prefix + '|--ok1'
    assert ok2 == prefix + '|--ok2'
    assert locked.index('|--') == ok1.index('|--') == ok2.index('|--') == len(prefix)
    assert locked == 'v:-  c:-  a:-    ---------- --:--:-- [-] |--locked'
    assert visible(render({'/': None}, '-s')) == 'v:- c:- a:-  ---------- --:--:-- [-] /'


def test_plain_recursive_listing_has_no_stat_prefix():
    assert render(MIXED, '-R') == '/\n|--ok1\n|--locked\n|--ok2'


def test_readable_listing_keeps_original_format():
    nodes = {'/': ['ok'], '/ok': []}
    stamp = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(MTIME / 1000))
    assert visible(render(nodes, '-s')) == f'v:12 c:3 a:456  {stamp} [1] /\n|--ok'
    assert visible(render(nodes, '-s', '-R')) == (
        f'v:12 c:3  a:456  {stamp} [1] /\n'
        f'v:7  c:89 a:0    {stamp} [0] |--ok')


def test_nested_siblings_keep_level_and_child_count_width():
    children = [str(i) for i in range(10)]
    nodes = {'/': ['parent'], '/parent': ['locked', 'ok'],
             '/parent/locked': None, '/parent/ok': children}
    nodes.update({'/parent/ok/' + name: [] for name in children})
    _, parent, locked, ok, *leaves = visible(render(nodes, '-s', '-R')).splitlines()
    assert len(leaves) == 10
    assert locked.index('|--') == ok.index('|--') == parent.index('|--') + 6
    assert locked.endswith('[- ] ' + '   ' * 2 + '|--locked')
    assert ok.endswith('[10] ' + '   ' * 2 + '|--ok')
