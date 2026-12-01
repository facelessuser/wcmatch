"""Windows junctions are treated the same as symlinks."""
from wcmatch import glob, pathlib, util, wcmatch
import os
import sys
import pytest

if sys.platform == 'win32':
    import _winapi

windows_only = pytest.mark.skipif(sys.platform != 'win32', reason='Junctions only exist on Windows')

REAL = {'real/a.txt'}
LINKED = {'junction/b.txt', 'junction/nested/c.txt'}
EVERYTHING = REAL | LINKED

CASES = [
    ('**/*.txt', glob.GLOBSTAR, REAL),
    ('**/*.txt', glob.GLOBSTAR | glob.FOLLOW, EVERYTHING),
    ('**/*.txt', glob.GLOBSTARLONG, REAL),
    ('**/*.txt', glob.GLOBSTARLONG | glob.FOLLOW, REAL),
    ('***/*.txt', glob.GLOBSTARLONG, EVERYTHING),
    ('*.txt', glob.GLOBSTAR | glob.MATCHBASE, REAL),
    ('*.txt', glob.GLOBSTAR | glob.MATCHBASE | glob.FOLLOW, EVERYTHING),
    # Only a `globstar` avoids junctions.
    ('*/*.txt', 0, {'real/a.txt', 'junction/b.txt'}),
    ('junction/**/*.txt', glob.GLOBSTAR, LINKED)
]


def native(paths):
    """Use the system's path separator."""

    return {os.path.join(*path.split('/')) for path in paths}


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """
    Create a directory containing a real directory and a junction.

    Junctions only exist on Windows, so elsewhere a normal directory is reported as one. That only tests that junctions
    are checked for where symlinks are. The checks themselves are only tested on Windows.
    """

    root = tmp_path / 'root'
    (root / 'real').mkdir(parents=True)
    (root / 'real' / 'a.txt').touch()
    # A real junction points outside of the root.
    target = tmp_path / 'target' if sys.platform == 'win32' else root / 'junction'
    (target / 'nested').mkdir(parents=True)
    (target / 'b.txt').touch()
    (target / 'nested' / 'c.txt').touch()

    if sys.platform == 'win32':
        _winapi.CreateJunction(str(target), str(root / 'junction'))
    else:
        def isjunction(path):
            return os.path.basename(os.path.normpath(os.fsdecode(path))) == 'junction'

        monkeypatch.setattr(util, 'SUPPORT_JUNCTION', True)
        monkeypatch.setattr(util, 'isjunction', isjunction)
        monkeypatch.setattr(util, 'is_junction_entry', lambda entry: isjunction(entry.name))
        inode = os.lstat(target).st_ino
        monkeypatch.setattr(util, 'is_junction_status', lambda status: status.st_ino == inode)

    return root


@pytest.mark.parametrize('encode', [str, os.fsencode], ids=['str', 'bytes'])
@pytest.mark.parametrize('pattern,flags,expected', CASES)
def test_glob(tree, encode, pattern, flags, expected):
    """Only follow junctions when symlinks would be followed."""

    results = glob.glob(encode(pattern), flags=flags, root_dir=encode(str(tree)))
    assert sorted(results) == sorted(map(encode, native(expected)))


@pytest.mark.parametrize('encode', [str, os.fsencode], ids=['str', 'bytes'])
@pytest.mark.parametrize('pattern,flags,expected', CASES)
def test_globmatch(tree, encode, pattern, flags, expected):
    """Matching with `REALPATH` agrees with searching."""

    names = [encode(name) for name in sorted(native(EVERYTHING))]
    expect = [encode(name) for name in sorted(native(expected))]
    flags |= glob.REALPATH
    root = encode(str(tree))

    assert [n for n in names if glob.globmatch(n, encode(pattern), flags=flags, root_dir=root)] == expect
    assert glob.globfilter(names, encode(pattern), flags=flags, root_dir=root) == expect


def test_junction_is_matched(tree):
    """A `globstar` still matches a junction, it just doesn't go into it."""

    results = glob.glob('**', flags=glob.GLOBSTAR, root_dir=str(tree))
    assert sorted(results) == sorted(native({'junction', 'real', 'real/a.txt'}))
    for name in results:
        assert glob.globmatch(name, '**', flags=glob.GLOBSTAR | glob.REALPATH, root_dir=str(tree))


@pytest.mark.parametrize('flags,expected', [(0, REAL), (pathlib.FOLLOW, EVERYTHING)])
def test_pathlib(tree, flags, expected):
    """`pathlib` searches follow the same rules."""

    results = pathlib.Path(tree).glob('**/*.txt', flags=pathlib.GLOBSTAR | flags)
    assert sorted(p.relative_to(tree).as_posix() for p in results) == sorted(expected)


@pytest.mark.parametrize(
    'flags,expected',
    [
        (0, REAL),
        (wcmatch.HIDDEN, REAL),
        (wcmatch.SYMLINKS, EVERYTHING),
        (wcmatch.SYMLINKS | wcmatch.HIDDEN, EVERYTHING)
    ]
)
def test_wcmatch(tree, flags, expected):
    """`WcMatch` only crawls junctions when it would crawl symlinks."""

    results = wcmatch.WcMatch(str(tree), '*.txt', flags=wcmatch.RECURSIVE | flags).match()
    assert sorted(os.path.relpath(p, tree) for p in results) == sorted(native(expected))


def test_globmatch_looks_up_folders_once(tree, monkeypatch):
    """Matching learns whether a folder is a symlink or a junction from a single lookup."""

    looked_up = []
    lstat = os.lstat

    def counting_lstat(path, **kwargs):
        looked_up.append(os.path.basename(path))
        return lstat(path, **kwargs)

    def isjunction(path):
        raise AssertionError('Looked up a second time')

    monkeypatch.setattr(os, 'lstat', counting_lstat)
    monkeypatch.setattr(util, 'isjunction', isjunction)

    names = sorted(native(EVERYTHING))
    flags = glob.GLOBSTAR | glob.REALPATH
    assert glob.globfilter(names, '**/*.txt', flags=flags, root_dir=str(tree)) == sorted(native(REAL))
    assert looked_up.count('real') == 1
    assert looked_up.count('junction') == 1


@pytest.mark.parametrize('flags,expected', [(0, []), (wcmatch.HIDDEN, ['junction', 'real'])])
def test_wcmatch_junction_lookups(tree, monkeypatch, flags, expected):
    """`WcMatch` only looks for junctions separately if it didn't already look a folder up to see if it is hidden."""

    checked = []
    isjunction = util.isjunction

    def counting_isjunction(path):
        checked.append(os.path.basename(path))
        return isjunction(path)

    monkeypatch.setattr(util, 'isjunction', counting_isjunction)
    wcmatch.WcMatch(str(tree), '*.txt', flags=wcmatch.RECURSIVE | flags).match()
    assert sorted(checked) == expected


@windows_only
def test_checks(tree):
    """Identify real junctions."""

    junction = str(tree / 'junction')
    assert util.isjunction(junction)
    assert util.isjunction(os.fsencode(junction))
    assert util.is_link(junction)
    assert util.is_link(os.fsencode(junction))
    assert not util.is_link(str(tree / 'real'))
    assert not util.is_link(str(tree / 'missing'))
    assert not os.path.islink(junction)
    assert not util.isjunction(str(tree))
    assert not util.isjunction(str(tree / 'real'))
    assert not util.isjunction(str(tree / 'real' / 'a.txt'))
    assert not util.isjunction(str(tree / 'missing'))

    with os.scandir(tree) as scan:
        assert {entry.name: util.is_junction_entry(entry) for entry in scan} == {'junction': True, 'real': False}


@windows_only
def test_symlink_is_not_junction(tree):
    """A symlink is not a junction."""

    link = tree / 'link'
    try:
        link.symlink_to(tree / 'real', target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('Symlinks are unavailable')

    assert util.is_link(str(link))
    assert not util.isjunction(str(link))
    with os.scandir(tree) as scan:
        assert not any(util.is_junction_entry(entry) for entry in scan if entry.name == 'link')
