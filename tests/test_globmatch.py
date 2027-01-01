# -*- coding: utf-8 -*-
"""Tests for `globmatch`."""
import unittest
import pytest
import copy
import itertools
import re
import os
import random
import sys
import time
import wcmatch.glob as glob
import wcmatch._wcparse as _wcparse
import wcmatch._wcmatch as _wcmatch
import wcmatch.util as util
import shutil
import pathlib


@pytest.mark.parametrize('root_kind', ['missing', 'file', 'directory'])
@pytest.mark.parametrize('filename', ['.', '..', '../target.txt'])
@pytest.mark.parametrize('as_bytes', [False, True])
def test_realpath_invalid_root(tmp_path, root_kind, filename, as_bytes):
    """Relative real-path matches require a directory root before resolving dot components."""

    (tmp_path / 'target.txt').touch()
    root = tmp_path / 'root'
    if root_kind == 'directory':
        root.mkdir()
    elif root_kind == 'file':
        root.touch()
    root = os.fsencode(root) if as_bytes else str(root)
    filename = filename.encode('ascii') if as_bytes else filename
    expected = root_kind == 'directory'

    assert bool(glob.glob(filename, root_dir=root)) == expected
    assert glob.globmatch(filename, filename, root_dir=root, flags=glob.REALPATH) == expected
    assert glob.globfilter([filename], filename, root_dir=root, flags=glob.REALPATH) == (
        [filename] if expected else []
    )
    matcher = glob.compile(filename, flags=glob.REALPATH)
    assert matcher.match(filename, root_dir=root) == expected
    assert matcher.filter([filename], root_dir=root) == ([filename] if expected else [])


@pytest.mark.parametrize('root_kind', ['missing', 'file'])
@pytest.mark.parametrize('as_bytes', [False, True])
def test_realpath_absolute_path_ignores_invalid_root(tmp_path, root_kind, as_bytes):
    """An absolute filename does not depend on the supplied root directory."""

    target = tmp_path / 'target.txt'
    target.touch()
    root = tmp_path / 'root'
    if root_kind == 'file':
        root.touch()
    root = os.fsencode(root) if as_bytes else str(root)
    filename = os.fsencode(target) if as_bytes else str(target)
    assert glob.globmatch(filename, glob.escape(filename), root_dir=root, flags=glob.REALPATH)


@pytest.mark.parametrize('as_bytes', [False, True])
def test_realpath_empty_root(tmp_path, monkeypatch, as_bytes):
    """An empty root continues to mean the current directory."""

    (tmp_path / 'target.txt').touch()
    monkeypatch.chdir(tmp_path)
    filename = b'target.txt' if as_bytes else 'target.txt'
    root = b'' if as_bytes else ''
    assert glob.globmatch(filename, filename, root_dir=root, flags=glob.REALPATH)


@pytest.mark.skipif(not glob.SUPPORT_DIR_FD, reason='Requires directory descriptor support')
@pytest.mark.parametrize('root_kind', ['missing', 'file', 'directory'])
def test_realpath_root_relative_to_dir_fd(tmp_path, root_kind):
    """Resolve the root relative to the descriptor, not the working directory."""

    root = tmp_path / 'root'
    if root_kind == 'directory':
        root.mkdir()
    elif root_kind == 'file':
        root.touch()
    dir_fd = os.open(tmp_path, os.O_RDONLY)
    try:
        assert glob.globmatch(
            '..', '..', root_dir='root', dir_fd=dir_fd, flags=glob.REALPATH
        ) == (root_kind == 'directory')
    finally:
        os.close(dir_fd)


def test_match_without_filesystem_state(monkeypatch):
    """Plain matching and filtering do not need a filesystem matcher per filename."""

    original = _wcmatch._Match
    calls = []

    def count_matches(*args, **kwargs):
        calls.append(args[0])
        return original(*args, **kwargs)

    monkeypatch.setattr(_wcmatch, '_Match', count_matches)

    matcher = glob.compile('*.txt', exclude='skip*')
    names = [pathlib.Path('keep.txt'), pathlib.Path('skip.txt'), pathlib.Path('other.py')]
    assert matcher.match(names[0])
    assert not matcher.match(names[1])
    matches = matcher.filter(iter(names))
    assert matches == [names[0]]
    assert matches[0] is names[0]
    assert not calls


def test_realpath_filter_checks_root_once(tmp_path, monkeypatch):
    """The root is the same for every file name, so filtering should only validate it once."""

    for name in ('a.txt', 'b.txt', 'c.txt'):
        (tmp_path / name).touch()

    calls = []
    original = _wcmatch.root_is_dir

    def counting_root_is_dir(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(_wcmatch, 'root_is_dir', counting_root_is_dir)

    names = ['a.txt', 'b.txt', 'c.txt', 'missing.txt']
    assert glob.globfilter(names, '*.txt', root_dir=str(tmp_path), flags=glob.REALPATH) == names[:3]
    assert len(calls) == 1

    # A single match still validates the root itself.
    del calls[:]
    assert glob.globmatch('a.txt', '*.txt', root_dir=str(tmp_path), flags=glob.REALPATH)
    assert len(calls) == 1


# Below is general helper stuff that Python uses in `unittests`.  As these
# not meant for users, and could change without notice, include them
# ourselves so we aren't surprised later.
TESTFN = '@test'

# Disambiguate `TESTFN` for parallel testing, while letting it remain a valid
# module name.
TESTFN = "{}_{}_tmp".format(TESTFN, os.getpid())


def create_empty_file(filename):
    """Create an empty file. If the file already exists, truncate it."""

    fd = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    os.close(fd)


_can_symlink = None


def can_symlink():
    """Check if we can symlink."""

    global _can_symlink
    if _can_symlink is not None:
        return _can_symlink
    symlink_path = TESTFN + "can_symlink"
    try:
        os.symlink(TESTFN, symlink_path)
        can = True
    except (OSError, NotImplementedError, AttributeError):
        can = False
    else:
        os.remove(symlink_path)
    _can_symlink = can
    return can


def skip_unless_symlink(test):
    """Skip decorator for tests that require functional symlink."""

    ok = can_symlink()
    msg = "Requires functional symlink implementation"
    return test if ok else unittest.skip(msg)(test)


@pytest.mark.parametrize(
    'pattern, extra_flags',
    [
        ('**/?(a)', glob.GLOBSTAR),
        ('**/*(a)', glob.GLOBSTAR),
        ('dir/**/?(a)', glob.GLOBSTAR),
        ('**/**/?(a)', glob.GLOBSTAR),
        ('**/***/?(a)', glob.GLOBSTARLONG),
        ('***/**/?(a)', glob.GLOBSTARLONG),
        ('?(a)', glob.MATCHBASE),
        ('*(a)', glob.MATCHBASE),
    ]
)
@pytest.mark.parametrize('windows', [False, True])
@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('capture', [False, True])
def test_nonterminal_globstar_optional_filename(pattern, extra_flags, windows, as_bytes, capture):
    """A globstar before an optional group cannot consume an unrelated final filename."""

    flags = extra_flags | glob.EXTMATCH | (glob.FORCEWIN if windows else glob.FORCEUNIX)
    if capture:
        flags |= glob.CAPTURE
    prefix = 'dir/' if pattern.startswith('dir/') else ''
    matches = [prefix + name for name in ['a', 'sub/a', 'sub/deep/a']]
    misses = [prefix + name for name in ['b', 'sub/b', 'sub/deep/b']]
    if windows:
        matches = [name.replace('/', '\\') for name in matches]
        misses = [name.replace('/', '\\') for name in misses]
    if as_bytes:
        pattern = pattern.encode()
        matches = [name.encode() for name in matches]
        misses = [name.encode() for name in misses]

    matcher = glob.compile(pattern, flags=flags)
    positive, negative = glob.translate(pattern, flags=flags)
    assert not negative
    translated = re.compile(positive[0])
    for name in matches:
        assert matcher.match(name)
        assert translated.fullmatch(name) is not None
    for name in misses:
        assert not matcher.match(name)
        assert translated.fullmatch(name) is None
    assert glob.globfilter(matches + misses, pattern, flags=flags) == matches


@pytest.mark.parametrize('pattern', ['**/?(a)', '**/*(a)'])
@pytest.mark.parametrize('as_bytes', [False, True])
def test_nonterminal_globstar_optional_filename_realpath(tmp_path, pattern, as_bytes):
    """Real-path filtering agrees with globbing when the final group is optional."""

    (tmp_path / 'sub').mkdir()
    filenames = ['a', 'b', os.path.join('sub', 'a'), os.path.join('sub', 'b')]
    for name in filenames:
        (tmp_path / name).touch()
    root = str(tmp_path)
    expected = [filenames[0], filenames[2]]
    if as_bytes:
        pattern, root = os.fsencode(pattern), os.fsencode(root)
        filenames = [os.fsencode(name) for name in filenames]
        expected = [os.fsencode(name) for name in expected]

    flags = glob.GLOBSTAR | glob.EXTMATCH
    assert sorted(glob.glob(pattern, root_dir=root, flags=flags)) == sorted(expected)
    assert glob.globfilter(filenames, pattern, root_dir=root, flags=flags | glob.REALPATH) == expected


@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('pattern', ['**', 'd/**'])
def test_globstar_symlink_file_at_end(tmp_path, as_bytes, pattern):
    """A symlinked file at the end of the path should be matched by `**`, just like the walker and Bash."""

    (tmp_path / 'd').mkdir()
    target = tmp_path / 'd' / 'target.txt'
    target.write_text('')
    link = tmp_path / 'd' / 'link.txt'
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip('Symlinks are unavailable')

    filename = 'd/link.txt'
    root = str(tmp_path)
    if as_bytes:
        pattern = os.fsencode(pattern)
        filename = os.fsencode(filename)
        root = os.fsencode(root)

    flags = glob.GLOBSTAR | glob.REALPATH
    assert os.path.normpath(filename) in glob.glob(pattern, root_dir=root, flags=glob.GLOBSTAR)
    assert glob.globmatch(filename, pattern, root_dir=root, flags=flags)
    assert glob.globmatch(filename, pattern, root_dir=root, flags=flags | glob.FOLLOW)
    # A path that traverses a symlinked directory is still not matched.
    link_dir = tmp_path / 'd' / 'linkdir'
    real_dir = tmp_path / 'd' / 'realdir'
    real_dir.mkdir()
    try:
        link_dir.symlink_to(real_dir, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('Directory symlinks are unavailable')
    inner = 'd/linkdir/inner.txt'
    if as_bytes:
        inner = os.fsencode(inner)
        inner_pattern = os.fsencode('**')
    else:
        inner_pattern = '**'
    assert not glob.globmatch(inner, inner_pattern, root_dir=root, flags=flags)


@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize(
    'pattern',
    ['**/*/**/*.css', '**/??????/**/*.css', '**/[l]*/**/*.css', '**/@(linked)/**/*.css']
)
def test_symlink_matched_by_non_globstar(tmp_path, as_bytes, pattern):
    """A symlink can be matched by a non-globstar component even if the regular expression prefers a globstar."""

    real = tmp_path / 'assets' / 'real'
    real.mkdir(parents=True)
    (real / 'app.css').write_text('')
    try:
        (tmp_path / 'assets' / 'linked').symlink_to(real, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('Directory symlinks are unavailable')

    filename = 'assets/linked/app.css'
    root = str(tmp_path)
    if as_bytes:
        pattern = os.fsencode(pattern)
        filename = os.fsencode(filename)
        root = os.fsencode(root)

    flags = glob.GLOBSTAR | glob.EXTGLOB
    # `glob` returns the path as the first `**` consumes `assets`, and a single directory matches the symlink.
    assert os.path.normpath(filename) in glob.glob(pattern, root_dir=root, flags=flags)
    assert glob.globmatch(filename, pattern, root_dir=root, flags=flags | glob.REALPATH)
    assert glob.globfilter([filename], pattern, root_dir=root, flags=flags | glob.REALPATH) == [filename]
    assert glob.globmatch(filename, pattern, root_dir=root, flags=flags | glob.REALPATH | glob.FOLLOW)


@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize(
    'pattern',
    ['**/src/**/test/**/*.css', '**/src/**/te?t/**/*.css', '**/@(src)/**/test/**/*.css']
)
def test_symlink_matched_by_literal_after_globstar(tmp_path, as_bytes, pattern):
    """
    A symlink can be matched by the text between `globstar`s, even if an earlier match leaves it to a `globstar`.

    The first `src` is not the one to use, as the `globstar` after it may not consume the symlink named `src`.
    """

    real = tmp_path / 'src' / 'real' / 'test'
    real.mkdir(parents=True)
    (real / 'app.css').write_text('')
    try:
        (tmp_path / 'src' / 'src').symlink_to(tmp_path / 'src' / 'real', target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('Directory symlinks are unavailable')

    filename = 'src/src/test/app.css'
    root = str(tmp_path)
    if as_bytes:
        pattern = os.fsencode(pattern)
        filename = os.fsencode(filename)
        root = os.fsencode(root)

    flags = glob.GLOBSTAR | glob.EXTGLOB
    assert os.path.normpath(filename) in glob.glob(pattern, root_dir=root, flags=flags)
    assert glob.globmatch(filename, pattern, root_dir=root, flags=flags | glob.REALPATH)
    assert glob.globfilter([filename], pattern, root_dir=root, flags=flags | glob.REALPATH) == [filename]


@pytest.mark.parametrize('as_bytes', [False, True])
def test_symlink_not_matched_when_globstar_must_traverse(tmp_path, as_bytes):
    """Trying other ways to split the path must not match a symlink that only a globstar could consume."""

    real = tmp_path / 'assets' / 'real'
    real.mkdir(parents=True)
    (real / 'app.css').write_text('')
    try:
        (tmp_path / 'assets' / 'linked').symlink_to(real, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('Directory symlinks are unavailable')

    # Nothing but a globstar can consume `linked` in these patterns, so `glob` does not return the path.
    patterns = ['**/*.css', 'assets/**/*.css', 'assets/**', '**/real/*.css', '*/**/*.css/']
    filename = 'assets/linked/app.css'
    root = str(tmp_path)
    if as_bytes:
        patterns = [os.fsencode(p) for p in patterns]
        filename = os.fsencode(filename)
        root = os.fsencode(root)

    flags = glob.GLOBSTAR
    for pattern in patterns:
        if os.path.normpath(filename) in glob.glob(pattern, root_dir=root, flags=flags):
            continue
        assert not glob.globmatch(filename, pattern, root_dir=root, flags=flags | glob.REALPATH)
        assert glob.globmatch(filename, pattern, root_dir=root, flags=flags | glob.REALPATH | glob.FOLLOW) == (
            os.path.normpath(filename) in glob.glob(pattern, root_dir=root, flags=flags | glob.FOLLOW)
        )


def test_symlinks_consistent_between_glob_and_globmatch(tmp_path):
    """`glob` and `globmatch` with `REALPATH` should agree on every path under symlinked directories."""

    for d in ('a/real/sub', 'a/other'):
        (tmp_path / d).mkdir(parents=True)
    for f in ('a/real/app.css', 'a/real/sub/x.css', 'a/other/y.css'):
        (tmp_path / f).write_text('')
    try:
        (tmp_path / 'a' / 'linked').symlink_to('real', target_is_directory=True)
        # A relative target must use the OS separator, or Windows cannot resolve it
        (tmp_path / 'a' / 'real' / 'sub' / 'back').symlink_to(
            os.path.join('..', '..', 'other'), target_is_directory=True
        )
        (tmp_path / 'top').symlink_to('a', target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('Directory symlinks are unavailable')

    root = str(tmp_path)
    paths = sorted(
        os.path.relpath(os.path.join(base, name), root)
        for base, dirs, files in os.walk(root, followlinks=True)
        for name in dirs + files
    )
    patterns = [
        '**/*/**', '**/*/**/*.css', '**/*/*/**', '*/**/*/**', '?/**/*/**/*.css', 'a/**/*/**', '**/[lt]*/**',
        '**/*/**/back', '**/**/*/**', 'a/**/*/**/*.css'
    ]
    for flags in (glob.GLOBSTAR, glob.GLOBSTAR | glob.FOLLOW, glob.GLOBSTAR | glob.GLOBSTARLONG | glob.FOLLOW):
        for pattern in patterns:
            expected = {os.path.normpath(p) for p in glob.glob(pattern, root_dir=root, flags=flags)}
            matched = {
                p for p in paths if glob.globmatch(p, pattern, root_dir=root, flags=flags | glob.REALPATH)
            }
            assert matched == expected, (pattern, flags)


EMPTY_COMPONENT_CASES = [
    # A group that can match nothing cannot match an empty path component, as a star does not
    ('src/*', 'src/', False),
    ('src/!(a)', 'src/', False),
    ('src/*(a)', 'src/', False),
    ('src/?(a)', 'src/', False),
    ('src/@(a|)', 'src/', False),
    ('src/@(|a)', 'src/', False),
    ('src/*(a|b)', 'src/', False),
    ('src/+(?(a))', 'src/', False),
    ('src/@(?(a))', 'src/', False),
    ('src/?(a)?(b)', 'src/', False),
    ('src/*(*)', 'src/', False),
    ('src/?(*)', 'src/', False),
    ('src/*(a)', 'src', False),
    ('src/*(a)', 'src/a', True),
    ('src/*(a)', 'src/aa', True),
    ('src/*(a)', 'src/b', False),
    ('src/?(a)b', 'src/b', True),
    ('src/?(a)b', 'src/', False),
    ('src/a?(b)', 'src/a', True),
    ('src/*(a)/x', 'src//x', False),
    ('src/*(a)/x', 'src/x', False),
    ('src/*(a)/x', 'src/a/x', True),
    ('src/*(a)/x', 'src/aa/x', True),
    ('a/?(b)/x', 'a//x', False),
    ('a/?(b)/x', 'a/b/x', True),
    ('a/@(b|)/x', 'a//x', False),
    ('*(a)/x', '/x', False),
    ('*(a)/x', 'a/x', True),
    ('?(a)/x', '/x', False),
    ('?(a)/x', 'x', False),
    ('*(a)', '/', False),
    ('**/*(a)', 'ab/', False),
    ('**/*(a)', 'a/', True),
    ('**/*(a)', 'x/y/a', True),
    ('**/*(a)', 'x/y/', False),
    ('**/?(a)/x', 'q//x', False),
    ('**/?(a)/x', 'q/a/x', True),
    ('*/*(a)', 'src/', False),
    ('*/*(a)', 'src/a', True),
    ('src/@(!(a))', 'src/', False),
    ('src/+(!(a)|b)', 'src/', False),
    ('src/@(!(a))/x', 'src//x', False),
    ('src/@(!(a))', 'src/b', True),
    # An empty path can still match a group that can match nothing, as it can for Bash
    ('@(!(a))', '', True),
    ('*(a|b|c)', '', True),
    ('*(a)', '', True),
    ('?(a)', '', True),
    ('@(a|)', '', True),
    ('+(a)', '', False),
    ('?(a)b', '', False)
]


@pytest.mark.parametrize(('pattern', 'path', 'expected'), EMPTY_COMPONENT_CASES)
@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('forcewin', [False, True])
@pytest.mark.parametrize('dotmatch', [False, True])
def test_group_that_can_match_nothing_empty_component(pattern, path, expected, as_bytes, forcewin, dotmatch):
    """A group that can match nothing does not match an empty path component, but an empty path can match it."""

    flags = glob.EXTGLOB | glob.GLOBSTAR | (glob.FORCEWIN if forcewin else glob.FORCEUNIX)
    if dotmatch:
        flags |= glob.DOTMATCH
    if forcewin:
        path = path.replace('/', '\\')
    if as_bytes:
        pattern, path = pattern.encode(), path.encode()

    assert glob.globmatch(path, pattern, flags=flags) is expected


@pytest.mark.parametrize(('pattern', 'path', 'expected'), EMPTY_COMPONENT_CASES)
def test_group_that_can_match_nothing_empty_component_translate(pattern, path, expected):
    """Translated patterns agree, including when the groups are captured."""

    flags = glob.EXTGLOB | glob.GLOBSTAR | glob.FORCEUNIX
    for extra in (0, glob.CAPTURE):
        regex = glob.translate(pattern, flags=flags | extra)[0][0]
        assert bool(re.fullmatch(regex, path)) is expected, (pattern, path, extra)


# What Bash matches against an empty path: only a pattern that is a single path component that can match nothing
EMPTY_PATH_CASES = [
    ('*', True),
    ('**', True),
    ('***', True),
    ('*****', True),
    ('', True),
    ('*(a)', True),
    ('?(a)', True),
    ('@(a|)', True),
    ('@(|a)', True),
    ('!(a)', True),
    ('!(*)', False),
    ('*(a|b)', True),
    ('?(a)?(b)', True),
    ('*(*)', True),
    ('?(*)', True),
    ('+(?(a))', True),
    ('@(?(a))', True),
    ('*?(a)', True),
    ('*(a)*', True),
    ('!(a*)', True),
    ('!(?*)', True),
    ('!(*a)', True),
    ('!(*|a)', False),
    ('!(+(a))', True),
    ('!(*(a))', False),
    ('!(?(a))', False),
    ('@(*)', True),
    ('+(*)', True),
    ('@(a|*)', True),
    ('+(a|*)', True),
    ('@(*|a)', True),
    ('@(@(*))', True),
    ('@(*)*', True),
    ('!(*)*', False),
    ('!(a)*', True),
    ('?', False),
    ('+(a)', False),
    ('@(a)', False),
    ('*.py', False),
    ('a*', False),
    ('*a', False),
    ('?(a)b', False),
    ('[ab]', False),
    ('*[ab]', False),
    ('[!a]*', False),
    ('.*', False),
    ('*.', False),
    ('*(.)', True),
    # Inverse groups inside other groups
    ('@(!(a))', True),
    ('@(!(a)|b)', True),
    ('+(!(a))', True),
    ('@(@(!(a)))', True),
    ('@(!(a)!(b))', True),
    ('@(!(a*))', True),
    ('@(!(*))', False),
    ('@(!(a|))', False),
    ('!(+(!(a)))', False),
    ('!(@(!(a)))', False),
    ('!(!(!()|))', True),
    ('!(!(!(!()|)))', False),
    ('!(!(!()|)|!(!()|))', True),
]

EMPTY_PATH_PATHNAME_CASES = [
    ('**/*', False),
    ('**/*(a)', False),
    ('**/!(a)', False),
    ('*/x', False),
    ('x/*', False),
    ('src/*(a)', False),
    ('*/*', False),
    ('*(a)/*(a)', False),
    ('!(a)/x', False),
    ('@(*)/x', False),
    ('/*', False),
    ('*/', False),
    ('**/', False),
    ('**/x', False),
    ('*/**', False),
    ('**/@(!(a))', False),
    ('x/@(!(a))', False),
    ('@(!(a))/x', False),
    ('@(!(a))/@(!(a))', False),
]


@pytest.mark.parametrize(('pattern', 'expected'), EMPTY_PATH_CASES + EMPTY_PATH_PATHNAME_CASES)
@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('dotmatch', [False, True])
def test_empty_path(pattern, expected, as_bytes, dotmatch):
    """An empty path matches a pattern the way it does for Bash, which is not true of a path component after a `/`."""

    flags = glob.EXTGLOB | glob.GLOBSTAR | glob.FORCEUNIX
    if dotmatch:
        flags |= glob.DOTMATCH
    path = ''
    if as_bytes:
        pattern, path = pattern.encode(), path.encode()

    assert glob.globmatch(path, pattern, flags=flags) is expected


@pytest.mark.parametrize(('pattern', 'expected'), EMPTY_PATH_CASES)
def test_empty_path_matchbase(pattern, expected):
    """With `MATCHBASE`, an implied `globstar` is before the pattern, so few patterns match an empty path."""

    flags = glob.EXTGLOB | glob.GLOBSTAR | glob.FORCEUNIX | glob.MATCHBASE
    assert glob.globmatch('', pattern, flags=flags) is (expected and pattern in ('', '**'))


@pytest.mark.parametrize(('pattern', 'expected'), EMPTY_PATH_CASES)
def test_empty_path_translate(pattern, expected):
    """Translated patterns agree about an empty path, including when the groups are captured."""

    flags = glob.EXTGLOB | glob.GLOBSTAR | glob.FORCEUNIX
    for extra in (0, glob.CAPTURE):
        regex = glob.translate(pattern, flags=flags | extra)[0][0]
        assert bool(re.fullmatch(regex, '')) is expected, (pattern, extra)


def test_empty_component_consistent_between_glob_and_globmatch(tmp_path):
    """`glob` and `globmatch` with `REALPATH` agree when a group that can match nothing ends a pattern."""

    for d in ('src/a', 'src/b', 'src/aa/x', 'ab/a/ab', 'a/a', '.h/a'):
        (tmp_path / d).mkdir(parents=True)
    for f in ('src/a/x', 'src/aa/x/y', 'ab/a/ab/z', 'x', 'a/x', 'src/.hid'):
        (tmp_path / f).write_text('')

    root = str(tmp_path)
    paths = sorted(
        os.path.relpath(os.path.join(base, name), root)
        for base, dirs, files in os.walk(root)
        for name in dirs + files
    )
    patterns = [
        '**/*(a)', '**/?(a)', '**/@(a|)', '*/*(a)', 'src/*(a)', 'src/?(a)', 'src/@(a|)', '*/?(a)b', '**/*(a|b)',
        'src/*(a)/x', '?(src)/*(a)', '**/*(a)/x', '*(a)/**/x', '**/+(?(a))', '@(src|ab)/*(a)', '**/*(*)'
    ]
    for flags in (glob.GLOBSTAR | glob.EXTGLOB, glob.GLOBSTAR | glob.EXTGLOB | glob.DOTMATCH):
        for pattern in patterns:
            expected = {os.path.normpath(p) for p in glob.glob(pattern, root_dir=root, flags=flags)}
            matched = {
                p for p in paths if glob.globmatch(p, pattern, root_dir=root, flags=flags | glob.REALPATH)
            }
            assert matched == expected, (pattern, flags)


def test_symlinks_consistent_between_glob_and_globmatch_literals(tmp_path):
    """
    `glob` and `globmatch` with `REALPATH` agree with literals, that are also symlinks, between `globstar`s.

    `glob` finds every way a pattern can match, while a regular expression takes the first way, so this has to match
    again when a symlink is in the way, without the atomic groups that keep `globstar`s from matching in many ways.
    """

    for d in ('src/real/test/dist', 'src/other/test', 'src/real/src/test'):
        (tmp_path / d).mkdir(parents=True)
    for f in ('src/real/test/app.css', 'src/real/test/dist/x.css', 'src/other/test/y.css', 'src/real/src/test/z.css'):
        (tmp_path / f).write_text('')
    try:
        (tmp_path / 'src' / 'src').symlink_to('real', target_is_directory=True)
        # A relative target must use the OS separator, or Windows cannot resolve it
        (tmp_path / 'src' / 'real' / 'test' / 'test').symlink_to(
            os.path.join('..', '..', 'other', 'test'), target_is_directory=True
        )
        (tmp_path / 'src' / 'real' / 'dist').symlink_to(os.path.join('test', 'dist'), target_is_directory=True)
        (tmp_path / 'top').symlink_to('src', target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('Directory symlinks are unavailable')

    root = str(tmp_path)
    paths = sorted(
        os.path.relpath(os.path.join(base, name), root)
        for base, dirs, files in os.walk(root, followlinks=True)
        for name in dirs + files
    )
    patterns = [
        '**/src/**/test/**/*.css', '**/src/**/test/**', '**/src/**/test/**/dist/**/*.css', 'top/**/src/**/*.css',
        '**/test/**/test/**/*.css', '**/src/**/src/**/test/**/*.css', '**/s?c/**/t[e]st/**', '**/src/**/dist/**/*.css',
        '**/src/**/dist/**/', '**/*/**/test/**/*.css', '**/src/*/test/**/*.css', '**/*/**/*/**/*.css',
        '**/s*c/**/te*t/**', '**/@(src|a)/**/@(test|dist)/**/*.css', '**/!(real)/**/test/**/*.css',
        '**/@(src|.h)/**/test/**'
    ]
    for flags in (glob.GLOBSTAR, glob.GLOBSTAR | glob.FOLLOW, glob.GLOBSTAR | glob.GLOBSTARLONG | glob.FOLLOW):
        for pattern in patterns:
            expected = {os.path.normpath(p) for p in glob.glob(pattern, root_dir=root, flags=flags)}
            matched = {
                p for p in paths if glob.globmatch(p, pattern, root_dir=root, flags=flags | glob.REALPATH)
            }
            assert matched == expected, (pattern, flags)


def test_realpath_atomic_globstars_removed_when_forbidding_symlinks():
    """The first match for a path uses atomic `globstar`s, but matching around a symlink does not."""

    regex = _wcparse.compile(
        ['**/src/**/test/**/*.css'], glob._flag_transform(glob.GLOBSTAR | glob.REALPATH), 1000
    )._include[0]
    assert regex.pattern.count('(?>') == 2
    assert regex.pattern.count(_wcmatch.GSTAR_MARK) == 3

    forbidden = _wcmatch._forbid_globstar_links(regex, ('src/',))
    assert '(?>' not in forbidden.pattern
    assert _wcmatch.GSTAR_MARK not in forbidden.pattern
    assert forbidden.pattern.count(r'(?<!\Asrc/)') == 3


@pytest.mark.parametrize('pattern', ['**', '***'])
@pytest.mark.parametrize(
    'filename,dot,expected',
    [
        ('a', False, True),
        ('a/b/c', False, True),
        ('.a', False, False),
        ('.a/b', False, False),
        ('a/.b', False, False),
        ('a/b/.c', False, False),
        ('a/.b/c', False, False),
        ('a/b/.c/d', False, False),
        ('.a', True, True),
        ('a/.b', True, True),
        ('a/.b/c', True, True),
    ]
)
def test_matchbase_globstar_dot_files(pattern, filename, dot, expected):
    """`MATCHBASE` must not let a pattern that is just a globstar match dot files, just like `glob` would not."""

    flags = glob.MATCHBASE | glob.GLOBSTARLONG
    if dot:
        flags |= glob.DOTGLOB
    # The implicit globstar of `MATCHBASE` and the one in the pattern are one and the same
    assert glob.globmatch(filename, pattern, flags=flags) is expected
    assert glob.globmatch(filename, pattern, flags=glob.GLOBSTARLONG | (glob.DOTGLOB if dot else 0)) is expected


@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('pattern', ['**', '***'])
@pytest.mark.parametrize('dotglob', [0, glob.DOTGLOB])
@pytest.mark.parametrize('follow', [0, glob.FOLLOW])
def test_matchbase_globstar_consistent_with_glob(tmp_path, as_bytes, pattern, dotglob, follow):
    """`glob` and `globmatch` with `REALPATH` agree for a `MATCHBASE` pattern that is just a globstar."""

    (tmp_path / 'a' / 'real').mkdir(parents=True)
    (tmp_path / '.hid').mkdir()
    for f in ('a/real/app.css', 'a/real/.d.css', '.hid/h.css', '.top.css'):
        (tmp_path / f).write_text('')
    try:
        (tmp_path / 'a' / 'linked').symlink_to('real', target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('Directory symlinks are unavailable')

    root = str(tmp_path)
    paths = sorted(
        os.path.relpath(os.path.join(base, name), root)
        for base, dirs, files in os.walk(root, followlinks=True)
        for name in dirs + files
    )
    if as_bytes:
        pattern = os.fsencode(pattern)
        root = os.fsencode(root)
        paths = [os.fsencode(p) for p in paths]

    flags = glob.MATCHBASE | glob.GLOBSTARLONG | dotglob | follow
    expected = {os.path.normpath(p) for p in glob.glob(pattern, root_dir=root, flags=flags)}
    matched = {p for p in paths if glob.globmatch(p, pattern, root_dir=root, flags=flags | glob.REALPATH)}
    assert matched == expected
    # Spot check that the results are what we think they are. The paths come from the OS, so use its separator.
    names = {os.fsdecode(p) for p in matched}
    assert (os.path.join('a', 'real', '.d.css') in names) is bool(dotglob)
    assert os.path.join('.hid', 'h.css') not in names or dotglob
    # A symlinked directory is traversed by `***`, or by `**` if `FOLLOW` makes the implicit globstar of `MATCHBASE`
    # a `***`, as consecutive globstars collapse to the one that traverses symlinks.
    assert (os.path.join('a', 'linked', 'app.css') in names) is (pattern in ('***', b'***') or bool(follow))


@pytest.mark.parametrize('pattern,traverses', [('**', True), ('**/**', False), ('**/**/**', False), ('a/**', False)])
def test_matchbase_requires_no_slash(tmp_path, pattern, traverses):
    """`MATCHBASE` only applies to a pattern with no slash, even if consecutive globstars collapse to one."""

    (tmp_path / 'a' / 'real').mkdir(parents=True)
    (tmp_path / 'a' / 'real' / 'app.css').write_text('')
    try:
        (tmp_path / 'a' / 'linked').symlink_to('real', target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('Directory symlinks are unavailable')

    root = str(tmp_path)
    filename = 'a/linked/app.css'
    flags = glob.MATCHBASE | glob.GLOBSTARLONG | glob.FOLLOW

    # Only with no slash does `FOLLOW` make the implicit globstar of `MATCHBASE` a `***` that traverses symlinks
    assert (os.path.normpath(filename) in glob.glob(pattern, root_dir=root, flags=flags)) is traverses
    assert glob.globmatch(filename, pattern, root_dir=root, flags=flags | glob.REALPATH) is traverses


@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('pattern', ['**/literal/**/file.txt', '**/literal/**/leaf/**/file.txt'])
@pytest.mark.parametrize('link', ['outer/literal/link', 'outer/link'])
def test_globstar_symlink_prefix(tmp_path, monkeypatch, as_bytes, pattern, link):
    """Only symlinks on the actual matched path should prevent traversal."""

    filename = 'outer/literal/link/leaf/final/file.txt'
    file = tmp_path / filename
    file.parent.mkdir(parents=True)
    file.write_text('')
    root = str(tmp_path)
    link_path = os.path.normpath(str(tmp_path / link))
    if as_bytes:
        filename = os.fsencode(filename)
        pattern = os.fsencode(pattern)
        root = os.fsencode(root)
        link_path = os.fsencode(link_path)

    monkeypatch.setattr('wcmatch.util.is_link', lambda path: os.path.normpath(path) == link_path)
    flags = glob.GLOBSTAR | glob.REALPATH
    assert glob.globmatch(filename, pattern, root_dir=root, flags=flags) == (link == 'outer/link')
    assert glob.globmatch(filename, pattern, root_dir=root, flags=flags | glob.FOLLOW)


@pytest.mark.parametrize('as_bytes', [False, True])
def test_globstar_symlink_trailing_separators(tmp_path, monkeypatch, as_bytes):
    """A symlink entry itself should match globstar regardless of trailing separator count."""

    (tmp_path / 'dir' / 'link' / 'sub').mkdir(parents=True)
    (tmp_path / 'dir' / 'link' / 'file.txt').write_text('')
    root = str(tmp_path)
    link_path = os.path.normpath(str(tmp_path / 'dir' / 'link'))
    entry_paths = ['dir/link', 'dir/link/', 'dir/link//', 'dir/link///', 'dir//link//']
    entry_patterns = ['**', '**/', 'dir/**', 'dir/**/']
    nested_dir_paths = ['dir/link/sub', 'dir/link/sub/', 'dir/link/sub//']
    nested_file_paths = ['dir/link/file.txt']
    if as_bytes:
        root = os.fsencode(root)
        link_path = os.fsencode(link_path)
        entry_paths = [os.fsencode(p) for p in entry_paths]
        entry_patterns = [os.fsencode(p) for p in entry_patterns]
        nested_dir_paths = [os.fsencode(p) for p in nested_dir_paths]
        nested_file_paths = [os.fsencode(p) for p in nested_file_paths]

    monkeypatch.setattr('wcmatch.util.is_link', lambda path: os.path.normpath(path) == link_path)
    flags = glob.GLOBSTAR | glob.REALPATH

    for pattern in entry_patterns:
        for path in entry_paths:
            assert glob.globmatch(path, pattern, root_dir=root, flags=flags)

    for pattern in entry_patterns:
        for path in nested_dir_paths:
            assert not glob.globmatch(path, pattern, root_dir=root, flags=flags)
            assert glob.globmatch(path, pattern, root_dir=root, flags=flags | glob.FOLLOW)

    for pattern in (entry_patterns[0], entry_patterns[2]):
        for path in nested_file_paths:
            assert not glob.globmatch(path, pattern, root_dir=root, flags=flags)
            assert glob.globmatch(path, pattern, root_dir=root, flags=flags | glob.FOLLOW)


@pytest.mark.parametrize(
    ('pattern', 'entry', 'nested'),
    [
        ('**', True, False),
        ('dir/**/', True, False),
        ('**/**', True, False),
        ('**/*', True, False),
        ('**/link/**', True, True),
        ('**/sub', False, False),
        ('***/sub', False, True)
    ]
)
def test_symlink_repeated_separators(tmp_path, pattern, entry, nested):
    """The number, and kind, of separators in a path should not change how a real symlink is matched."""

    (tmp_path / 'dir' / 'real' / 'sub').mkdir(parents=True)
    try:
        (tmp_path / 'dir' / 'link').symlink_to('real', target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('Directory symlinks are unavailable')

    root = str(tmp_path)
    flags = glob.GLOBSTARLONG | glob.REALPATH

    # On Windows, this also covers `\\` and a mix of both separators
    seps = ['/', '//', '///', os.sep, os.sep * 2, '/' + os.sep]
    for parts, expected in ((('dir', 'link'), entry), (('dir', 'link', 'sub'), nested)):
        for sep, end in itertools.product(seps, ['', *seps]):
            filename = sep.join(parts) + end
            assert glob.globmatch(filename, pattern, root_dir=root, flags=flags) is expected, filename


@pytest.mark.parametrize('as_bytes', [False, True])
def test_globfilter_checks_each_directory_for_symlinks_once(tmp_path, monkeypatch, as_bytes):
    """File names that share directories should not cause those directories to be checked again."""

    (tmp_path / 'outer' / 'a' / 'b').mkdir(parents=True)
    filenames = ['outer/a/b/one.txt', 'outer/a/b/two.txt', 'outer/a/three.txt']
    for filename in filenames:
        (tmp_path / filename).touch()
    root = str(tmp_path)
    pattern = '**/*.txt'
    directories = [os.path.normpath(str(tmp_path / d)) for d in ('outer', 'outer/a', 'outer/a/b')]
    if as_bytes:
        filenames = [os.fsencode(f) for f in filenames]
        pattern = os.fsencode(pattern)
        root = os.fsencode(root)
        directories = [os.fsencode(d) for d in directories]

    checked = []

    def is_link(path):
        checked.append(os.path.normpath(path))
        return False

    monkeypatch.setattr('wcmatch.util.is_link', is_link)
    assert glob.globfilter(filenames, pattern, root_dir=root, flags=glob.GLOBSTAR | glob.REALPATH) == filenames
    assert sorted(checked) == directories


def test_globfilter_does_not_remember_symlinks_between_calls(tmp_path, monkeypatch):
    """A directory that becomes a symlink must be noticed by the next call, even with the same matcher."""

    (tmp_path / 'dir').mkdir()
    (tmp_path / 'dir' / 'file.txt').touch()
    root = str(tmp_path)
    matcher = glob.compile('**/*.txt', flags=glob.GLOBSTAR | glob.REALPATH)

    monkeypatch.setattr('wcmatch.util.is_link', lambda path: False)
    assert matcher.filter(['dir/file.txt'], root_dir=root) == ['dir/file.txt']

    monkeypatch.setattr('wcmatch.util.is_link', lambda path: True)
    assert matcher.filter(['dir/file.txt'], root_dir=root) == []


class _TestGlobmatch(unittest.TestCase):
    """Test the `WcMatch` class."""

    def mktemp(self, *parts):
        """Make temp directory."""

        filename = self.norm(*parts)
        base, _ = os.path.split(filename)
        if not os.path.exists(base):
            retry = 3
            while retry:
                try:
                    os.makedirs(base)
                    retry = 0
                except Exception:  # noqa: PERF203
                    retry -= 1
        create_empty_file(filename)

    def force_err(self):
        """Force an error."""

        raise TypeError

    def norm(self, *parts):
        """Normalizes file path (in relation to temp directory)."""
        tempdir = os.fsencode(self.tempdir) if isinstance(parts[0], bytes) else self.tempdir
        return os.path.join(tempdir, *parts)

    def norm_list(self, files):
        """Normalize file list."""

        return sorted([self.norm(os.path.normpath(x)) for x in files])

    def setUp(self):
        """Setup."""

        self.tempdir = TESTFN + "_dir"
        self.default_flags = glob.G | glob.P

    def tearDown(self):
        """Cleanup."""

        retry = 3
        while retry:
            try:
                shutil.rmtree(self.tempdir)
                while os.path.exists(self.tempdir):
                    pass
                retry = 0
            except Exception:  # noqa: PERF203
                retry -= 1


class GlobFiles():
    """List of glob files."""

    def __init__(self, filelist, append=False):
        """File list object."""

        self.filelist = filelist
        self.append = append


class Options():
    """Test options."""

    def __init__(self, **kwargs):
        """Initialize."""

        self._options = kwargs

    def get(self, key, default=None):
        """Get option value."""

        return self._options.get(key, default)


class TestGlobFilter:
    """
    Test matches against `globfilter`.

    Each list entry in `cases` is run through the `globsplit` and then `globfilter`.
    Entries are run through `globsplit` ensure it does not add any unintended side effects.

    There are a couple special types that can be inserted in the case list that can alter
    the behavior of the cases that follow.

    * `Strings`: These will be printed and then the next case will be processed.
    * `Options`: This object takes keyword parameters that are used to alter the next tests options:
        * skip_split: If set to `True`, this will cause the next tests to be skipped when we are processing
            cases with `globsplit`.
    * `GlobFiles`: This object takes a list of file paths and will set them as the current file list to
        compare against.  If `append` is set to `True`, it will extend the test's file list instead of
        replacing.

    Each test case entry (list) is an array of up to 4 parameters (2 minimum).

    * Pattern
    * Expected result (filenames matched by the pattern)
    * Flags
    * List of files that will temporarily override the current main file list just for this specific case.

    The default flags are: `NEGATE` | `GLOBSTAR` | `EXTGLOB` | `BRACE`. If any of these flags are provided in
    a test case, they will disable the default of the same name. All other flags will enable flags as expected.

    """

    cases = [
        Options(skip_split=False),

        GlobFiles(
            [
                'a', 'b', 'c', 'd', 'abc',
                'abd', 'abe', 'bb', 'bcd',
                'ca', 'cb', 'dd', 'de',
                'bdir/', 'bdir/cfile'
            ]
        ),

        # http://www.bashcookbook.com/bashinfo/source/bash-1.14.7/tests/glob-test
        ['a*', ['a', 'abc', 'abd', 'abe']],

        ['X*', []],

        # Slightly different than `bash/sh/ksh`
        # \\* is not un-escaped to literal "*" in a failed match,
        # but it does make it get treated as a literal star
        ['\\*', []],
        ['\\**', []],
        ['\\*\\*', []],

        ['b*/', ['bdir/']],
        ['c*', ['c', 'ca', 'cb']],
        [
            '**',
            [
                'a', 'b', 'c', 'd', 'abc',
                'abd', 'abe', 'bb', 'bcd',
                'ca', 'cb', 'dd', 'de',
                'bdir/', 'bdir/cfile'
            ]
        ],

        [R'\\.\\./*/', []],
        [R's/\\..*//', []],

        # legendary Larry crashes bashes
        ['/^root:/{s/^[^:]*:[^:]*:\\([^:]*\\).*$/\\1/', []],
        ['/^root:/{s/^[^:]*:[^:]*:\\([^:]*\\).*$/\u0001/', []],

        # character classes
        ['[a-c]b*', ['abc', 'abd', 'abe', 'bb', 'cb']],
        ['[a-y]*[^c]', ['abd', 'abe', 'bb', 'bcd', 'bdir/', 'ca', 'cb', 'dd', 'de']],
        ['a*[^c]', ['abd', 'abe']],

        GlobFiles(['a-b', 'aXb'], append=True),
        ['a[X-]b', ['a-b', 'aXb']],
        GlobFiles(['.x', '.y'], append=True),
        ['[^a-c]*', ['d', 'dd', 'de']],
        GlobFiles(['a*b/', 'a*b/ooo'], append=True),
        ['a\\*b/*', ['a*b/ooo']],
        ['a\\*?/*', ['a*b/ooo']],
        ['*\\\\!*', [], 0, ['echo !7']],
        ['*\\!*', ['echo !7'], 0, ['echo !7']],
        ['*.\\*', ['r.*'], 0, ['r.*']],
        ['a[b]c', ['abc']],
        ['a[\\b]c', ['abc']],
        ['a?c', ['abc']],
        ['a\\*c', [], 0, ['abc']],
        ['', [''], 0, ['']],

        # http://www.opensource.apple.com/source/bash/bash-23/bash/tests/glob-test
        GlobFiles(['man/', 'man/man1/', 'man/man1/bash.1'], append=True),
        ['*/man*/bash.*', ['man/man1/bash.1']],
        ['man/man1/bash.1', ['man/man1/bash.1']],
        ['a***c', ['abc'], 0, ['abc']],
        ['a*****?c', ['abc'], 0, ['abc']],
        ['?*****??', ['abc'], 0, ['abc']],
        ['*****??', ['abc'], 0, ['abc']],
        ['?*****?c', ['abc'], 0, ['abc']],
        ['?***?****c', ['abc'], 0, ['abc']],
        ['?***?****?', ['abc'], 0, ['abc']],
        ['?***?****', ['abc'], 0, ['abc']],
        ['*******c', ['abc'], 0, ['abc']],
        ['*******?', ['abc'], 0, ['abc']],
        ['a*cd**?**??k', ['abcdecdhjk'], 0, ['abcdecdhjk']],
        ['a**?**cd**?**??k', ['abcdecdhjk'], 0, ['abcdecdhjk']],
        ['a**?**cd**?**??k***', ['abcdecdhjk'], 0, ['abcdecdhjk']],
        ['a**?**cd**?**??***k', ['abcdecdhjk'], 0, ['abcdecdhjk']],
        ['a**?**cd**?**??***k**', ['abcdecdhjk'], 0, ['abcdecdhjk']],
        ['a****c**?**??*****', ['abcdecdhjk'], 0, ['abcdecdhjk']],
        ['[-abc]', ['-'], 0, ['-']],
        ['[abc-]', ['-'], 0, ['-']],
        ['\\', [], 0, ['\\']],
        ['\\\\', ['\\'], 0, ['\\']],
        ['/', ['\\'], glob.W, ['\\']],
        ['/', ['/'], glob.U, ['/']],
        ['[\\\\]', (['\\'] if util.is_case_sensitive() else []), 0, ['\\']],
        ['[\\\\]', ['\\'], glob.U, ['\\']],
        ['[\\\\]', [], glob.W, ['\\']],
        ['[[]', ['['], 0, ['[']],
        ['[', ['['], 0, ['[']],
        ['[*', ['[abc'], 0, ['[abc']],

        # a right bracket shall lose its special meaning and\
        # represent itself in a bracket expression if it occurs\
        # first in the list.  -- POSIX.2 2.8.3.2
        ['[]]', [']'], 0, [']']],
        ['[]-]', [']'], 0, [']']],
        ['[a-\\z]', ['p'], 0, ['p']],
        ['??**********?****?', [], 0, ['abc']],
        ['??**********?****c', [], 0, ['abc']],
        ['?************c****?****', [], 0, ['abc']],
        ['*c*?**', [], 0, ['abc']],
        ['a*****c*?**', [], 0, ['abc']],
        ['a********???*******', [], 0, ['abc']],
        ['[]', [], 0, ['a']],
        ['[abc', [], 0, ['[']],

        # No case tests
        ['XYZ', ['xYz'], glob.I, ['xYz', 'ABC', 'IjK']],
        [
            'ab*',
            ['ABC'],
            glob.I,
            ['xYz', 'ABC', 'IjK']
        ],
        [
            '[ia]?[ck]',
            ['ABC', 'IjK'],
            glob.I,
            ['xYz', 'ABC', 'IjK']
        ],

        # [ pattern, [matches], MM opts, files, TAP opts]
        # one star/two star
        ['{/*,*}', [], 0, ['/asdf/asdf/asdf']],
        ['{/?,*}', ['/a', 'bb'], 0, ['/a', '/b/b', '/a/b/c', 'bb']],

        # dots should not match unless requested
        ['**', ['a/b'], 0, ['a/b', 'a/.d', '.a/.d']],

        # .. and . can only match patterns starting with .,
        # even when options.dot is set.
        GlobFiles(['a/./b', 'a/../b', 'a/c/b', 'a/.d/b']),
        ['a/*/b', ['a/c/b', 'a/.d/b'], glob.D],
        ['a/.*/b', ['a/./b', 'a/../b', 'a/.d/b'], glob.D],
        ['a/*/b', ['a/c/b'], 0],
        ['a/.*/b', ['a/./b', 'a/../b', 'a/.d/b'], 0],
        ['a/.*/b', ['a/.d/b'], glob.Z],
        # Escaped `.` will still be treated as a `.`
        [R'a/\.*/b', ['a/./b', 'a/../b', 'a/.d/b'], 0],
        [R'a/\.*/b', ['a/.d/b'], glob.Z],

        # this also tests that changing the options needs
        # to change the cache key, even if the pattern is
        # the same!
        [
            '**',
            ['a/b', 'a/.d', '.a/.d'],
            glob.D,
            ['.a/.d', 'a/.d', 'a/b']
        ],

        # paren sets cannot contain slashes
        ['*(a/b)', [], 0, ['a/b']],

        # brace sets trump all else.
        #
        # invalid glob pattern.  fails on bash4 and `bsdglob`.
        # however, in this implementation, it's easier just
        # to do the intuitive thing, and let brace-expansion
        # actually come before parsing any `extglob` patterns,
        # like the documentation seems to say.
        #
        # XXX: if anyone complains about this, either fix it
        # or tell them to grow up and stop complaining.
        #
        # `bash/bsdglob` says this:
        # , ["*(a|{b),c)}", ["*(a|{b),c)}"], {}, ["a", "ab", "ac", "ad"]]
        # but we do this instead:
        ['*(a|{b),c)}', ['a', 'ab', 'ac'], 0, ['a', 'ab', 'ac', 'ad']],

        # test partial parsing in the presence of comment/negation chars
        # NOTE: We don't support these so they should work fine.
        ['[!a*', ['[!ab'], 0, ['[!ab', '[ab']],
        ['[#a*', ['[#ab'], 0, ['[#ab', '[ab']],

        # The following tests have `|` not included in things like +(...) etc.
        # We run these tests through normally and through `glob.globsplit` which splits
        # patterns on unenclosed `|`, so disable these few tests during split tests.
        Options(skip_split=True),
        # like: {a,b|c\\,d\\\|e} except it's unclosed, so it has to be escaped.
        # NOTE: I don't know what the original test was doing because it was matching
        # something crazy. `Multimatch` regex expanded to escapes to like a 50.
        # I think ours expands them proper, so the original test has been altered.
        [
            '+(a|*\\|c\\\\|d\\\\\\|e\\\\\\\\|f\\\\\\\\\\|g',
            (['+(a|b\\|c\\|d\\|e\\\\|f\\\\|g'] if util.is_case_sensitive() else []),
            0,
            ['+(a|b\\|c\\|d\\|e\\\\|f\\\\|g', 'a', 'b\\c']
        ],
        [
            '+(a|*\\|c\\\\|d\\\\\\|e\\\\\\\\|f\\\\\\\\\\|g',
            ['+(a|b\\|c\\|d\\|e\\\\|f\\\\|g'],
            glob.U,
            ['+(a|b\\|c\\|d\\|e\\\\|f\\\\|g', 'a', 'b\\c']
        ],
        [
            '+(a|*\\|c\\\\|d\\\\\\|e\\\\\\\\|f\\\\\\\\\\|g',
            [],
            glob.W,
            ['+(a|b\\|c\\|d\\|e\\\\|f\\\\|g', 'a', 'b\\c']
        ],

        # crazy nested {,,} and *(||) tests.
        GlobFiles(
            [
                'a', 'b', 'c', 'd', 'ab', 'ac', 'ad', 'bc', 'cb', 'bc,d',
                'c,db', 'c,d', 'd)', '(b|c', '*(b|c', 'b|c', 'b|cc', 'cb|c',
                'x(a|b|c)', 'x(a|c)', '(a|b|c)', '(a|c)'
            ]
        ),
        ['*(a|{b,c})', ['a', 'b', 'c', 'ab', 'ac']],
        ['{a,*(b|c,d)}', ['a', '(b|c', '*(b|c', 'd)']],
        # a
        # *(b|c)
        # *(b|d)
        ['{a,*(b|{c,d})}', ['a', 'b', 'bc', 'cb', 'c', 'd']],
        ['*(a|{b|c,c})', ['a', 'b', 'c', 'ab', 'ac', 'bc', 'cb']],

        # test various flag settings.
        [
            '*(a|{b|c,c})',
            ['x(a|b|c)', 'x(a|c)', '(a|b|c)', '(a|c)'],
            glob.E
        ],

        Options(skip_split=False),
        # test `extglob` nested in `extglob`
        [
            '@(a@(c|d)|c@(b|,d))',
            ['ac', 'ad', 'cb', 'c,d']
        ],

        # Negation and extended glob together
        # `!` will be treated as an exclude pattern if it isn't followed by `(`.
        # `(` must be escaped to exclude a name that starts with `(`.
        # If `!(` doesn't start a valid extended glob pattern,
        # it will be treated as a literal, not an exclude pattern.
        Options(skip_split=True),
        [
            R'!\(a|c)',
            [
                '(a|b|c)', '(b|c', '*(b|c', 'a', 'ab', 'ac', 'ad', 'b', 'bc', 'bc,d', 'b|c', 'b|cc',
                'c', 'c,d', 'c,db', 'cb', 'cb|c', 'd', 'd)', 'x(a|b|c)', 'x(a|c)'
            ],
            glob.A
        ],
        [
            '!(a|c)',
            [
                '(a|b|c)', '(a|c)', '(b|c', '*(b|c', 'ab', 'ac', 'ad', 'b', 'bc', 'bc,d', 'b|c', 'b|cc',
                'c,d', 'c,db', 'cb', 'cb|c', 'd', 'd)', 'x(a|b|c)', 'x(a|c)'
            ],
            glob.A
        ],
        ['!!(a|c)', ['a', 'c'], glob.A],
        ['!(a|c*', [], glob.A],
        Options(skip_split=False),

        # Test `MATCHBASE`.
        [
            'a?b',
            ['x/y/acb', 'acb/'],
            glob.X,
            ['x/y/acb', 'acb/', 'acb/d/e', 'x/y/acb/d']
        ],

        # Test that `MATCHBASE` isn't enabled after `GLOBSTAR` patterns with slashes
        # If `MATCHBASE` was still enabled, the `.y` folder would be gobbled up.
        [
            '**/acb',
            ['acb/'],
            glob.X,
            ['x/.y/acb', 'acb/', 'acb/d/e', 'x/.y/acb/d']
        ],
        [
            '**/acb',
            ['x/.y/acb', 'acb/'],
            glob.X | glob.D,
            ['x/.y/acb', 'acb/', 'acb/d/e', 'x/.y/acb/d']
        ],

        ['#*', ['#a', '#b'], 0, ['#a', '#b', 'c#d']],

        # begin channelling Boole and deMorgan...
        # NOTE: We changed these to `-` since our negation doesn't use `!`.
        # negation tests
        GlobFiles(['d', 'e', '!ab', '!abc', 'a!b', '\\!a']),

        # anything that is NOT a* matches.
        ['**|!a*', ['\\!a', 'd', 'e', '!ab', '!abc'], glob.S],

        # anything that IS !a* matches.
        ['!a*', ['!ab', '!abc'], glob.N],

        # NOTE: We don't allow negating negation.
        # # anything that IS a* matches
        # ['!!a*', ['a!b']],

        # anything that is NOT !a* matches
        ['**|!\\!a*', ['a!b', 'd', 'e', '\\!a'], glob.S],

        # negation nestled within a pattern
        GlobFiles(
            [
                'foo.js',
                'foo.bar',
                'foo.js.js',
                'blar.js',
                'foo.',
                'boo.js.boo'
            ]
        ),
        # last one is tricky! * matches foo, . matches ., and `'js.js' != 'js'`
        # copy bash 4.3 behavior on this.
        ['*.!(js)', ['foo.bar', 'foo.', 'boo.js.boo', 'foo.js.js']],

        # https://github.com/isaacs/minimatch/issues/5
        GlobFiles(
            [
                'a/b/.x/c', 'a/b/.x/c/d', 'a/b/.x/c/d/e', 'a/b/.x', 'a/b/.x/',
                'a/.x/b', '.x', '.x/', '.x/a', '.x/a/b', 'a/.x/b/.x/c', '.x/.x',
                'test.x/a'
            ]
        ),
        [
            '**/.x/**',
            [
                '.x/', '.x/a', '.x/a/b', 'a/.x/b', 'a/b/.x/', 'a/b/.x/c',
                'a/b/.x/c/d', 'a/b/.x/c/d/e'
            ]
        ],

        # A leading `*` cannot match nothing to let a literal dot match the leading dot of a name.
        [
            '**.x/*',
            [
                'test.x/a'
            ]
        ],

        [
            R'**\.x/*',
            [
                'test.x/a'
            ]
        ],

        # https://github.com/isaacs/minimatch/issues/59
        ['[z-a]', []],
        ['a/[2015-03-10T00:23:08.647Z]/z', []],
        ['[a-0][a-\u0100]', []],

        # Consecutive slashes.
        GlobFiles(
            [
                'a/b/c', 'd/e/f', 'a/e/c'
            ]
        ),
        ['*//e///*', ['d/e/f', 'a/e/c']],
        [R'*//\e///*', ['d/e/f', 'a/e/c']],

        # Backslash trailing cases
        GlobFiles(
            [
                'a/b/c/', 'd/e/f/', 'a/e/c/'
            ]
        ),
        ['**\\', ['a/b/c/', 'd/e/f/', 'a/e/c/']],
        ['**\\', ['a/b/c/', 'd/e/f/', 'a/e/c/'], glob.U],
        ['**\\', ['a/b/c/', 'd/e/f/', 'a/e/c/'], glob.W],
        [R'**\\', [] if util.is_case_sensitive() else ['a/b/c/', 'd/e/f/', 'a/e/c/']],
        [R'**\\', [], glob.U],
        [R'**\\', ['a/b/c/', 'd/e/f/', 'a/e/c/'], glob.W],

        # Invalid `extglob` groups
        GlobFiles(
            [
                '@([test', '@([test\\', '@(test\\', 'test['
            ]
        ),
        ['@([test', ['@([test'] if util.is_case_sensitive() else ['@([test', '@([test\\']],
        ['@([test', ['@([test'], glob.U],
        ['@([test', ['@([test', '@([test\\'], glob.W],
        ['@([test\\', ['@([test'] if util.is_case_sensitive() else ['@([test', '@([test\\']],
        ['@(test\\', [] if util.is_case_sensitive() else ['@(test\\']],
        ['@(test[)', ['test[']],

        # Dot tests
        GlobFiles(
            [
                '.', '..', '.abc', 'abc', '...', '..abc'
            ]
        ),

        # Basic dot tests
        ['[.]abc', []],
        [R'[\.]abc', []],
        ['.abc', ['.abc']],
        [R'\.abc', ['.abc']],
        ['[.]abc', ['.abc'], glob.D],
        [R'[\.]abc', ['.abc'], glob.D],

        # A `?` or bracket expression after a leading `*` is not a literal dot
        ['*?abc', []],
        ['*[.]abc', []],
        ['!(x)?abc', [], glob.M],
        ['*?abc', ['.abc', '..abc'], glob.D],

        ['.', ['.']],
        ['..', ['..']],
        ['.*', ['.', '..', '.abc', '...', '..abc']],
        [R'.\a*', ['.abc']],
        [R'\.', ['.']],
        [R'\..', ['..']],
        [R'\.\.', ['..']],
        ['..*', ['..', '...', '..abc']],
        [R'...', ['...']],
        [R'..\.', ['...']],

        ['.', ['.'], glob.Z],
        ['..', ['..'], glob.Z],
        ['.*', ['.abc', '...', '..abc'], glob.Z],
        [R'.\a*', ['.abc'], glob.Z],
        [R'\.', ['.'], glob.Z],
        [R'\..', ['..'], glob.Z],
        [R'\.\.', ['..'], glob.Z],
        ['..*', ['...', '..abc'], glob.Z],
        [R'...', ['...'], glob.Z],
        [R'..\.', ['...'], glob.Z],

        # Dot tests trailing slashes
        GlobFiles(
            [
                './', '../', '.abc/', 'abc/', '.../', '..abc/'
            ]
        ),
        ['./', ['./']],
        ['../', ['../']],
        ['..\\', ['../']],
        ['./', ['./'], glob.Z],
        ['../', ['../'], glob.Z],
        ['..\\', ['../'], glob.Z],
        [R'.\\', ['./'], glob.W | glob.Z],

        # Inverse dot tests
        GlobFiles(
            [
                '.', '..', '.abc', 'abc'
            ]
        ),

        # We enable glob.N by default, so staring with `!`
        # is a problem without glob.M
        ['!(test)', ['abc'], glob.M],
        ['!(test)', ['.abc', 'abc'], glob.D | glob.M],
        ['.!(test)', ['.', '..', '.abc'], glob.M],
        ['.!(test)', ['.', '..', '.abc'], glob.D | glob.M],
        ['!(.)', ['abc'], glob.M],
        [R'!(\.)', ['abc'], glob.M],
        [R'!(\x2e)', ['abc'], glob.M | glob.R],
        ['@(!(.))', ['abc'], glob.M],
        ['!(@(.))', ['abc'], glob.M],
        ['+(!(.))', ['abc'], glob.M],
        ['!(+(.))', ['abc'], glob.M],
        ['!(?)', ['abc'], glob.M],
        ['!(*)', [], glob.M],
        ['!([.])', ['abc'], glob.M],
        ['!(.)', ['.abc', 'abc'], glob.M | glob.D],
        [R'!(\.)', ['.abc', 'abc'], glob.M | glob.D],
        [R'!(\x2e)', ['.abc', 'abc'], glob.M | glob.R | glob.D],
        ['@(!(.))', ['.abc', 'abc'], glob.M | glob.D],
        ['!(@(.))', ['.abc', 'abc'], glob.M | glob.D],
        ['+(!(.))', ['.abc', 'abc'], glob.M | glob.D],
        ['+(!(.))', ['.abc', 'abc'], glob.M | glob.D | glob.Z],
        ['!(+(.))', ['.abc', 'abc'], glob.M | glob.D],
        ['!(?)', ['.abc', 'abc'], glob.M | glob.D],
        ['!(*)', [], glob.M | glob.D],
        ['!([.])', ['.abc', 'abc'], glob.M | glob.D],
        ['@(..|.)', []],
        ['@(..|.)', [], glob.Z],

        # More extended pattern dot related tests
        ['*(.)', []],
        [R'*(\.)', []],
        ['*([.])', []],
        ['*(?)', ['abc']],
        ['@(.?)', []],
        ['@(?.)', []],
        ['*(.)', [], glob.D],
        [R'*(\.)', [], glob.D],
        ['*([.])', [], glob.D],
        ['*(?)', ['.abc', 'abc'], glob.D],
        ['@(.?)', [], glob.D],
        ['@(?.)', [], glob.D],

        GlobFiles(['folder/abc', 'directory/abc', 'dir/abc']),
        # Test that inverse works properly mid path.
        ['!(folder)/*', ['directory/abc', 'dir/abc'], glob.M],
        ['!(folder)dir/abc', ['dir/abc'], glob.M],
        ['!(dir)/abc', ['directory/abc', 'folder/abc'], glob.M],

        # Slash exclusion
        GlobFiles(['test/test', 'test\\/test']),

        # Force Unix/Linux
        ['test/test', ['test/test'], glob.U],
        ['test\\/test', ['test/test'], glob.U],
        [R'test\\/test', ['test\\/test'], glob.U],
        ['@(test/test)', [], glob.U],
        [R'@(test\/test)', [], glob.U],
        ['test[/]test', [], glob.U],
        [R'test[\/]test', [], glob.U],

        # Force Windows
        ['test/test', ['test/test', 'test\\/test'], glob.W],
        ['test\\/test', ['test/test', 'test\\/test'], glob.W],
        ['@(test/test)', [], glob.W],
        [R'@(test\/test)', [], glob.W],
        ['test[/]test', [], glob.W],
        [R'test[\/]test', [], glob.W],

        # Case
        ['TEST/test', ['test/test', 'test\\/test'], glob.W],
        ['test\\/TEST', ['test/test', 'test\\/test'], glob.W],
        ['TEST/test', [], glob.W | glob.C],
        ['test\\/TEST', [], glob.W | glob.C],
        ['test/test', ['test/test', 'test\\/test'], glob.W | glob.C],
        ['test\\/test', ['test/test', 'test\\/test'], glob.W | glob.C],
        ['TEST/test', ['test/test'], glob.U | glob.I],
        ['test\\/TEST', ['test/test'], glob.U | glob.I],
        [R'test\\/TEST', ['test\\/test'], glob.U | glob.I],
        ['TEST/test', [], glob.U],
        ['test\\/TEST', [], glob.U],

        # Ensure we don't count slashes with `*`.
        GlobFiles(['test/test', 'test//']),

        ['test/*', ['test/test']],
        ['test/*', ['test/test'], glob.W],

        GlobFiles(['test\\test', 'test\\\\']),

        ['test/*', ['test\\test'], glob.W],

        GlobFiles(['c:/some/path', '//host/share/some/path']),

        # Test Windows drive and UNC host/share case sensitivity
        ['C:/**', ['c:/some/path'], glob.W],
        ['//HoSt/ShArE/**', ['//host/share/some/path'], glob.W],
        ['C:/SoMe/PaTh', ['c:/some/path'], glob.W],
        ['//HoSt/ShArE/SoMe/PaTh', ['//host/share/some/path'], glob.W],
        ['C:/**', ['c:/some/path'], glob.W | glob.C],
        ['//HoSt/ShArE/**', ['//host/share/some/path'], glob.W | glob.C],
        ['C:/SoMe/PaTh', [], glob.W | glob.C],
        ['//HoSt/ShArE/SoMe/PaTh', [], glob.W | glob.C],

        # Issue #24
        GlobFiles(
            ["goo.cfg", "foo.bar", "foo.bar.cfg", "foo.cfg.bar"]
        ),
        ['*.bar', ["foo.bar", "foo.cfg.bar"]],
        ['*|!*.bar', ["goo.cfg", "foo.bar.cfg"], glob.S],

        # Test `NODIR` option
        GlobFiles(
            [
                "test/..", "test/.", "test/...", "test/.file", "test/.file/",
                ".", "..", "...", '.../', "test/", "file", "/file"
            ]
        ),
        ['**/*', ['...', '.../', '/file', 'file', 'test/', 'test/...', 'test/.file', 'test/.file/'], glob.D],
        ['**/*', ['...', 'file', 'test/...', 'test/.file', "/file"], glob.O | glob.D],
        ['**/..', [], glob.O | glob.D],
        ['**/..', ['..', 'test/..'], glob.D],
        GlobFiles(
            [
                b"test/..", b"test/.", b"test/...", b"test/.file", b"test/.file/",
                b".", b"..", b"...", b'.../', b"test/", b"file", b"/file"
            ]
        ),
        [b'**/*', [b'...', b'file', b'test/...', b'test/.file', b"/file"], glob.O | glob.D],

        # Test Windows drives
        GlobFiles(
            [
                '//?/UNC/LOCALHOST/c$/temp', '//./UNC/LOCALHOST/c$/temp', '//?/GLOBAL/UNC/LOCALHOST/c$/temp',
                '//?/GLOBAL/global/UNC/LOCALHOST/c$/temp', '//?/C:/temp'
            ]
        ),

        ['//?/unc/localhost/c$/*', ['//?/UNC/LOCALHOST/c$/temp'], glob.W],
        ['//./unc/localhost/c$/*', ['//./UNC/LOCALHOST/c$/temp'], glob.W],
        ['//?/global/unc/localhost/c$/*', ['//?/GLOBAL/UNC/LOCALHOST/c$/temp'], glob.W],
        ['//?/global/global/unc/localhost/c$/*', ['//?/GLOBAL/global/UNC/LOCALHOST/c$/temp'], glob.W],
        ['//?/c:/*', ['//?/C:/temp'], glob.W],

        GlobFiles(
            [
                b'//?/UNC/LOCALHOST/c$/temp', b'//./UNC/LOCALHOST/c$/temp', b'//?/GLOBAL/UNC/LOCALHOST/c$/temp',
                b'//?/GLOBAL/global/UNC/LOCALHOST/c$/temp', b'//?/C:/temp'
            ]
        ),
        [b'//?/unc/localhost/c$/*', [b'//?/UNC/LOCALHOST/c$/temp'], glob.W],
        [b'//./unc/localhost/c$/*', [b'//./UNC/LOCALHOST/c$/temp'], glob.W],
        [b'//?/global/unc/localhost/c$/*', [b'//?/GLOBAL/UNC/LOCALHOST/c$/temp'], glob.W],
        [b'//?/global/global/unc/localhost/c$/*', [b'//?/GLOBAL/global/UNC/LOCALHOST/c$/temp'], glob.W],
        [b'//?/c:/*', [b'//?/C:/temp'], glob.W]
    ]

    @classmethod
    def setup_class(cls):
        """Setup the tests."""

        cls.files = []
        # The tests we scraped were written with this assumed.
        cls.flags = glob.NEGATE | glob.GLOBSTAR | glob.EXTGLOB | glob.BRACE
        cls.skip_split = False

    @staticmethod
    def norm_files(files, flags):
        """Normalize files."""

        flags = glob._flag_transform(flags)
        unix = _wcparse.is_unix_style(flags)

        return [(_wcparse.norm_slash(x, flags) if not unix else x) for x in files]

    @staticmethod
    def assert_equal(a, b):
        """Assert equal."""

        assert a == b, "Comparison between objects yielded False."

    @classmethod
    def _filter(cls, case, split=False):
        """Filter with glob pattern."""

        if isinstance(case, GlobFiles):
            if case.append:
                cls.files.extend(case.filelist)
            else:
                cls.files.clear()
                cls.files.extend(case.filelist)
            pytest.skip("Update file list")
        elif isinstance(case, Options):
            cls.skip_split = case.get('skip_split', False)
            pytest.skip("Change Options")

        files = cls.files if len(case) < 4 else case[3]
        flags = 0 if len(case) < 3 else case[2]

        print('Flags?')
        print(case)
        print(flags, cls.flags)
        flags = cls.flags ^ flags
        pat = case[0] if isinstance(case[0], list) else [case[0]]
        if split and cls.skip_split:
            return
        if split:
            flags |= glob.SPLIT
        print("PATTERN: ", case[0])
        print("FILES: ", files)
        print("FLAGS: ", bin(flags))
        result = sorted(
            glob.globfilter(
                files,
                pat,
                flags=flags
            )
        )
        source = sorted(case[1])
        print("TEST: ", result, '<==>', source, '\n')
        cls.assert_equal(result, source)

    @pytest.mark.parametrize("case", cases)
    def test_glob_filter(self, case):
        """Test wildcard parsing."""

        _wcparse._compile.cache_clear()

        self._filter(case)

    @pytest.mark.parametrize("case", cases)
    def test_glob_split_filter(self, case):
        """Test wildcard parsing by first splitting on `|`."""

        _wcparse._compile.cache_clear()

        self._filter(case, split=True)


class TestGlobMatch:
    """
    Tests that are performed against `globmatch`.

    Each case entry is a list of 4 parameters.

    * Pattern
    * File name
    * Expected result (boolean of whether pattern matched file name)
    * Flags

    The default flags are `NEGATE` | `GLOBSTAR` | `EXTGLOB` | `BRACE`. Any flags passed through via entry are XORed.
    So if any of the default flags are passed via an entry, they will be disabled. All other flags will
    enable the feature.

    """

    cases = [
        ['*.!(js|css)', 'bar.min.js', True, glob.N],
        ['!*.+(js|css)', 'bar.min.js', False, glob.N],
        ['*.+(js|css)', 'bar.min.js', True, glob.N],

        ['*.!(j)', 'a-integration-test.js', True, glob.N],
        ['!(*-integration-test.js)', 'a-integration-test.js', False, glob.N],
        ['*-!(integration-)test.js', 'a-integration-test.js', True, glob.N],
        ['*-!(integration)-test.js', 'a-integration-test.js', False, glob.N],
        ['*!(-integration)-test.js', 'a-integration-test.js', True, glob.N],
        ['*!(-integration-)test.js', 'a-integration-test.js', True, glob.N],
        ['*!(integration)-test.js', 'a-integration-test.js', True, glob.N],
        ['*!(integration-test).js', 'a-integration-test.js', True, glob.N],
        ['*-!(integration-test).js', 'a-integration-test.js', True, glob.N],
        ['*-!(integration-test.js)', 'a-integration-test.js', True, glob.N],
        ['*-!(integra)tion-test.js', 'a-integration-test.js', False, glob.N],
        ['*-integr!(ation)-test.js', 'a-integration-test.js', False, glob.N],
        ['*-integr!(ation-t)est.js', 'a-integration-test.js', False, glob.N],
        ['*-i!(ntegration-)test.js', 'a-integration-test.js', False, glob.N],
        ['*i!(ntegration-)test.js', 'a-integration-test.js', True, glob.N],
        ['*te!(gration-te)st.js', 'a-integration-test.js', True, glob.N],
        ['*-!(integration)?test.js', 'a-integration-test.js', False, glob.N],
        ['*?!(integration)?test.js', 'a-integration-test.js', True, glob.N],

        ['foo-integration-test.js', 'foo-integration-test.js', True, glob.N],
        ['!(*-integration-test.js)', 'foo-integration-test.js', False, glob.N],

        ['*(a|b|c)', '', True, glob.N],

        ['*.!(js).js', 'foo.jszzz.js', True, glob.N],

        ['*.!(js)', 'asd.jss', True, glob.N],

        ['*.!(js).!(xy)', 'asd.jss.xyz', True, glob.N],

        ['*.!(js).!(xy)', 'asd.jss.xy', False, glob.N],

        ['*.!(js).!(xy)', 'asd.js.xyz', False, glob.N],

        ['*.!(js).!(xy)', 'asd.js.xy', False, glob.N],

        ['*.!(js).!(xy)', 'asd.sjs.zxy', True, glob.N],

        ['*.!(js).!(xy)', 'asd..xyz', True, glob.N],

        ['*.!(js).!(xy)', 'asd..xy', False, glob.N],
        ['*.!(js|x).!(xy)', 'asd..xy', False, glob.N],

        ['*.!(js)', 'foo.js.js', True, glob.N],

        ['*(*.json|!(*.js))', 'testjson.json', True, glob.N],
        ['+(*.json|!(*.js))', 'testjson.json', True, glob.N],
        ['@(*.json|!(*.js))', 'testjson.json', True, glob.N],
        ['?(*.json|!(*.js))', 'testjson.json', True, glob.N],

        ['*(*.json|!(*.js))', 'foojs.js', False, glob.N],  # XXX bash 4.3 disagrees!
        ['+(*.json|!(*.js))', 'foojs.js', False, glob.N],  # XXX bash 4.3 disagrees!
        ['@(*.json|!(*.js))', 'foojs.js', False, glob.N],
        ['?(*.json|!(*.js))', 'foojs.js', False, glob.N],

        ['*(*.json|!(*.js))', 'other.bar', True, glob.N],
        ['+(*.json|!(*.js))', 'other.bar', True, glob.N],
        ['@(*.json|!(*.js))', 'other.bar', True, glob.N],
        ['?(*.json|!(*.js))', 'other.bar', True, glob.N],

        # Complex inverse cases
        ['!(not )@(this)', 'not this', False, glob.N],
        ['!(not )@(this)', 'but this', True, glob.N],
        ['!(not)!( this)', 'not this', True, glob.N],
        ['!(not @(this ))@(okay)', 'not this okay', False, glob.N],
        ['!(not @(this ))@(okay)', 'but this okay', True, glob.N],
        ['!(not !(this ))@(okay)', 'but this okay', True, glob.N],
        ['!(but !(that ))@(okay)', 'but this okay', False, glob.N],
        ['!(but !(this ))@(okay)', 'but this okay', True, glob.N],
        ['!(not)!( this)@( okay)', 'but this okay', True, glob.N],
        ['@(but!( that))@( okay)', "but this okay", True, glob.N],
        ['!(not )@(this|+(that))', 'but this', True, glob.N],
        ['!(not )@(this|+(that))', 'not this', False, glob.N],
        ['!(@(but!( that))@( okay))', "but this okay", False, glob.N],

        # A star directly before an extended star list does not swallow the list
        ['a**(b)', 'abb', True],
        ['**(a|b)b', 'b', True],
        ['x/**(a|b)b', 'x/b', True],
        ['***(a|b)b', 'b', True, glob.GL],
        ['x/***(a|b)b', 'x/b', True, glob.GL],

        # Dot logic
        ['+([a.])', '.a', False],
        ['+([a.])', 'a.', True],
        ['+([a.])', 'a..', True],
        ['/+([a.])', '/.a', False],
        ['/+([a.])', '/a.', True],
        ['/+([a.])', '/a..', True],
        ['+([a.])', '.a', True, glob.D],
        ['+([a.])', 'a.', True, glob.D],
        ['+([a.])', 'a..', True, glob.D],
        ['/+([a.])', '/.a', True, glob.D],
        ['/+([a.])', '/a.', True, glob.D],
        ['/+([a.])', '/a..', True, glob.D]
    ]

    @classmethod
    def setup_class(cls):
        """Setup default flag options."""

        # The tests we scraped were written with this assumed.
        cls.flags = glob.NEGATE | glob.GLOBSTAR | glob.EXTGLOB | glob.BRACE

    @classmethod
    def evaluate(cls, case):
        """Evaluate case."""

        pattern = case[0]
        filename = case[1]
        goal = case[2]
        flags = cls.flags
        if len(case) > 3:
            flags ^= case[3]

        print("PATTERN: ", pattern)
        print("FILE: ", filename)
        print("GOAL: ", goal)
        print("FLAGS: ", bin(flags))

        assert glob.globmatch(filename, pattern, flags=flags) == goal, "Expression did not evaluate as %s" % goal

    @pytest.mark.parametrize("case", cases)
    def test_cases(self, case):
        """Test ignore cases."""

        self.evaluate(case)


class TestGlobMatchSpecial(unittest.TestCase):
    """Test special cases that cannot easily be covered in earlier tests."""

    def setUp(self):
        """Setup default flag options."""

        self.flags = glob.NEGATE | glob.GLOBSTAR | glob.EXTGLOB | glob.BRACE

    def test_unfinished_ext(self):
        """Test unfinished ext."""

        flags = self.flags
        flags ^= glob.NEGATE

        for x in ['!', '?', '+', '*', '@']:
            self.assertTrue(glob.globmatch(x + '(a|B', x + '(a|B', flags=flags))
            self.assertFalse(glob.globmatch(x + '(a|B', 'B', flags=flags))

    def test_trailing_newline_names(self):
        """Test that a trailing newline in a name is not treated as the end of the path."""

        flags = self.flags | glob.FORCEUNIX
        for name in ('.\n', '..\n', 'd/.\n', 'd/..\n', '.\n/x', '..\n/x'):
            for extra in (glob.DOTMATCH, glob.DOTMATCH | glob.NODOTDIR):
                with self.subTest(name=name, extra=extra):
                    pattern = '*/*' if '/' in name else '*'
                    self.assertTrue(glob.globmatch(name, pattern, flags=flags | extra))
                    self.assertTrue(glob.globmatch(name, '**', flags=flags | extra))
                    self.assertTrue(glob.globmatch(name.encode(), pattern.encode(), flags=flags | extra))
        self.assertTrue(glob.globmatch('d/test.py\n', 'd/!(*.py)', flags=flags))
        self.assertTrue(glob.globmatch('test.py\n', '!(*.py)', flags=flags | glob.MATCHBASE))
        self.assertFalse(glob.globmatch('d/test.py', 'd/!(*.py)', flags=flags))
        self.assertFalse(glob.globmatch('d/test.py\n', 'd/*.py', flags=flags))

    def test_nodir_newline(self):
        """Test that `NODIR` recognizes a directory if its path contains a newline."""

        for flag in (glob.FORCEUNIX, glob.FORCEWIN):
            flags = glob.GLOBSTAR | glob.DOTMATCH | glob.NODIR | flag
            for name, expected in (
                ('a\n', True),
                ('a\nb', True),
                ('a\nb/c', True),
                ('a\n/', False),
                ('a\nb/', False),
                ('a\nb/c/', False),
                ('a\nb/.', False),
                ('a\nb/..', False),
                ('a\nb/.\n', True)
            ):
                with self.subTest(name=name, flag=flag):
                    self.assertEqual(glob.globmatch(name, '**', flags=flags), expected)
                    self.assertEqual(glob.globmatch(name.encode(), b'**', flags=flags), expected)

    def test_translate_trailing_newline(self):
        """Test that translated patterns do not ignore a trailing newline when used with `match`."""

        for pattern in ('*.py', 'test.py', '**/*.py', '!(a)y'):
            with self.subTest(pattern=pattern):
                regex = re.compile(glob.translate(pattern, flags=self.flags | glob.FORCEUNIX | glob.EXTGLOB)[0][0])
                self.assertIsNotNone(regex.match('test.py'))
                self.assertIsNone(regex.match('test.py\n'))

    def test_empty_pattern_lists(self):
        """Test empty pattern lists."""

        self.assertFalse(glob.globmatch('test', []))
        self.assertEqual(glob.globfilter(['test'], []), [])

    def test_windows_drives(self):
        """Test windows drives."""

        flags = self.flags
        flags |= glob.FORCEWIN

        self.assertTrue(
            glob.globmatch(
                '//?/c:/somepath/to/match/file.txt',
                '//?/c:/**/*.txt',
                flags=flags
            )
        )

        self.assertTrue(
            glob.globmatch(
                'c:/somepath/to/match/file.txt',
                'c:/**/*.txt',
                flags=flags
            )
        )

    def test_glob_parsing_win(self):
        """Test windows style glob parsing."""

        flags = self.flags
        flags |= glob.FORCEWIN

        _wcparse._compile.cache_clear()

        self.assertTrue(
            glob.globmatch(
                'some/name/with/named/file/test.py',
                '**/named/file/*.py',
                flags=flags
            )
        )
        self.assertTrue(
            glob.globmatch(
                'some/name/with/na[/]med/file/test.py',
                '**/na[/]med/file/*.py',
                flags=flags
            )
        )
        self.assertTrue(
            glob.globmatch(
                'some/name/with/na[/]med\\/file/test.py',
                '**/na[/]med\\/file/*.py',
                flags=flags
            )
        )
        self.assertTrue(
            glob.globmatch(
                'some/name/with/na[\\]med/file/test.py',
                R'**/na[\\]med/file/*.py',
                flags=flags | glob.R
            )
        )
        self.assertTrue(
            glob.globmatch(
                'some\\name\\with\\na[\\]med\\file\\test.py',
                R'**/na[\\]med/file/*.py',
                flags=flags | glob.R
            )
        )
        self.assertTrue(
            glob.globmatch(
                'some\\name\\with\\na[\\]med\\file*.py',
                R'**\\na[\\]med\\file\*.py',
                flags=flags | glob.R
            )
        )
        self.assertTrue(
            glob.globmatch(
                'some\\name\\with\\na[\\]med\\file\\test.py',
                R'**\\na[\\]m\ed\\file\\*.py',
                flags=flags | glob.R
            )
        )
        self.assertTrue(
            glob.globmatch(
                'some\\name\\with\\na[\\]med\\\\file\\test.py',
                R'**\\na[\\]m\ed\\/file\\*.py',
                flags=flags | glob.R
            )
        )
        self.assertTrue(
            glob.globmatch(
                'some\\name\\with\\na[\\\\]med\\\\file\\test.py',
                R'**\\na[\/]m\ed\/file\\*.py',
                flags=flags | glob.R
            )
        )

    def test_glob_translate_no_dir(self):
        """Test that an additional pattern is injected in translate."""

        pos, neg = glob.translate('**', flags=glob.G)
        self.assertEqual(1, len(pos))
        self.assertEqual(0, len(neg))

        pos, neg = glob.translate('**', flags=glob.G | glob.O)
        self.assertEqual(1, len(pos))
        self.assertEqual(1, len(neg))

        pos, neg = glob.translate(b'**', flags=glob.G)
        self.assertEqual(1, len(pos))
        self.assertEqual(0, len(neg))

        pos, neg = glob.translate(b'**', flags=glob.G | glob.O)
        self.assertEqual(1, len(pos))
        self.assertEqual(1, len(neg))

    def test_capture_groups(self):
        """Test capture groups."""

        gpat = glob.translate("test/@(this)/+(many)/?(meh)*(!)/!(not this)@(.md)", flags=glob.E | glob.TC)
        pat = re.compile(gpat[0][0])
        match = pat.match(os.path.normpath('test/this/manymanymany/meh!!!!!/okay.md'))
        self.assertEqual(('this', 'manymanymany', 'meh', '!!!!!', 'okay', '.md'), match.groups())

    def test_nested_capture_groups(self):
        """Test nested capture groups."""

        gpat = glob.translate("@(file)@(+([[:digit:]]))@(.*)", flags=glob.E | glob.TC | glob.TC)
        pat = re.compile(gpat[0][0])
        match = pat.match('file33.test.txt')
        self.assertEqual(('file', '33', '33', '.test.txt'), match.groups())

    def test_list_groups(self):
        """Test capture groups with lists."""

        gpat = glob.translate("+(f|i|l|e)+([[:digit:]])@(.*)", flags=glob.E | glob.TC)
        pat = re.compile(gpat[0][0])
        match = pat.match('file33.test.txt')
        self.assertEqual(('file', '33', '.test.txt'), match.groups())

    def test_glob_translate(self):
        """Test glob translation."""

        flags = self.flags
        flags |= glob.FORCEUNIX

        value = (
            [
                '^(?s:(?:(?!(?:[/]|^)\\.).)*?(?:^|(?<![/])[/]+)' +
                '(?![/.])[\x00-\x7f][/]+stuff[/]+(?=[^/.])[^/]*?[/]*?)\\Z'
            ],
            []
        )

        self.assertEqual(
            glob.translate('**/[[:ascii:]]/stuff/*', flags=flags),
            value
        )

    def test_collapse_trailing_stars(self):
        """Collapse trailing stars."""

        flags = self.flags
        flags |= glob.FORCEUNIX

        value = (
            ['^(?s:(?>(?=[^/.]|(?<=^)\\Z)[^/]*?test)[^/]*?[/]*?)\\Z'],
            []
        )
        self.assertEqual(
            glob.translate('****test****', flags=flags),
            value
        )

    def test_atomic_stars_inverse_with_separator(self):
        """Test that atomic stars do not break `!(...)` groups when followed by a path separator."""

        flags = self.flags | glob.FORCEUNIX

        for pattern, path in (
            ('*!(a)*b*c/d', 'xbyc/d'),
            ('*!(a)*b*c/d', 'xyb c/d'),
            ('*!(a)b*c/d', 'xbyc/d'),
            ('!(a)*b*c/d', 'xbyc/d'),
            ('*!(a)*b*c*d/x', 'xbycd/x')
        ):
            with self.subTest(pattern=pattern, path=path):
                self.assertTrue(glob.globmatch(path, pattern, flags=flags))

        self.assertFalse(glob.globmatch('xbyc/e', '*!(a)*b*c/d', flags=flags))
        self.assertFalse(glob.globmatch('xyc/d', '*!(a)*b*c/d', flags=flags))

    def test_atomic_stars_variable_length_groups(self):
        """Test that atomic stars are not applied to segments containing variable length extended groups."""

        flags = self.flags | glob.FORCEUNIX

        for pattern, path in (
            ('*@(abcd|b)*c*', 'abcd'),
            ('*?(ab)*b*', 'ab'),
            ('*+(ab|a)*b*', 'ab'),
            ('*@(abcd|b)*c*/d', 'abcd/d'),
            ('*?(ab)*b*/d', 'ab/d'),
            ('*(ab)*b*c*', 'abc'),
            ('**?(ab)*b**', 'ab')
        ):
            with self.subTest(pattern=pattern, path=path):
                self.assertTrue(glob.globmatch(path, pattern, flags=flags))

        self.assertFalse(glob.globmatch('abcd', '*@(abcd|b)*e*', flags=flags))

    def test_atomic_stars_translate_with_extglob(self):
        """Test that segments with extended groups of variable length are not made atomic."""

        flags = self.flags | glob.FORCEUNIX | glob.NEGATE

        def translate(pattern):
            return glob.translate(pattern, flags=flags)[0][0]

        # The first segment contains a group of variable length, so it is left alone (the leading star is where the
        # atomic group would begin), but the following segment is still atomic.
        for pattern in ('*@(abcd|b)*c*', '*x?(ab)y*b*', '*+(ab|a)*b*', '*!(a)*b*c'):
            with self.subTest(pattern=pattern):
                regex = translate(pattern)
                self.assertNotIn('(?>(?=', regex)
                self.assertIn('(?>[^/]*?', regex)

        # Extended group before the first star or after the last star does not matter.
        self.assertEqual(translate('@(a|b)*c*d*e').count('(?>'), 2)
        self.assertEqual(translate('*c*d*e@(a|b)').count('(?>'), 2)

        # Segments without extended groups are still atomic, even if another segment has one.
        self.assertEqual(translate('*a*@(b|cc)*d*e').count('(?>'), 2)
        self.assertIn('(?>(?=', translate('*a*b*@(b|cc)*d*e'))

        # Stars inside extended groups are never atomic.
        self.assertNotIn('(?>', translate('@(*a*b*c)'))

    def test_atomic_stars_extglob_equivalence(self):
        """Test patterns with extended groups produce the same results as the unoptimized expression."""

        flags = self.flags | glob.FORCEUNIX

        # These are only expected to behave as the plain regular expression would.
        for pattern, path, expected in (
            ('a*@(b|c)*d*e', 'abxdyze', True),
            ('a*@(b|c)*d*e', 'axxdyze', False),
            ('*a*!(b)*c*d', 'xaybzcwd', True),
            ('*+(a)*+(b)*c', 'aabbc', True),
        ):
            with self.subTest(pattern=pattern, path=path):
                self.assertEqual(glob.globmatch(path, pattern, flags=flags), expected)

    def test_atomic_stars_translate_with_fixed_width_groups(self):
        """Test that `@` groups that always match the same number of characters do not prevent atomic stars."""

        flags = self.flags | glob.FORCEUNIX

        def translate(pattern):
            return glob.translate(pattern, flags=flags)[0][0]

        for pattern in (
            '*@(a|b)*@(a|b)*c',
            '*@(ab|cd)*b*c',
            '*@(a|@(b|c))*b*c',
            '*@(?[ab]|\\a.)*b*c',
            '*x@(a|b)y*b*c'
        ):
            with self.subTest(pattern=pattern):
                self.assertIn('(?>(?=', translate(pattern))

        for pattern in (
            '*@(a|aa)*b*c',
            '*@(a|)*b*c',
            '*@(a|*)*b*c',
            '*@(a|?(b))*b*c',
            '*@(a|+(b))*b*c',
            '*@(a|!(b))*b*c',
            '*@(a|b/c)*b*c'
        ):
            with self.subTest(pattern=pattern):
                self.assertNotIn('(?>(?=', translate(pattern))

    def test_atomic_stars_fixed_width_groups_equivalence(self):
        """Test patterns with fixed width groups match and capture the same as the unoptimized expression."""

        flags = self.flags | glob.FORCEUNIX
        paths = [''.join(p) for n in range(8) for p in itertools.product('ab.', repeat=n)]

        def result(regex, path):
            m = regex.match(path)
            return None if m is None else (m.span(), m.groups())

        for pattern in (
            '*@(a|b)*@(a|b)*b',
            '*@(ab|ba)*a*b',
            '*@(a|@(b|.))a*@(?b|a[!a])*',
            'a*@(\\.|b)?*@(a)*a'
        ):
            for extra in (0, glob.DOTGLOB, _wcparse.CAPTURE):
                with self.subTest(pattern=pattern, flags=extra):
                    regex = glob.translate(pattern, flags=flags | extra)[0][0]
                    self.assertIn('(?>', regex)
                    atomic = re.compile(regex)
                    plain = re.compile(regex.replace('(?>', '(?:'))
                    self.assertEqual([p for p in paths if result(atomic, p) != result(plain, p)], [])

    def test_atomic_stars_translate_with_repeated_groups(self):
        """Test that a `+` group next to a star only has to match once, if every repeat has the same length."""

        flags = self.flags | glob.FORCEUNIX

        def translate(pattern, extra=0):
            return glob.translate(pattern, flags=flags | extra)[0][0]

        # A star before or after the group can match the other repeats
        for pattern in ('*+(a)*+(a)*c', '*+(a|b)*b*c', '*+(ab|cd)x*b*c', '*x+(a)*b*c', '*x+(@(a|b)c)*b*c'):
            with self.subTest(pattern=pattern):
                regex = translate(pattern)
                self.assertIn('(?>(?=', regex)
                self.assertNotIn(')+', regex)

        self.assertNotIn(')+', translate('+(a)*c'))

        # There is no star next to the group, the repeats differ in length, or one holds a separator
        for pattern in ('*x+(a)y*b*c', '*+(a|aa)*b*c', '*+(a|)*b*c', '*+(a|*)*b*c', '*+(a/b)*b*c', 'x+(a)y*c'):
            with self.subTest(pattern=pattern):
                regex = translate(pattern)
                self.assertNotIn('(?>(?=', regex)
                self.assertIn(')+', regex)

        # What is captured must not change
        self.assertIn(')+', translate('*+(a)*b*c', _wcparse.CAPTURE))
        self.assertEqual(re.match(translate('x*+(a)', _wcparse.CAPTURE), 'xaaa').groups(), ('aaa',))

    def test_atomic_stars_repeated_groups_equivalence(self):
        """Test patterns with repeated groups match the same as when every repeat is kept."""

        flags = self.flags | glob.FORCEUNIX
        paths = [''.join(p) for n in range(8) for p in itertools.product('ab./', repeat=n)]

        for pattern in (
            '*+(a)*+(a)*b',
            '*+(ab|ba)*a',
            '+(a|.)*+(b|.)*',
            'a*+(\\.)a*+([!a])*',
            '*b+(a)*/+(.)*+(a)'
        ):
            for extra in (0, glob.DOTGLOB):
                with self.subTest(pattern=pattern, flags=extra):
                    regex = glob.translate(pattern, flags=flags | extra)[0][0]
                    self.assertNotIn(')+', regex)
                    once = re.compile(regex)
                    # Every repeat is kept when capturing
                    repeated = re.compile(glob.translate(pattern, flags=flags | extra | _wcparse.CAPTURE)[0][0])
                    self.assertEqual([p for p in paths if bool(once.match(p)) != bool(repeated.match(p))], [])

    def test_atomic_stars_translate_with_dropped_groups(self):
        """Test that `*` and `?` groups next to a star are dropped, as the star can match whatever they would."""

        flags = self.flags | glob.FORCEUNIX

        def translate(pattern, extra=0):
            return glob.translate(pattern, flags=flags | extra)[0][0]

        def dropped(regex):
            return ')*' not in regex and ')?' not in regex

        for pattern in (
            '**(a)**(a)*c',
            '*?(a)*?(a)*c',
            '**(a|aa)*b*c',
            '*x?(a)*b*c',
            '*?(a)x*b*c',
            '*?(a)?(b)*b*c',
            # A group that can match a leading dot is not at the start of the name after a star
            '*x?(.a)*b*c'
        ):
            with self.subTest(pattern=pattern):
                regex = translate(pattern)
                self.assertTrue(dropped(regex), regex)
                self.assertIn('(?>(?=', regex)

        # Before a star, a group that can match a leading dot is kept, as the star cannot match one
        for pattern in ('?(.a)*c', 'x*/*(.a)*c', '*x?(a)y*b*c'):
            with self.subTest(pattern=pattern):
                self.assertFalse(dropped(translate(pattern)))

        self.assertTrue(dropped(translate('?(.a)*c', glob.DOTGLOB)))
        self.assertTrue(glob.globmatch('.abc', '?(.a)*c', flags=flags))

        # What is captured must not change
        self.assertFalse(dropped(translate('**(a)*b*c', _wcparse.CAPTURE)))
        self.assertEqual(re.match(translate('x**(a)', _wcparse.CAPTURE), 'xaaa').groups(), ('aaa',))

    def test_atomic_stars_dropped_groups_equivalence(self):
        """Test patterns with dropped groups match the same as when the groups are kept."""

        flags = self.flags | glob.FORCEUNIX
        paths = [''.join(p) for n in range(8) for p in itertools.product('ab./', repeat=n)]

        for pattern in (
            '**(a)**(a)*b',
            '*?(ab|a)*a',
            '*(.a)*b',
            '?(.)*(a)*',
            'a*?(.)a**(.b|a)*',
            '*b?(.a)*/*(.)*a',
            '?(a)*?(.a)*/?(.)*'
        ):
            for extra in (0, glob.DOTGLOB):
                with self.subTest(pattern=pattern, flags=extra):
                    regex = glob.translate(pattern, flags=flags | extra)[0][0]
                    reduced = re.compile(regex)
                    # Every group is kept when capturing
                    capture = glob.translate(pattern, flags=flags | extra | _wcparse.CAPTURE)[0][0]
                    self.assertNotEqual(regex, capture)
                    kept = re.compile(capture)
                    self.assertEqual([p for p in paths if bool(reduced.match(p)) != bool(kept.match(p))], [])

    def test_atomic_stars_number_ranges(self):
        """Test that atomic stars do not cause lost matches with number ranges in paths."""

        flags = self.flags | glob.FORCEUNIX | glob.NUMRANGE

        for pattern, path, expected in (
            ('*<5->*0', '100', True),
            ('x/*<5->*0/y', 'x/100/y', True),
            ('**/*<5->*0', 'a/b/100', True),
            ('*<5->*0/*<5->*0', '100/100', True),
            ('*<5->*0', '40', False),
            ('*<5->*0', '10/0', False)
        ):
            with self.subTest(pattern=pattern, path=path):
                self.assertEqual(glob.globmatch(path, pattern, flags=flags), expected)

    def test_atomic_stars_translate_with_number_ranges(self):
        """Test that segments with number ranges are atomic, which needs the shortest number to be tried first."""

        flags = self.flags | glob.FORCEUNIX | glob.NUMRANGE

        for pattern in ('*<5->*a*b', '*<->*a*b', '*a<5->*b*c', '*<5-20>*a*b', '*<-20>*a*b'):
            with self.subTest(pattern=pattern):
                self.assertEqual(glob.translate(pattern, flags=flags)[0][0].count('(?>'), 2)

        # A range with no upper bound must not be greedy
        self.assertIn('[1-9][0-9]{1,}?', glob.translate('<5->', flags=flags)[0][0])

        # The text before the first star of a component is atomic if it has a number range
        for pattern, count in (
            ('<0->*<0->.log', 1),
            ('a?<1-5>*x', 1),
            ('a/<0->*<0->.log', 1),
            ('<1-5>/<0->*<0->/b*c', 1),
            ('<0->*<0->*.log', 2),
            ('<0->.log', 0),
            ('a*<0->.log', 0),
            ('<0-><0->', 0)
        ):
            with self.subTest(pattern=pattern):
                self.assertEqual(glob.translate(pattern, flags=flags)[0][0].count('(?>'), count)

        # The atomic group starts after the path separator
        self.assertIn('[/]+(?>0*?', glob.translate('a/<0->*', flags=flags)[0][0])

        # Not if the text also has an extended group of variable length
        flags |= glob.EXTGLOB
        for pattern in ('<0->@(a|bb)*x', '!(a)<0->*x', '+(a)<0->*x'):
            with self.subTest(pattern=pattern):
                self.assertNotIn('(?>', glob.translate(pattern, flags=flags)[0][0])
        self.assertEqual(glob.translate('@(a|b)<0->*x', flags=flags)[0][0].count('(?>'), 1)

    def test_atomic_stars_number_ranges_equivalence(self):
        """Test patterns with number ranges produce the same results as the unoptimized expression."""

        flags = self.flags | glob.FORCEUNIX | glob.NUMRANGE
        paths = [''.join(p) for n in range(7) for p in itertools.product('015a', repeat=n)]

        for pattern in (
            '*<5->*0',
            '*<->0*0*',
            '*a<10->1*1',
            '*<1->?*<->*1',
            '*0*<5->*0*<5-10>*a',
            '*<5-100>*0*<-10>?*1',
            '<0->*<0->0',
            '<0-><5-5>*',
            '<1-><1->*1*<5->',
            '0<5-10>?*<->',
            'a<10->*1',
            '<-10>0*<0-5>a'
        ):
            with self.subTest(pattern=pattern):
                regex = glob.translate(pattern, flags=flags)[0][0]
                atomic = re.compile(regex)
                plain = re.compile(regex.replace('(?>', '(?:'))
                self.assertEqual([p for p in paths if bool(atomic.match(p)) != bool(plain.match(p))], [])

    def test_empty_component_guard_translate(self):
        """Test that a name at the start of a path component requires a character, unless the path is empty."""

        flags = self.flags | glob.FORCEUNIX | glob.EXTGLOB
        first = '(?=[^/]|(?<=^)\\Z)'
        other = '(?=[^/])'

        def translate(pattern, extra=0):
            return glob.translate(pattern, flags=flags | extra)[0][0]

        # The group that starts the first path component can match an empty path
        for pattern in ('*(a)', '?(a)', '@(a|)', '+(a)', '*(a)/x', '@(a|?(b))', '?(a)?(b)', '+(a)*(b)'):
            with self.subTest(pattern=pattern):
                for extra in (0, glob.CAPTURE, glob.DOTMATCH):
                    regex = translate(pattern, extra)
                    self.assertEqual(regex.count(first), 1)
                    self.assertEqual(regex.count(other), 0)
                win = glob.translate(pattern, flags=self.flags | glob.EXTGLOB | glob.FORCEWIN)[0][0]
                self.assertEqual(win.count(r'(?=[^\\/]|(?<=^)\Z)'), 1)

        # A group that starts a later path component cannot, as there is at least a separator before it, and neither
        # can one after a `globstar`, or one when the pattern is matched against the base name of a path
        for pattern in ('src/*(a)', 'src/*(a)/x', '**/?(a)', 'a/@(b|)', '**/*(a)/x', '/*(a)'):
            with self.subTest(pattern=pattern):
                regex = translate(pattern)
                self.assertEqual(regex.count(first), 0)
                self.assertEqual(regex.count(other), 1)
        regex = translate('*(a)', glob.MATCHBASE)
        self.assertEqual((regex.count(first), regex.count(other)), (0, 1))
        regex = translate('*(a)/*(a)')
        self.assertEqual((regex.count(first), regex.count(other)), (1, 1))

        # Not at the start of a path component, or an inverse group, which is a star
        for pattern in ('a*(b)', 'src/a?(b)', 'src/!(a)', '**/!(a)'):
            with self.subTest(pattern=pattern):
                self.assertNotIn(first, translate(pattern))
        self.assertIn('(?=[^/.]|(?<=^)\\Z)', translate('!(a)'))
        self.assertNotIn('(?<=^)\\Z', translate('src/!(a)'))

        # Stars follow the same rules
        for pattern in ('*', '*.py', '*a*b'):
            with self.subTest(pattern=pattern):
                self.assertIn('(?=[^/.]|(?<=^)\\Z)', translate(pattern))
                self.assertIn('(?=[^/]|(?<=^)\\Z)', translate(pattern, glob.DOTMATCH))
        for pattern in ('src/*', '**/*', '/*'):
            with self.subTest(pattern=pattern):
                self.assertNotIn('(?<=^)\\Z', translate(pattern))
        self.assertNotIn('(?<=^)\\Z', translate('*', glob.MATCHBASE))
        self.assertEqual(translate('*/*.py').count('(?<=^)\\Z'), 1)

    def test_atomic_globstars_translate(self):
        """Test that a `globstar` followed by another `globstar` is atomic along with the text between them."""

        flags = self.flags | glob.FORCEUNIX

        def count(pattern, extra=0):
            return glob.translate(pattern, flags=flags | extra)[0][0].count('(?>')

        # The last `globstar` is never atomic, as what follows it may need it to match more.
        self.assertEqual(count('**/src/**/test/**/*.py'), 2)
        self.assertEqual(count('**/src/**/test/**'), 2)
        self.assertEqual(count('**/src/**/test/**/dist/**/*.js'), 3)
        self.assertEqual(count('src/**/test/**/*.py'), 1)
        self.assertEqual(count('**/src/**/*.py'), 1)
        self.assertEqual(count('**/s?c/**/t[e]st/**/*'), 2)
        self.assertEqual(count('a/**/b'), 0)
        self.assertEqual(count('**/src/'), 0)
        self.assertEqual(count('**/src/**/**/test'), 1)

        # Stars and number ranges only match within a path component, so the text between `globstar`s can be atomic.
        self.assertEqual(count('**/src/*/test/**/*.py'), 1)
        self.assertEqual(count('**/src/**/te*st/**/*.py'), 2)
        self.assertEqual(count('**/*/**/*/**'), 2)
        self.assertEqual(count('**/*/**/*/**/*.py'), 2)
        self.assertEqual(count('**/<1-9>/**/x', glob.NUMRANGE), 1)
        self.assertEqual(count('**/a<1-9>b/**/<1-9>/**/x', glob.NUMRANGE), 2)
        self.assertEqual(count('**/<1-9>/**/x'), 1)

        # So do extended glob groups, as they cannot match a path separator.
        self.assertEqual(count('**/@(a|b)/**/c'), 1)
        self.assertEqual(count('**/a/**/@(b|c)'), 1)
        self.assertEqual(count('**/!(a)/**/c'), 1)
        self.assertEqual(count('**/+(a|b)*/**/?(c)/**/d'), 2)
        self.assertEqual(count('**/@(a|[.]b)/**/c'), 1)

        # A `globstar` cannot absorb a hidden name, so it cannot be atomic if what follows it can match one, as a group
        # can with an alternative that starts with a dot. This includes a dot that is escaped, or in a group.
        self.assertEqual(count('**/@(a|.h)/**/x'), 0)
        self.assertEqual(count('**/?(.)a/**/x'), 0)
        self.assertEqual(count('**/@(a|\\.h)/**/x'), 0)
        self.assertEqual(count('**/@(a|@(b|.h))/**/x'), 0)
        self.assertEqual(count('**/a/**/@(b|.c)/**/d/**/x'), 2)
        self.assertEqual(count('**/@(a|b)/**/@(c|.d)/**/x'), 1)

        # With `DOTMATCH` a `globstar` can absorb a hidden name, but not `.` or `..`, which a component of dots followed
        # by a wildcard can match, such as `.*`.
        self.assertEqual(count('**/.*/**/x'), 1)
        self.assertEqual(count('**/.*/**/x', glob.DOTMATCH), 0)
        self.assertEqual(count('**/.?/**/x', glob.DOTMATCH), 0)
        self.assertEqual(count('**/..*/**/x', glob.DOTMATCH), 0)
        self.assertEqual(count('**/\\.*/**/x', glob.DOTMATCH), 0)
        self.assertEqual(count('**/.[a.]/**/x', glob.DOTMATCH), 0)
        self.assertEqual(count('**/.?(a)/**/x', glob.DOTMATCH), 0)
        self.assertEqual(count('**/.a*/**/x', glob.DOTMATCH), 1)
        self.assertEqual(count('**/.a/**/x', glob.DOTMATCH), 1)
        self.assertEqual(count('**/..a/**/x', glob.DOTMATCH), 1)
        self.assertEqual(count('**/[.]*/**/x', glob.DOTMATCH), 1)
        self.assertEqual(count('**/a.*/**/x', glob.DOTMATCH), 1)
        self.assertEqual(count('**/*.*/**/x', glob.DOTMATCH), 2)  # The first star is atomic as well

        # With `NODOTDIR`, a wildcard cannot match `.` or `..` either, so a `globstar` can absorb all that it matches.
        nodot = glob.DOTMATCH | glob.NODOTDIR
        for pattern in (
            '**/.*/**/x', '**/.?/**/x', '**/..*/**/x', '**/\\.*/**/x', '**/.[a.]/**/x', '**/.?(a)/**/x', '**/.a*/**/x'
        ):
            with self.subTest(pattern=pattern):
                self.assertEqual(count(pattern, nodot), 1)
                self.assertEqual(count(pattern, glob.NODOTDIR), 1)

        # A group with an alternative that starts with a dot can be atomic when `DOTMATCH` lets a `globstar` absorb the
        # hidden names it matches, and `NODOTDIR` stops it from matching `.` and `..`.
        for pattern in (
            '**/@(a|.h)/**/x', '**/?(.)a/**/x', '**/@(a|\\.h)/**/x', '**/@(a|@(b|.h))/**/x', '**/@(b|.*)/**/x'
        ):
            with self.subTest(pattern=pattern):
                self.assertEqual(count(pattern, nodot), 1)
                self.assertEqual(count(pattern, glob.NODOTDIR), 0)
                self.assertEqual(count(pattern, glob.DOTMATCH), 0)
        self.assertEqual(count('**/a/**/@(b|.c)/**/d/**/x', nodot), 3)
        self.assertEqual(count('**/@(a|b)/**/@(c|.d)/**/x', nodot), 2)

        # Without `DOTMATCH`, a dot after only groups that can match nothing can start a hidden name, while the same
        # component can match a name that a `globstar` can absorb.
        for pattern in (
            '**/?(a).b/**/x', '**/*(a).b/**/x', '**/?(a)?(b).c/**/x', '**/?(a|b)\\.c/**/x', '**/?(?(a)).b/**/x',
            '**/*(?).b/**/x', '**/c/?(a).b/**/x'
        ):
            with self.subTest(pattern=pattern):
                self.assertEqual(count(pattern), 0)
                self.assertEqual(count(pattern, glob.NODOTDIR), 0)
                self.assertEqual(count(pattern, glob.DOTMATCH), 1)

        # A dot that cannot start a name, or that follows a group that has to match something, does not matter.
        for pattern in (
            '**/a?(b).c/**/x', '**/?(a)b.c/**/x', '**/@(a).b/**/x', '**/+(a).b/**/x', '**/?(a)[.]b/**/x',
            '**/?(a)/.b/**/x', '**/?(a)b/**/.c/**/x'
        ):
            with self.subTest(pattern=pattern):
                self.assertEqual(count(pattern), pattern.count('**') - 1)

        # An escaped dot is a dot, so a component of dots is still tracked.
        for pattern in ('**/.\\.*/**/x', '**/\\.\\.*/**/x', '**/.\\.?(a)/**/x', '**/.\\.@(a|)/**/x'):
            with self.subTest(pattern=pattern):
                self.assertEqual(count(pattern, glob.DOTMATCH), 0)
                self.assertEqual(count(pattern, nodot), 1)
                self.assertEqual(count(pattern), 1)

        # The `globstar`s that are atomic do not wrap the pieces of the text that follows the last one.
        regex = glob.translate('**/src/**/test/**/*.py', flags=flags)[0][0]
        self.assertTrue(regex.endswith('(?:^|(?<![/])[/]+)(?=[^/.])[^/]*?\\.py[/]*?)\\Z'))
        self.assertEqual(regex.count('(?>'), 2)

    def test_atomic_globstars_equivalence(self):
        """Test that atomic `globstar`s match what the same expression without atomic groups does."""

        rng = random.Random(7)
        parts = [
            '**', '**', '**', '***', 'src', 'test', 'a', 's?c', '[!b]st', '.hidden', '*', '*.py', '@(src|a)', 'a*',
            '*a*', '<1-10>', 'a<0-9>', '?*', '+(a/)b', '@(a|.h)', '?(.)a', '+(a|b)', '!(a)*', '!(.h)', '@(a*|b)*', '.*',
            '.?', '..*', '\\.*', '.a*'
        ]
        names = [
            'src', 'test', 'a', 'b.py', '.hidden', 'Src', 'test.py', 'src.x', 'xsrc', '..', '.', 'x', '1', '10', '03',
            '11', 'a5', 'ba', 'ab'
        ]
        patterns = [
            '**/src/**/test/**/*.py',
            '**/src/**/test/**/dist/**/*.js',
            '**/src/**/**/test/**',
            '***/src/**/test/**/*',
            '**/src/***/test/**/*.py',
            '**/*/**/*/**',
            '**/*/**/*/**/*.py',
            '**/src/*/test/**/*.py',
            '**/<1-10>/**/<1-10>/**/x',
            '**/@(src|a)/**/@(test|x.js)/**/*.py',
            '**/@(a|.hidden)/**/x',
            '**/!(a)/**/!(src)/**/x'
        ]
        while len(patterns) < 60:
            patterns.append('/'.join(rng.choice(parts) for _ in range(rng.randint(2, 7))))

        base = glob.GLOBSTAR | glob.EXTGLOB | glob.FORCEUNIX | glob.NUMRANGE
        for flags in (
            base,
            base | glob.DOTMATCH,
            base | glob.NODOTDIR,
            base | glob.DOTMATCH | glob.NODOTDIR,
            base | glob.IGNORECASE,
            base | glob.MATCHBASE,
            base | glob.GLOBSTARLONG | glob.FOLLOW,
            base | glob.REALPATH,
            glob.GLOBSTAR | glob.EXTGLOB | glob.FORCEWIN
        ):
            for pattern in patterns:
                regex = glob.translate(pattern, flags=flags)[0][0]
                atomic = re.compile(regex)
                plain = re.compile(regex.replace('(?>', '(?:'))
                for _ in range(40):
                    path = '/'.join(rng.choice(names) for _ in range(rng.randint(1, 9)))
                    if flags & glob.FORCEWIN:
                        path = path.replace('/', rng.choice(['/', '\\']))
                    with self.subTest(pattern=pattern, path=path, flags=flags):
                        a, b = atomic.match(path), plain.match(path)
                        self.assertEqual(bool(a), bool(b))
                        if a and b:
                            self.assertEqual(a.groups(), b.groups())

    def test_atomic_globstars_equivalence_with_dots(self):
        """Test every short path against patterns where a component may or may not start with a dot."""

        names = ['a', 'b', '.', '..', '.a', 'a.a', '..a', 'x']
        paths = ['/'.join(p) for n in range(2, 5) for p in itertools.product(names, repeat=n)]
        base = self.flags | glob.FORCEUNIX | glob.EXTGLOB

        for flags in (base, base | glob.DOTMATCH, base | glob.NODOTDIR, base | glob.DOTMATCH | glob.NODOTDIR):
            for pattern in (
                '**/?(a).a/**',
                '**/*(a).a/**/x',
                '**/?(a|b)\\.a/**/x',
                '**/?(a)?(b).?/**/x',
                '**/.\\.*/**',
                '**/\\.\\.*/**/x',
                '**/.\\.?(a)/**/x'
            ):
                with self.subTest(pattern=pattern, flags=flags):
                    regex = glob.translate(pattern, flags=flags)[0][0]
                    atomic = re.compile(regex)
                    plain = re.compile(regex.replace('(?>', '(?:'))
                    self.assertEqual([p for p in paths if bool(atomic.match(p)) != bool(plain.match(p))], [])

    def test_atomic_globstars_matches(self):
        """Test that the text between `globstar`s can repeat in a path, and that the match is still found."""

        flags = self.flags | glob.FORCEUNIX

        for pattern, path, expected in (
            ('**/src/**/test/**/*.py', 'src/src/test/test/a.py', True),
            ('**/src/**/test/**/*.py', 'a/src/b/src/c/test/d/test/e/f.py', True),
            ('**/src/**/test/**/*.py', 'test/src/a.py', False),
            ('**/src/**/test/**/*.py', 'src/test/a.txt', False),
            ('**/src/**/test/**/*.py', 'xsrc/test/a.py', False),
            ('**/src/**/test/**/*.py', 'src/xtest/a.py', False),
            ('**/src/**/test/**/*.py', 'src/test/.hidden/a.py', False),
            ('**/src/**/test/**/*.py', 'src/.hidden/test/a.py', False),
            ('**/src/**/test/**/*.py', 'src/.hidden/src/test/a.py', False),
            ('**/src/**/test/**/*.py', 'src/test/src/test/a.py', True),
            ('src/**/test/**/*.py', 'src/a/test/b/c.py', True),
            ('**/s?c/**/t[e]st/**', 'a/src/b/test/c', True),
            ('**/src/**/**/test/**/x', 'src/a/b/test/c/x', True),
            ('**/*/**/*/**', 'a/b/c', True),
            ('**/*/**/*/**', 'a/b', False),
            ('**/*/**/*/**', 'a', False),
            ('**/*/**/*/**', '.a/b/c', False),
            ('**/*/**/*/**', 'a/b/c/d', True),
            ('**/*/**/*/**', 'a/.b/c/d', False),
            ('**/*/**/*/**/*.py', 'a/b/c/d.py', True),
            ('**/*/**/*/**/*.py', 'a/b/c/d.txt', False),
            ('**/src/*/test/**/*.py', 'x/src/a/test/b.py', True),
            ('**/src/*/test/**/*.py', 'src/src/src/test/test/b.py', True),
            ('**/src/*/test/**/*.py', 'src/test/b.py', False),
            ('**/src/*/test/**/*.py', 'src/a/b/test/c.py', False),
            ('**/src/*/test/**/*.py', 'src/.a/test/c.py', False),
            ('**/te*st/**/*x/**/y', 'a/test/b/ax/c/y', True),
            ('**/te*st/**/*x/**/y', 'a/tesst/b/ax/c/tesst/y', True),
            ('**/te*st/**/*x/**/y', 'a/tesst/b/ax/c/tesst/z', False),
            ('**/te*st/**/*x/**/y', 'a/tesst/test/x/y', True),
            ('**/<1-10>/**/<20-30>/**/x', 'a/05/b/25/c/x', True),
            ('**/<1-10>/**/<20-30>/**/x', 'a/11/b/25/c/x', False),
            ('**/<1-10>/**/<20-30>/**/x', 'a/1/1/10/b/30/x', True),
            ('**/<1-10>/**/<20-30>/**/x', '25/1/x', False),
            ('**/@(src|a)/**/@(test|x)/**/y', 'b/a/src/c/x/y', True),
            ('**/@(src|a)/**/@(test|x)/**/y', 'b/a/src/c/z/y', False),
            ('**/@(a|.h)/**/x', 'a/.h/x', True),
            ('**/@(a|.h)/**/x', 'a/b/.h/x', True),
            ('**/@(a|.h)/**/x', 'a/.i/x', False),
            ('**/?(.)a/**/x', 'a/.a/x', True),
            ('**/?(.)a/**/x', 'b/a/x', True),
            ('**/?(.)a/**/x', 'b/.b/a/x', False),
            ('**/+(.|a)b/**/x', 'a/.b/x', True),
            ('**/?(a).git/**/x', 'a.git/.git/x', True),
            ('**/*(a).git/**/x', 'a.git/.git/x', True),
            ('**/?(a|b)?(c)\\.git/**/x', 'a.git/.git/x', True),
            ('**/?(a).git/**/x', '.git/a/x', True),
            ('**/?(a).git/**/x', '.a/.git/x', False),
            ('**/@(a|[.]h)/**/x', 'a/.h/x', False),
            ('**/!(a)/**/!(b)/**/x', 'c/d/x', True),
            ('**/!(a)/**/!(b)/**/x', 'a/b/x', False),
            ('**/!(a)/**/!(b)/**/x', 'a/c/b/x', False),
            ('**/!(a)/**/!(b)/**/x', 'a/c/d/x', True)
        ):
            with self.subTest(pattern=pattern, path=path):
                self.assertEqual(glob.globmatch(path, pattern, flags=flags | glob.NUMRANGE), expected)

        self.assertTrue(glob.globmatch('src/.hidden/test/a.py', '**/src/**/test/**/*.py', flags=flags | glob.DOTMATCH))

        # With `DOTMATCH`, `.*` can match `.` and `..`, which a `globstar` cannot, and hidden names, which it can.
        for pattern, path, expected in (
            ('**/.*/**/x', '.a/./x', True),
            ('**/.*/**/x', '.a/../x', True),
            ('**/.*/**/x', '.a/.b/x', True),
            ('**/.*/**/x', 'a/./x', True),
            ('**/.*/**/x', 'a/b/x', False),
            ('**/.?/**/x', '.a/../x', True),
            ('**/..*/**/x', '.a/../x', True),
            ('**/\\.*/**/x', '.a/./x', True),
            ('**/.\\.*/**/x', '..a/../x', True),
            ('**/\\.\\.*/**/x', '..a/../x', True),
            ('**/.\\.?(a)/**/x', '..a/../x', True),
            ('**/.?(a)/**/x', '.a/./x', True),
            ('**/.a*/**/x', '.ab/./x', False),
            ('**/.a*/**/x', 'a/.ab/x', True),
            ('**/[.]*/**/x', 'a/.b/x', True),
            ('**/@(a|.h)/**/x', 'a/.h/x', True),
            ('**/@(a|.h)/**/x', 'a/./x', False)
        ):
            with self.subTest(pattern=pattern, path=path, dotmatch=True):
                self.assertEqual(glob.globmatch(path, pattern, flags=flags | glob.DOTMATCH), expected)

        # With `NODOTDIR`, wildcards cannot match `.` and `..`, but they still match hidden names a `globstar` absorbs,
        # and a literal `..` still matches.
        for pattern, path, expected in (
            ('**/.*/**/x', '.a/./x', False),
            ('**/.*/**/x', '.a/../x', False),
            ('**/.*/**/x', 'a/./x', False),
            ('**/.*/**/x', './.a/x', False),
            ('**/.*/**/x', '.a/.b/x', True),
            ('**/.*/**/x', '.a/.b/.c/x', True),
            ('**/.*/**/x', 'a/b/x', False),
            ('**/.?/**/x', '.a/../x', False),
            ('**/..*/**/x', '.a/../x', False),
            ('**/\\.*/**/x', '.a/./x', False),
            ('**/.?(a)/**/x', '.a/./x', False),
            ('**/.a*/**/x', 'a/.ab/x', True),
            ('**/@(a|.h)/**/x', 'a/.h/x', True),
            ('**/@(a|.h)/**/x', 'a/./x', False),
            ('**/@(b|.*)/**/x', 'a/../x', False),
            ('**/@(b|.*)/**/x', '.a/.b/x', True),
            ('**/../**/x', 'a/../x', True)
        ):
            with self.subTest(pattern=pattern, path=path, nodotdir=True):
                self.assertEqual(
                    glob.globmatch(path, pattern, flags=flags | glob.DOTMATCH | glob.NODOTDIR), expected
                )

    def test_glob_parsing_nix(self):
        """Test wildcard parsing."""

        flags = self.flags
        flags |= glob.FORCEUNIX

        self.assertTrue(
            glob.globmatch(
                'some/name/with/named/file/test.py',
                '**/named/file/*.py',
                flags=flags
            )
        )
        self.assertTrue(
            glob.globmatch(
                'some/name/with/na[/]med/file/test.py',
                '**/na[/]med/file/*.py',
                flags=flags
            )
        )
        self.assertTrue(
            glob.globmatch(
                'some/name/with/na[/]med\\/file/test.py',
                '**/na[/]med\\\\/file/*.py',
                flags=flags
            )
        )
        self.assertTrue(
            glob.globmatch(
                'some/name/with/na\\med/file/test.py',
                R'**/na[\\]med/file/*.py',
                flags=flags | glob.R
            )
        )
        self.assertTrue(
            glob.globmatch(
                'some/name/with/na[\\/]med\\/file/test.py',
                R'**/na[\\/]med\\/file/*.py',
                flags=flags | glob.R
            )
        )

    def test_glob_translate_real_has_no_positive_default(self):
        """Test that `REALPATH` translations provide a default positive pattern."""

        pos, neg = glob.translate('!this', flags=self.flags)
        self.assertTrue(len(pos) == 0)
        self.assertTrue(len(neg) == 1)

        pos, neg = glob.translate('!this', flags=self.flags | glob.REALPATH)
        self.assertTrue(len(pos) == 0)
        self.assertTrue(len(neg) == 1)

    def test_glob_match_real(self):
        """Test real `globmatch` vs regular `globmatch`."""

        # When there is no context from the file system,
        # `globmatch` can't determine folder with no trailing slash.
        self.assertFalse(glob.globmatch('docs/src', '**/src/**', flags=self.flags))
        self.assertTrue(glob.globmatch('docs/src/', '**/src/**', flags=self.flags))
        self.assertTrue(glob.globmatch('docs/src', '**/src/**', flags=self.flags | glob.REALPATH))
        self.assertTrue(glob.globmatch('docs/src/', '**/src/**', flags=self.flags | glob.REALPATH))

        # Missing files will only match in `globmatch` without context from file system.
        self.assertTrue(glob.globmatch('bad/src/', '**/src/**', flags=self.flags))
        self.assertFalse(glob.globmatch('bad/src/', '**/src/**', flags=self.flags | glob.REALPATH))

    def test_glob_match_real_bytes(self):
        """Test real `globmatch` vs regular `globmatch` with bytes strings."""

        # When there is no context from the file system,
        # `globmatch` can't determine folder with no trailing slash.
        self.assertFalse(glob.globmatch(b'docs/src', b'**/src/**', flags=self.flags))
        self.assertTrue(glob.globmatch(b'docs/src/', b'**/src/**', flags=self.flags))
        self.assertTrue(glob.globmatch(b'docs/src', b'**/src/**', flags=self.flags | glob.REALPATH))
        self.assertTrue(glob.globmatch(b'docs/src/', b'**/src/**', flags=self.flags | glob.REALPATH))

        # Missing files will only match in `globmatch` without context from file system.
        self.assertTrue(glob.globmatch(b'bad/src/', b'**/src/**', flags=self.flags))
        self.assertFalse(glob.globmatch(b'bad/src/', b'**/src/**', flags=self.flags | glob.REALPATH))

    def test_glob_match_real_outside_curdir(self):
        """Test that real `globmatch` will not allow match outside current directory unless using an absolute path."""

        # Let's find something predictable for this cross platform test.
        user_dir = os.path.expanduser('~')
        if user_dir != '~':
            glob_user = glob.escape(user_dir)
            self.assertFalse(glob.globmatch(user_dir, '**', flags=self.flags | glob.REALPATH))
            self.assertTrue(glob.globmatch(user_dir, glob_user + '/**', flags=self.flags | glob.REALPATH))

    def test_glob_integrity_bytes(self):
        """Test glob integrity to exercises the bytes portion of the code."""

        self.assertTrue(
            all(
                glob.globmatch(
                        x, b'!**/*.md', flags=self.flags | glob.SPLIT
                    ) for x in glob.glob(b'!**/*.md', flags=self.flags | glob.SPLIT)
            )
        )

    def test_incomplte_sequence_in_incomplete_extended_group(self):
        """Test that within an incomplete extended group, a complete sequence followed by incomplete sequence works."""

        self.assertTrue(glob.globmatch('@(a[def', '@([abc][def', flags=glob.E))

    def test_glob_integrity(self):
        """`globmatch` must match what glob globs."""

        # Number of slashes is inconsequential
        # Glob really looks at what is in between. Multiple slashes are the same as one separator.
        # UNC mounts are special cases and it matters there.
        self.assertTrue(
            all(
                glob.globmatch(
                        x, '**/../*.{md,py}', flags=self.flags
                    ) for x in glob.glob('**/../*.{md,py}', flags=self.flags)
            )
        )
        self.assertTrue(
            all(
                glob.globmatch(
                        x, './**/./../*.py', flags=self.flags
                    ) for x in glob.glob('./**/./../*.py', flags=self.flags)
            )
        )
        self.assertTrue(
            all(
                glob.globmatch(
                        x, './///**///./../*.py', flags=self.flags
                    ) for x in glob.glob('./**/.//////..////*.py', flags=self.flags)
            )
        )
        self.assertTrue(
            all(
                glob.globmatch(
                        x, '**/docs/**', flags=self.flags
                    ) for x in glob.glob('**/docs/**', flags=self.flags)
            )
        )
        self.assertTrue(
            all(
                glob.globmatch(
                        x, '**/docs/**|!**/*.md', flags=self.flags | glob.SPLIT
                    ) for x in glob.glob('**/docs/**|!**/*.md', flags=self.flags | glob.SPLIT)
            )
        )

        self.assertTrue(
            all(
                glob.globmatch(
                        x, '!**/*.md', flags=self.flags | glob.SPLIT
                    ) for x in glob.glob('!**/*.md', flags=self.flags | glob.SPLIT)
            )
        )
        self.assertFalse(
            all(
                glob.globmatch(
                        x, '**/docs/**|!**/*.md', flags=self.flags | glob.SPLIT
                    ) for x in glob.glob('**/docs/**', flags=self.flags | glob.SPLIT)
            )
        )

    def test_glob_integrity_marked(self):
        """`globmatch` must match what glob globs with marked directories."""

        # Number of slashes is inconsequential
        # Glob really looks at what is in between. Multiple slashes are the same as one separator.
        # UNC mounts are special cases and it matters there.
        self.assertTrue(
            all(
                glob.globmatch(
                        x, '**/docs/**', flags=self.flags | glob.MARK
                    ) for x in glob.glob('**/docs/**', flags=self.flags | glob.MARK)
            )
        )
        self.assertTrue(
            all(
                glob.globmatch(
                        x, '**/docs/**|!**/*.md', flags=self.flags | glob.SPLIT | glob.MARK
                    ) for x in glob.glob('**/docs/**|!**/*.md', flags=self.flags | glob.SPLIT | glob.MARK)
            )
        )

        self.assertTrue(
            all(
                glob.globmatch(
                        x, '!**/*.md', flags=self.flags | glob.SPLIT | glob.MARK
                    ) for x in glob.glob('!**/*.md', flags=self.flags | glob.SPLIT | glob.MARK)
            )
        )
        self.assertFalse(
            all(
                glob.globmatch(
                        x, '**/docs/**|!**/*.md', flags=self.flags | glob.SPLIT | glob.MARK
                    ) for x in glob.glob('**/docs/**', flags=self.flags | glob.SPLIT | glob.MARK)
            )
        )

    def test_glob_integrity_real(self):
        """`globmatch` must match what glob globs against the real file system."""

        # Number of slashes is inconsequential
        # Glob really looks at what is in between. Multiple slashes are the same as one separator.
        # UNC mounts are special cases and it matters there.
        self.assertTrue(
            all(
                glob.globmatch(
                        x, '**/../*.{md,py}', flags=self.flags | glob.REALPATH
                    ) for x in glob.glob('**/../*.{md,py}', flags=self.flags)
            )
        )
        self.assertTrue(
            all(
                glob.globmatch(
                        x, './**/./../*.py', flags=self.flags | glob.REALPATH
                    ) for x in glob.glob('./**/./../*.py', flags=self.flags)
            )
        )
        self.assertTrue(
            all(
                glob.globmatch(
                        x, './///**///./../*.py', flags=self.flags | glob.REALPATH
                    ) for x in glob.glob('./**/.//////..////*.py', flags=self.flags)
            )
        )
        self.assertTrue(
            all(
                glob.globmatch(
                        x, '**/docs/**', flags=self.flags | glob.REALPATH
                    ) for x in glob.glob('**/docs/**', flags=self.flags)
            )
        )
        self.assertTrue(
            all(
                glob.globmatch(
                        x, '**/docs/**|!**/*.md', flags=self.flags | glob.SPLIT | glob.REALPATH
                    ) for x in glob.glob('**/docs/**|!**/*.md', flags=self.flags | glob.SPLIT)
            )
        )
        self.assertTrue(
            all(
                glob.globmatch(
                        x, '!**/*.md', flags=self.flags | glob.SPLIT | glob.REALPATH
                    ) for x in glob.glob('!**/*.md', flags=self.flags | glob.SPLIT)
            )
        )
        self.assertFalse(
            all(
                glob.globmatch(
                        x, '**/docs/**|!**/*.md', flags=self.flags | glob.SPLIT | glob.REALPATH
                    ) for x in glob.glob('**/docs/**', flags=self.flags | glob.SPLIT)
            )
        )

    def test_glob_integrity_real_marked(self):
        """`globmatch` must match what glob globs against the real file system and marked directories."""

        # Number of slashes is inconsequential
        # Glob really looks at what is in between. Multiple slashes are the same as one separator.
        # UNC mounts are special cases and it matters there.
        self.assertTrue(
            all(
                glob.globmatch(
                        x, '**/docs/**', flags=self.flags | glob.REALPATH | glob.MARK
                    ) for x in glob.glob('**/docs/**', flags=self.flags | glob.MARK)
            )
        )
        self.assertTrue(
            all(
                glob.globmatch(
                        x, '**/docs/**|!**/*.md', flags=self.flags | glob.SPLIT | glob.REALPATH | glob.MARK
                    ) for x in glob.glob('**/docs/**|!**/*.md', flags=self.flags | glob.SPLIT | glob.MARK)
            )
        )
        self.assertTrue(
            all(
                glob.globmatch(
                        x, '!**/*.md', flags=self.flags | glob.SPLIT | glob.REALPATH | glob.MARK
                    ) for x in glob.glob('!**/*.md', flags=self.flags | glob.SPLIT | glob.MARK)
            )
        )
        self.assertFalse(
            all(
                glob.globmatch(
                        x, '**/docs/**|!**/*.md', flags=self.flags | glob.SPLIT | glob.REALPATH | glob.MARK
                    ) for x in glob.glob('**/docs/**', flags=self.flags | glob.SPLIT | glob.MARK)
            )
        )

    @unittest.skipUnless(sys.platform.startswith('win'), "Windows specific test")
    def test_glob_match_real_ignore_forceunix(self):
        """Ignore `FORCEUNIX` when using `globmatch` real."""

        self.assertTrue(glob.globmatch('docs/', '**/DOCS/**', flags=self.flags | glob.REALPATH | glob.FORCEUNIX))

    @unittest.skipUnless(not sys.platform.startswith('win'), "Non Windows test")
    def test_glob_match_real_ignore_forcewin(self):
        """Ignore `FORCEWIN` when using `globmatch` real."""

        self.assertFalse(glob.globmatch('docs/', '**/DOCS/**', flags=self.flags | glob.REALPATH | glob.FORCEWIN))
        self.assertTrue(
            glob.globmatch('docs/', '**/DOCS/**', flags=self.flags | glob.REALPATH | glob.FORCEWIN | glob.I)
        )

    def test_glob_match_ignore_forcewin_forceunix(self):
        """Ignore `FORCEUNIX` and `FORCEWIN` when both are used."""

        if sys.platform.startswith('win'):
            self.assertTrue(glob.globmatch('docs/', '**/DOCS/**', flags=self.flags | glob.FORCEWIN | glob.FORCEUNIX))
        else:
            self.assertFalse(glob.globmatch('docs/', '**/DOCS/**', flags=self.flags | glob.FORCEWIN | glob.FORCEUNIX))
            self.assertTrue(glob.globmatch('docs/', '**/docs/**', flags=self.flags | glob.FORCEWIN | glob.FORCEUNIX))

    def test_root_dir(self):
        """Test root directory with `globmatch`."""

        self.assertFalse(glob.globmatch('markdown', 'markdown', flags=glob.REALPATH))
        self.assertTrue(glob.globmatch('markdown', 'markdown', flags=glob.REALPATH, root_dir='docs/src'))

    def test_match_root_dir_pathlib(self):
        """Test root directory with `globmatch` using `pathlib`."""

        from wcmatch import pathlib

        self.assertFalse(glob.globmatch(pathlib.Path('markdown'), 'markdown', flags=glob.REALPATH))
        self.assertTrue(
            glob.globmatch(pathlib.Path('markdown'), 'markdown', flags=glob.REALPATH, root_dir=pathlib.Path('docs/src'))
        )

    def test_match_pathlib_str_bytes(self):
        """Test that mismatch type of `pathlib` and `bytes` asserts."""

        from wcmatch import pathlib

        with self.assertRaises(TypeError):
            glob.globmatch(pathlib.Path('markdown'), b'markdown')

    def test_match_str_bytes(self):
        """Test that mismatch type of `str` and `bytes` asserts."""

        with self.assertRaises(TypeError):
            glob.globmatch('markdown', b'markdown')

    def test_match_bytes_pathlib_str_realpath(self):
        """Test that mismatch type of `pathlib` and bytes asserts."""

        from wcmatch import pathlib

        with self.assertRaises(TypeError):
            glob.globmatch(
                pathlib.Path('markdown'),
                b'markdown', flags=glob.REALPATH
            )

    def test_match_bytes_root_dir_pathlib_realpath(self):
        """Test that mismatch type of root directory `pathlib` and `bytes` asserts."""

        from wcmatch import pathlib

        with self.assertRaises(TypeError):
            glob.globmatch(
                b'markdown',
                b'markdown',
                flags=glob.REALPATH,
                root_dir=pathlib.Path('.')
            )

    def test_match_bytes_root_dir_str_realpath(self):
        """Test that mismatch type of root directory `pathlib` and `bytes` asserts."""

        with self.assertRaises(TypeError):
            glob.globmatch(
                b'markdown',
                b'markdown',
                flags=glob.REALPATH,
                root_dir='.'
            )

    def test_match_str_root_dir_bytes_realpath(self):
        """Test that mismatch type of root directory of `bytes` and `str` asserts."""

        with self.assertRaises(TypeError):
            glob.globmatch(
                'markdown',
                'markdown',
                flags=glob.REALPATH,
                root_dir=b'.'
            )

    def test_filter_root_dir_pathlib(self):
        """Test root directory with `globfilter`."""

        from wcmatch import pathlib

        results = glob.globfilter(
            [pathlib.Path('markdown')],
            'markdown',
            flags=glob.REALPATH,
            root_dir=pathlib.Path('docs/src')
        )

        self.assertTrue(all(isinstance(result, pathlib.Path) for result in results))

    def test_filter_root_dir_pathlib_bytes(self):
        """Test root directory with `globfilter`."""

        from wcmatch import pathlib

        with self.assertRaises(TypeError):
            glob.globfilter(
                [pathlib.Path('markdown')],
                b'markdown',
                flags=glob.REALPATH,
                root_dir=pathlib.Path('docs/src')
            )


@skip_unless_symlink
class TestGlobmatchSymlink(_TestGlobmatch):
    """Test symlinks."""

    def mksymlink(self, original, link):
        """Make symlink."""

        if not os.path.lexists(link):
            os.symlink(original, link)

    def setUp(self):
        """Setup."""

        self.tempdir = TESTFN + "_dir"
        self.mktemp('.hidden', 'a.txt')
        self.mktemp('.hidden', 'b.file')
        self.mktemp('.hidden_file')
        self.mktemp('a.txt')
        self.mktemp('b.file')
        self.mktemp('c.txt.bak')
        self.can_symlink = can_symlink()
        if self.can_symlink:
            self.mksymlink('.hidden', self.norm('sym1'))
            self.mksymlink(os.path.join('.hidden', 'a.txt'), self.norm('sym2'))

        self.default_flags = glob.G | glob.P | glob.B

    def test_globmatch_symlink(self):
        """Test `globmatch` with symlinks."""

        self.assertFalse(glob.globmatch(self.tempdir + '/sym1/a.txt', '**/*.txt}', flags=self.default_flags))
        self.assertTrue(glob.globmatch(self.tempdir + '/a.txt', '**/*.txt', flags=self.default_flags))
        self.assertTrue(glob.globmatch(self.tempdir + '/sym1/', '**', flags=self.default_flags))

    def test_globmatch_follow_symlink(self):
        """Test `globmatch` with symlinks that we follow."""

        self.assertTrue(glob.globmatch(self.tempdir + '/sym1/a.txt', '**/*.txt', flags=self.default_flags | glob.L))
        self.assertTrue(glob.globmatch(self.tempdir + '/a.txt', '**/*.txt', flags=self.default_flags | glob.L))
        self.assertTrue(glob.globmatch(self.tempdir + '/sym1/', '**', flags=self.default_flags))

    def test_globmatch_trigger_symlink_cache(self):
        """Use a pattern that exercises the symlink cache."""

        self.assertFalse(glob.globmatch(self.tempdir + '/sym1/a.txt', '**/{*.txt,*.t*}', flags=self.default_flags))

    def test_globmatch_multiple_globstars(self):
        """Check symlinks in each `globstar` relative to its own prefix."""

        self.mktemp('outer', 'literal', 'target', 'file.txt')
        self.mksymlink('target', self.norm('outer', 'literal', 'link'))
        filename = self.tempdir + '/outer/literal/link/file.txt'
        pattern = '**/literal/**/file.txt'
        self.assertFalse(glob.globmatch(filename, pattern, flags=self.default_flags))
        self.assertTrue(glob.globmatch(filename, pattern, flags=self.default_flags | glob.L))

    def test_globmatch_globstarlong(self):
        """Test `***`."""

        flags = glob.GL | glob.P
        self.assertTrue(glob.globmatch(self.tempdir + '/sym1/a.txt', '***/*.txt', flags=flags))
        self.assertFalse(glob.globmatch(self.tempdir + '/sym1/a.txt', '**/*.txt', flags=flags))

    def test_globmatch_globstarlong_follow(self):
        """Test `***` with `FOLLOW`."""

        flags = glob.GL | glob.P | glob.L
        self.assertTrue(glob.globmatch(self.tempdir + '/sym1/a.txt', '***/*.txt', flags=flags))
        self.assertFalse(glob.globmatch(self.tempdir + '/sym1/a.txt', '**/*.txt', flags=flags))

    def test_globmatch_globstarlong_matchbase(self):
        """Test `***` with `MATCHBASE`."""

        flags = glob.GL | glob.P | glob.X
        self.assertFalse(glob.globmatch(self.tempdir + '/sym1/a.txt', '*.txt', flags=flags))

    def test_globmatch_globstarlong_matchbase_follow(self):
        """Test `***` with `MATCHBASE`."""

        flags = glob.GL | glob.P | glob.X | glob.L
        self.assertTrue(glob.globmatch(self.tempdir + '/sym1/a.txt', '*.txt', flags=flags))


@unittest.skipUnless(os.path.expanduser('~') != '~', "Requires expand user functionality")
class TestTilde(unittest.TestCase):
    """Test tilde cases."""

    def test_tilde_globmatch(self):
        """Test tilde in `globmatch` environment."""

        files = os.listdir(os.path.expanduser('~'))
        gfiles = glob.globfilter(
            glob.glob('~/*', flags=glob.T | glob.D),
            '~/*', flags=glob.T | glob.D | glob.P
        )

        self.assertEqual(len(files), len(gfiles))

    def test_tilde_globmatch_no_realpath(self):
        """Test tilde in `globmatch` environment but with real path disabled."""

        files = os.listdir(os.path.expanduser('~'))
        gfiles = glob.globfilter(
            glob.glob('~/*', flags=glob.T | glob.D),
            '~/*', flags=glob.T | glob.D
        )

        self.assertNotEqual(len(files), len(gfiles))

    def test_tilde_globmatch_no_tilde(self):
        """Test tilde in `globmatch` environment but with tilde disabled."""

        files = os.listdir(os.path.expanduser('~'))
        gfiles = glob.globfilter(
            glob.glob('~/*', flags=glob.T | glob.D),
            '~/*', flags=glob.D | glob.P
        )

        self.assertNotEqual(len(files), len(gfiles))


class TestIsMagic(unittest.TestCase):
    """Test "is magic" logic."""

    def test_default(self):
        """Test default magic."""

        self.assertTrue(glob.is_magic("test*"))
        self.assertTrue(glob.is_magic("test["))
        self.assertTrue(glob.is_magic("test]"))
        self.assertTrue(glob.is_magic("test?"))
        self.assertTrue(glob.is_magic("test\\"))
        self.assertFalse(glob.is_magic("test<"))
        self.assertFalse(glob.is_magic("test>"))

        self.assertFalse(glob.is_magic("test~!()-/|<>{}"))

    def test_extmatch(self):
        """Test extended match magic."""

        self.assertTrue(glob.is_magic("test*", flags=glob.EXTGLOB))
        self.assertTrue(glob.is_magic("test[", flags=glob.EXTGLOB))
        self.assertTrue(glob.is_magic("test]", flags=glob.EXTGLOB))
        self.assertTrue(glob.is_magic("test?", flags=glob.EXTGLOB))
        self.assertTrue(glob.is_magic("test\\", flags=glob.EXTGLOB))
        self.assertTrue(glob.is_magic("test(", flags=glob.EXTGLOB))
        self.assertTrue(glob.is_magic("test)", flags=glob.EXTGLOB))

        self.assertFalse(glob.is_magic("test~!-/|{}<>", flags=glob.EXTGLOB))

    def test_negate(self):
        """Test negate magic."""

        self.assertTrue(glob.is_magic("test*", flags=glob.NEGATE))
        self.assertTrue(glob.is_magic("test[", flags=glob.NEGATE))
        self.assertTrue(glob.is_magic("test]", flags=glob.NEGATE))
        self.assertTrue(glob.is_magic("test?", flags=glob.NEGATE))
        self.assertTrue(glob.is_magic("test\\", flags=glob.NEGATE))
        self.assertTrue(glob.is_magic("test!", flags=glob.NEGATE))

        self.assertFalse(glob.is_magic("test~()-/|{}<>", flags=glob.NEGATE))

    def test_minusnegate(self):
        """Test minus negate magic."""

        self.assertTrue(glob.is_magic("test*", flags=glob.NEGATE | glob.MINUSNEGATE))
        self.assertTrue(glob.is_magic("test[", flags=glob.NEGATE | glob.MINUSNEGATE))
        self.assertTrue(glob.is_magic("test]", flags=glob.NEGATE | glob.MINUSNEGATE))
        self.assertTrue(glob.is_magic("test?", flags=glob.NEGATE | glob.MINUSNEGATE))
        self.assertTrue(glob.is_magic("test\\", flags=glob.NEGATE | glob.MINUSNEGATE))
        self.assertTrue(glob.is_magic("test-", flags=glob.NEGATE | glob.MINUSNEGATE))

        self.assertFalse(glob.is_magic("test~()!/|{}<>", flags=glob.NEGATE | glob.MINUSNEGATE))

    def test_brace(self):
        """Test brace magic."""

        self.assertTrue(glob.is_magic("test*", flags=glob.BRACE))
        self.assertTrue(glob.is_magic("test[", flags=glob.BRACE))
        self.assertTrue(glob.is_magic("test]", flags=glob.BRACE))
        self.assertTrue(glob.is_magic("test?", flags=glob.BRACE))
        self.assertTrue(glob.is_magic("test\\", flags=glob.BRACE))
        self.assertTrue(glob.is_magic("test{", flags=glob.BRACE))
        self.assertTrue(glob.is_magic("test}", flags=glob.BRACE))

        self.assertFalse(glob.is_magic("test~!-/|<>", flags=glob.BRACE))

    def test_split(self):
        """Test split magic."""

        self.assertTrue(glob.is_magic("test*", flags=glob.SPLIT))
        self.assertTrue(glob.is_magic("test[", flags=glob.SPLIT))
        self.assertTrue(glob.is_magic("test]", flags=glob.SPLIT))
        self.assertTrue(glob.is_magic("test?", flags=glob.SPLIT))
        self.assertTrue(glob.is_magic("test\\", flags=glob.SPLIT))
        self.assertTrue(glob.is_magic("test|", flags=glob.SPLIT))

        self.assertFalse(glob.is_magic("test~()-!/<>", flags=glob.SPLIT))

    def test_tilde(self):
        """Test tilde magic."""

        self.assertTrue(glob.is_magic("test*", flags=glob.GLOBTILDE))
        self.assertTrue(glob.is_magic("test[", flags=glob.GLOBTILDE))
        self.assertTrue(glob.is_magic("test]", flags=glob.GLOBTILDE))
        self.assertTrue(glob.is_magic("test?", flags=glob.GLOBTILDE))
        self.assertTrue(glob.is_magic("test\\", flags=glob.GLOBTILDE))
        self.assertTrue(glob.is_magic("test~", flags=glob.GLOBTILDE))

        self.assertFalse(glob.is_magic("test|()-!/<>", flags=glob.GLOBTILDE))

    def test_numrange(self):
        """Test number range magic."""

        self.assertTrue(glob.is_magic("test*", flags=glob.NUMRANGE))
        self.assertTrue(glob.is_magic("test[", flags=glob.NUMRANGE))
        self.assertTrue(glob.is_magic("test]", flags=glob.NUMRANGE))
        self.assertTrue(glob.is_magic("test?", flags=glob.NUMRANGE))
        self.assertTrue(glob.is_magic("test\\", flags=glob.NUMRANGE))
        self.assertTrue(glob.is_magic("test<", flags=glob.NUMRANGE))
        self.assertTrue(glob.is_magic("test>", flags=glob.NUMRANGE))

        self.assertFalse(glob.is_magic("test~|()-!/{}", flags=glob.NUMRANGE))

    def test_all(self):
        """Test tilde magic."""

        flags = (
            glob.EXTGLOB |
            glob.NEGATE |
            glob.BRACE |
            glob.SPLIT |
            glob.GLOBTILDE |
            glob.NUMRANGE
        )

        self.assertTrue(glob.is_magic("test*", flags=flags))
        self.assertTrue(glob.is_magic("test[", flags=flags))
        self.assertTrue(glob.is_magic("test]", flags=flags))
        self.assertTrue(glob.is_magic("test?", flags=flags))
        self.assertTrue(glob.is_magic(r"te\\st", flags=flags))
        self.assertTrue(glob.is_magic(r"te\st", flags=flags))
        self.assertTrue(glob.is_magic("test!", flags=flags))
        self.assertTrue(glob.is_magic("test|", flags=flags))
        self.assertTrue(glob.is_magic("test(", flags=flags))
        self.assertTrue(glob.is_magic("test)", flags=flags))
        self.assertTrue(glob.is_magic("test{", flags=flags))
        self.assertTrue(glob.is_magic("test}", flags=flags))
        self.assertTrue(glob.is_magic("test~", flags=flags))
        self.assertTrue(glob.is_magic("test-", flags=flags | glob.MINUSNEGATE))
        self.assertTrue(glob.is_magic("test<", flags=flags))
        self.assertTrue(glob.is_magic("test>", flags=flags))

        self.assertFalse(glob.is_magic("test-", flags=flags))
        self.assertFalse(glob.is_magic("test!", flags=flags | glob.MINUSNEGATE))

    def test_all_bytes(self):
        """Test tilde magic."""

        flags = (
            glob.EXTGLOB |
            glob.NEGATE |
            glob.BRACE |
            glob.SPLIT |
            glob.GLOBTILDE |
            glob.NUMRANGE
        )

        self.assertTrue(glob.is_magic(b"test*", flags=flags))
        self.assertTrue(glob.is_magic(b"test[", flags=flags))
        self.assertTrue(glob.is_magic(b"test]", flags=flags))
        self.assertTrue(glob.is_magic(b"test?", flags=flags))
        self.assertTrue(glob.is_magic(rb"te\\st", flags=flags))
        self.assertTrue(glob.is_magic(rb"te\st", flags=flags))
        self.assertTrue(glob.is_magic(b"test!", flags=flags))
        self.assertTrue(glob.is_magic(b"test|", flags=flags))
        self.assertTrue(glob.is_magic(b"test(", flags=flags))
        self.assertTrue(glob.is_magic(b"test)", flags=flags))
        self.assertTrue(glob.is_magic(b"test{", flags=flags))
        self.assertTrue(glob.is_magic(b"test}", flags=flags))
        self.assertTrue(glob.is_magic(b"test~", flags=flags))
        self.assertTrue(glob.is_magic(b"test-", flags=flags | glob.MINUSNEGATE))
        self.assertTrue(glob.is_magic(b"test<", flags=glob.NUMRANGE))
        self.assertTrue(glob.is_magic(b"test>", flags=glob.NUMRANGE))

        self.assertFalse(glob.is_magic(b"test-", flags=flags))
        self.assertFalse(glob.is_magic(b"test!", flags=flags | glob.MINUSNEGATE))

    def test_win_path(self):
        """Test windows path."""

        flags = (
            glob.EXTGLOB |
            glob.NEGATE |
            glob.FORCEWIN |
            glob.GLOBTILDE |
            glob.NUMRANGE
        )

        self.assertFalse(glob.is_magic('//?/UNC/server/*[]!|(){}~-<>/', flags=flags))
        self.assertFalse(glob.is_magic('//?/UNC/server/*[]!|()~-<>/', flags=flags | glob.BRACE))
        self.assertFalse(glob.is_magic('//?/UNC/server/*[]!(){}~-<>/', flags=flags | glob.SPLIT))

        self.assertTrue(glob.is_magic('//?/UNC/server/*[]!|(){}|~-<>/', flags=flags | glob.BRACE))
        self.assertTrue(glob.is_magic('//?/UNC/server/*[]!(){}|~-<>/', flags=flags | glob.SPLIT))
        self.assertTrue(glob.is_magic(R'\\\\server\\mount\\', flags=flags))


class TestExpansionLimit(unittest.TestCase):
    """Test expansion limits."""

    def test_limit_globmatch(self):
        """Test expansion limit of `globmatch`."""

        with self.assertRaises(_wcparse.PatternLimitException):
            glob.globmatch('name', '{1..11}', flags=glob.BRACE, limit=10)

    def test_limit_filter(self):
        """Test expansion limit of `globfilter`."""

        with self.assertRaises(_wcparse.PatternLimitException):
            glob.globfilter(['name'], '{1..11}', flags=glob.BRACE, limit=10)

    def test_limit_translate(self):
        """Test expansion limit of `translate`."""

        with self.assertRaises(_wcparse.PatternLimitException):
            glob.translate('{1..11}', flags=glob.BRACE, limit=10)


class TestExcludes(unittest.TestCase):
    """Test expansion limits."""

    def test_translate_exclude(self):
        """Test exclusion in translation."""

        results = glob.translate('*/somepath', exclude='test/somepath')
        self.assertTrue(len(results[0]) == 1 and len(results[1]) == 1)
        results = glob.translate(b'*/somepath', exclude=b'test/somepath')
        self.assertTrue(len(results[0]) == 1 and len(results[1]) == 1)

    def test_translate_exclude_mix(self):
        """
        Test translate exclude mix.

        If both are given, flags are ignored.
        """

        results = glob.translate(['*/somepath', '!test/somepath'], exclude=b'test/somepath', flags=glob.N | glob.A)
        self.assertTrue(len(results[0]) == 2 and len(results[1]) == 1)

    def test_exclude(self):
        """Test exclude parameter."""

        self.assertTrue(glob.globmatch('path/name', '*/*', exclude='*/test'))
        self.assertTrue(glob.globmatch(b'path/name', b'*/*', exclude=b'*/test'))
        self.assertFalse(glob.globmatch('path/test', '*/*', exclude='*/test'))
        self.assertFalse(glob.globmatch(b'path/test', b'*/*', exclude=b'*/test'))

    def test_exclude_mix(self):
        """
        Test exclusion flags mixed with exclusion parameter.

        If both are given, flags are ignored.
        """

        self.assertTrue(glob.globmatch('path/name', '*/*', exclude='*/test', flags=glob.N | glob.A))
        self.assertTrue(glob.globmatch(b'path/name', b'*/*', exclude=b'*/test', flags=glob.N | glob.A))
        self.assertFalse(glob.globmatch('path/test', '*/*', exclude='*/test', flags=glob.N | glob.A))
        self.assertFalse(glob.globmatch(b'path/test', b'*/*', exclude=b'*/test', flags=glob.N | glob.A))

        self.assertTrue(glob.globmatch('path/name', ['*/*', '!path/name'], exclude='*/test', flags=glob.N | glob.A))
        self.assertFalse(glob.globmatch('path/test', ['*/*', '!path/name'], exclude='*/test', flags=glob.N | glob.A))
        self.assertTrue(glob.globmatch('!path/name', ['*/*', '!path/name'], exclude='*/test', flags=glob.N | glob.A))

    def test_filter(self):
        """Test exclusion with filter."""

        self.assertEqual(glob.globfilter(['path/name', 'path/test'], '*/*', exclude='path/test'), ['path/name'])


class TestPrecompile(unittest.TestCase):
    """Test precompiled match objects."""

    def test_precompiled_match(self):
        """Test precompiled matching."""

        m = glob.compile('**/file', flags=glob.GLOBSTAR)
        self.assertTrue(m.match('some/path/file'))

    def test_precompiled_filter(self):
        """Test precompiled filtering."""

        pattern = '**/file'
        m = glob.compile(pattern, flags=glob.GLOBSTAR)
        self.assertEqual(
            m.filter(['test/file', 'file', 'nope']),
            glob.globfilter(['test/file', 'file', 'nope'], pattern, flags=glob.GLOBSTAR)
        )

    def test_precompiled_match_pathlib(self):
        """Test precompiled matching."""

        m = glob.compile('**/file', flags=glob.GLOBSTAR)
        self.assertTrue(m.match(pathlib.PurePath('some/path/file')))

    def test_precompiled_filter_pathlib(self):
        """Test precompiled filtering."""

        pattern = '**/file'
        m = glob.compile(pattern, flags=glob.GLOBSTAR)
        paths = [pathlib.PurePath('test/file'), pathlib.PurePath('file'), pathlib.PurePath('nope')]
        self.assertEqual(
            m.filter(paths),
            glob.globfilter(paths, pattern, flags=glob.GLOBSTAR)
        )

    def test_hash(self):
        """Test hashing."""

        m1 = glob.compile('test', flags=glob.C)
        m2 = glob.compile('test', flags=glob.C)
        m3 = glob.compile('test', flags=glob.I)
        m4 = glob.compile(b'test', flags=glob.C)

        self.assertTrue(m1 == m2)
        self.assertTrue(m1 != m3)
        self.assertTrue(m1 != m4)

        m5 = copy.copy(m1)
        self.assertTrue(m1 == m5)
        self.assertTrue(m5 in {m1})


class TestPerformance(unittest.TestCase):
    """Test performance."""

    def test_performance(self):
        """Test performance of of specific cases."""

        self.assertTrue(glob.globmatch('@(' * 900, "@(" * 900, flags=glob.E))

    def test_performance_consecutive_globstars(self):
        """Test performance of multiple globstars separated by literals in a path that is not matched."""

        flags = glob.GLOBSTAR | glob.FORCEUNIX
        path = ('src/test/dist/' * 300)[:2876] + 'x.txt'

        for pattern in (
            '**/src/**/test/**/*.py',
            '**/src/**/test/**/dist/**/*.js',
            '**/src/**/test/**/dist/**/**/*.js'
        ):
            start = time.perf_counter()
            self.assertFalse(glob.globmatch(path, pattern, flags=flags))
            self.assertLess(time.perf_counter() - start, 2)

        self.assertTrue(glob.globmatch(path[:-5] + 'x.js', '**/src/**/test/**/dist/**/*.js', flags=flags))

    def test_performance_globstar_separator_run(self):
        """Test performance of a `globstar` and a long run of separators in a path that is not matched."""

        # These take many seconds if the run can be split between the `globstar` and what follows it
        for sep, flag in (('/', glob.FORCEUNIX), ('/', glob.FORCEWIN), ('\\', glob.FORCEWIN)):
            for pattern in (
                '**/', 'src/**/', '**/**/', '**/src/**/', '**/*.py', 'src/**/*.py', '**/src/**/test/**/*.py'
            ):
                for extra in (0, glob.DOTMATCH, glob.CAPTURE, glob.REALPATH):
                    with self.subTest(pattern=pattern, sep=sep, flag=flag, extra=extra):
                        # Use the pattern directly as a path must exist to be matched with `REALPATH`
                        regex = glob.translate(pattern, flags=glob.GLOBSTAR | flag | extra)[0][0]
                        start = time.perf_counter()
                        self.assertIsNone(re.compile(regex).fullmatch('src' + sep * 50000 + '!'))
                        self.assertLess(time.perf_counter() - start, 2)

    def test_globstar_separator_run_matches(self):
        """Test that the number of separators next to a `globstar` does not change what is matched."""

        flags = glob.GLOBSTAR | glob.FORCEUNIX
        for pattern, parts, expected in (
            ('**/', ('a', ''), True),
            ('**/', ('', 'a', ''), True),
            ('**/', ('a', 'b'), False),
            ('a/**/', ('a', ''), True),
            ('a/**/', ('a', 'b', ''), True),
            ('a/**/', ('a', 'b'), False),
            ('a/**/', ('a', '.b', ''), False),
            ('**/b', ('', 'b'), True),
            ('**/b', ('a', 'b', ''), True),
            ('/**/b', ('', 'a', 'b'), True),
            ('a/**/b', ('a', 'b'), True),
            ('a/**/b/**/c', ('a', 'x', 'b', 'c'), True),
            ('a/**/b/**/c', ('a', 'x', 'c'), False)
        ):
            for count in (1, 2, 3, 50):
                with self.subTest(pattern=pattern, parts=parts, count=count):
                    self.assertEqual(glob.globmatch(('/' * count).join(parts), pattern, flags=flags), expected)

    def test_performance_globstars_with_stars_and_number_ranges(self):
        """Test performance of multiple globstars separated by stars or number ranges in a path that is not matched."""

        flags = glob.GLOBSTAR | glob.FORCEUNIX | glob.NUMRANGE
        path = ('src/12/test/' * 300)[:2876] + 'x.txt'

        for pattern in (
            '**/*/**/*/**/*.py',
            '**/*/**/*/**/*/**/*.py',
            '**/src/*/test/**/dist/**/*.js',
            '**/<1-20>/**/<1-20>/**/<1-20>/**/*.py',
            '**/s*c/**/t*t/**/<1-20>/**/*.py',
            '**/@(src|lib)/**/@(test|spec)/**/@(12|13)/**/*.py',
            '**/+(s|r)*/**/!(xyz)/**/?(1)2/**/*.py'
        ):
            start = time.perf_counter()
            self.assertFalse(glob.globmatch(path, pattern, flags=flags))
            self.assertLess(time.perf_counter() - start, 2)

    def test_performance_globstars_with_dot_wildcards_and_nodotdir(self):
        """Test performance of multiple globstars separated by wildcards that start with a dot with `NODOTDIR`."""

        flags = glob.GLOBSTAR | glob.EXTGLOB | glob.DOTMATCH | glob.NODOTDIR | glob.FORCEUNIX
        path = ('.a/' * 1000)[:2876] + 'x.txt'

        for pattern in (
            '**/.*/**/.*/**/*.py',
            '**/.*/**/.*/**/.*/**/*.py',
            '**/.?/**/.[a-z]/**/.*/**/*.py',
            '**/@(.a|src)/**/@(.a|lib)/**/@(.a|test)/**/*.py'
        ):
            start = time.perf_counter()
            self.assertFalse(glob.globmatch(path, pattern, flags=flags))
            self.assertLess(time.perf_counter() - start, 2)

        self.assertTrue(glob.globmatch(path[:-5] + 'x.py', '**/.*/**/.*/**/*.py', flags=flags))

    def test_performance_consecutive_stars(self):
        """Test performance of multiple stars separated by literals."""

        self.assertTrue(glob.globmatch('_' * 1000 + '.csv', '*_*_*_*_*.csv', flags=glob.FORCEUNIX))

    def test_performance_consecutive_stars_with_number_ranges(self):
        """Test performance of multiple stars separated by number ranges with no upper bound."""

        flags = glob.FORCEUNIX | glob.NUMRANGE
        pattern = '*_<1->*_<1->*_<1->*_<1->*.csv'

        # This takes many seconds if the stars can backtrack into each other
        start = time.perf_counter()
        self.assertFalse(glob.globmatch('_1' * 500 + '.log', pattern, flags=flags))
        self.assertLess(time.perf_counter() - start, 2)
        self.assertTrue(glob.globmatch('_1' * 500 + '.csv', pattern, flags=flags))

    def test_performance_number_ranges_before_first_star(self):
        """Test performance of a number range before the first star and another in the last segment."""

        flags = glob.FORCEUNIX | glob.NUMRANGE | glob.GLOBSTAR

        # This takes many seconds if the range before the star can backtrack against it and the last range
        for pattern, path in (
            ('<0->*<0->.log', '1' * 2000 + '.txt'),
            ('**/<0->*<0->.log', 'a/' + '1' * 2000 + '.txt'),
            ('cam<0-9>*<0-59>.jpg', 'cam' + '0' * 2000 + '.png')
        ):
            with self.subTest(pattern=pattern):
                start = time.perf_counter()
                self.assertFalse(glob.globmatch(path, pattern, flags=flags))
                self.assertLess(time.perf_counter() - start, 2)
        self.assertTrue(glob.globmatch('1' * 2000 + '.log', '<0->*<0->.log', flags=flags))


@pytest.mark.parametrize('pattern', ['?(a)*', '*(a)?hidden', '@(a|)[.]hidden', '+(a|)*'])
@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('capture', [False, True])
@pytest.mark.parametrize('dotmatch', [False, True])
def test_optional_group_wildcard_dotmatch(pattern, as_bytes, capture, dotmatch):
    """Wildcards still need `DOTMATCH` when an earlier group consumes no text."""

    flags = glob.EXTMATCH | glob.FORCEUNIX
    if capture:
        flags |= glob.CAPTURE
    if dotmatch:
        flags |= glob.DOTMATCH
    hidden, visible = '.hidden', 'a.hidden'
    if as_bytes:
        pattern, hidden, visible = pattern.encode(), hidden.encode(), visible.encode()

    assert glob.globmatch(hidden, pattern, flags=flags) is dotmatch
    assert glob.globmatch(visible, pattern, flags=flags)


@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('capture', [False, True])
def test_optional_group_literal_dot(as_bytes, capture):
    """A literal dot after an empty group continues to match hidden names."""

    flags = glob.EXTMATCH | glob.FORCEUNIX
    if capture:
        flags |= glob.CAPTURE
    pattern, hidden, visible = '?(a).hidden', '.hidden', 'a.hidden'
    if as_bytes:
        pattern, hidden, visible = pattern.encode(), hidden.encode(), visible.encode()

    assert glob.globmatch(hidden, pattern, flags=flags)
    assert glob.globmatch(visible, pattern, flags=flags)


@pytest.mark.parametrize(
    ('pattern', 'visible'),
    [
        ('*.env', 'a.env'),
        ('**.env', 'a.env'),
        ('?(old-)@(*)', 'a.env'),
        ('*@(*)', 'a.env'),
        ('@(*?env)', 'a.env'),
        ('@(*).env', 'a.env'),
        ('+(*).env', 'a.env'),
        ('*@(*.env)', 'a.env'),
        ('?(a)@(*.env)', 'a.env'),
        ('?(a)*.env', 'a.env'),
        ('*(a)*.env', 'a.env'),
        ('@(a|*).env', 'a.env'),
        ('@(?(a)*).env', 'a.env'),
        ('!(a).env', 'b.env'),
        ('?(x)!(a).env', 'b.env'),
    ]
)
@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('capture', [False, True])
@pytest.mark.parametrize('dotmatch', [False, True])
def test_wildcard_start_leading_dot_glob(pattern, visible, as_bytes, capture, dotmatch):
    """A wildcard at the start of a name never matches the leading dot, even when it matches nothing."""

    flags = glob.EXTMATCH | glob.FORCEUNIX
    if capture:
        flags |= glob.CAPTURE
    if dotmatch:
        flags |= glob.DOTMATCH
    hidden = '.env'
    if as_bytes:
        pattern, hidden, visible = pattern.encode(), hidden.encode(), visible.encode()

    assert glob.globmatch(hidden, pattern, flags=flags) is dotmatch
    assert glob.globmatch(visible, pattern, flags=flags)


@pytest.mark.parametrize('pattern', ['+(.?|*)', '*(.?|*)', '+(*|.?)', '+(.|*)'])
def test_group_loop_wildcard_after_first_iteration_glob(pattern):
    """Only the first iteration of a group at the start of a name is restricted from matching a leading dot."""

    flags = glob.EXTMATCH | glob.FORCEUNIX

    assert glob.globmatch('.a.', pattern, flags=flags)
    assert glob.globmatch('.a..', pattern, flags=flags)
    assert not glob.globmatch('..', pattern, flags=flags)


@pytest.mark.parametrize('windows', [False, True])
@pytest.mark.parametrize(
    ('pattern', 'visible'),
    [
        ('*.env', 'a.env'),
        ('?(old-)@(*)', 'a.env'),
        ('@(*).env', 'a.env'),
        ('?(a)@(*.env)', 'a.env'),
        ('!(a).env', 'b.env'),
    ]
)
def test_wildcard_start_leading_dot_after_separator(pattern, visible, windows):
    """Wildcards at the start of later path components do not match a leading dot either."""

    flags = glob.EXTGLOB | (glob.FORCEWIN if windows else glob.FORCEUNIX)
    separator = '\\' if windows else '/'

    assert not glob.globmatch('root' + separator + '.env', 'root/' + pattern, flags=flags)
    assert glob.globmatch('root' + separator + visible, 'root/' + pattern, flags=flags)


@pytest.mark.parametrize('windows', [False, True])
@pytest.mark.parametrize('dotmatch', [False, True])
@pytest.mark.parametrize(
    ('pattern', 'single', 'split'),
    [
        ('+(?)', 'ab', 'a/b'),
        ('*(?)', 'ab', 'a/b'),
        ('*(a|?)', 'ab', 'a/b'),
        ('+([!x])', 'ab', 'a/b'),
        ('+(?b)', 'abab', 'ab/b'),
        ('*(??)', 'abab', 'aa/a'),
        ('+(?)?', 'ab', 'a/b'),
        ('x/+(?)', 'x/ab', 'x/a/b'),
        ('+(?)/x', 'ab/x', 'a/b/x'),
        ('**/x/+(?)', 'q/x/ab', 'q/x/a/b'),
    ]
)
def test_group_wildcard_does_not_match_separator(pattern, single, split, dotmatch, windows):
    """A wildcard at the start of a repeated group cannot match a path separator."""

    flags = glob.EXTGLOB | glob.GLOBSTAR | (glob.FORCEWIN if windows else glob.FORCEUNIX)
    if dotmatch:
        flags |= glob.DOTMATCH
    if windows:
        single, split = single.replace('/', '\\'), split.replace('/', '\\')

    assert glob.globmatch(single, pattern, flags=flags)
    assert not glob.globmatch(split, pattern, flags=flags)


@pytest.mark.parametrize('windows', [False, True])
@pytest.mark.parametrize('pattern', ['?(a)*', '*(a)?hidden', '@(a|)[.]hidden', '+(a|)*'])
def test_optional_group_after_separator(pattern, windows):
    """Dot restrictions also apply at the start of later path components."""

    flags = glob.EXTGLOB | (glob.FORCEWIN if windows else glob.FORCEUNIX)
    separator = '\\' if windows else '/'

    assert not glob.globmatch('root' + separator + '.hidden', 'root/' + pattern, flags=flags)
    assert glob.globmatch('root' + separator + 'a.hidden', 'root/' + pattern, flags=flags)


@pytest.mark.parametrize(
    ('pattern', 'plain', 'matches', 'excludes'),
    [
        ('@(a|@(!(b)))', '@(a|!(b))', ['a', 'c', 'bb'], ['b']),
        ('@(a|@(+(b)))', '@(a|+(b))', ['a', 'b', 'bb'], ['c']),
        ('@(a|@(*(b)))', '@(a|*(b))', ['a', 'b', 'bb'], ['c']),
        ('@(a|@(?(b)))', '@(a|?(b))', ['a', 'b'], ['bb', 'c']),
        ('+(a|@(+(b)))', '+(a|+(b))', ['a', 'bb', 'ab'], ['c']),
        ('!(@(+(a)))', '!(+(a))', ['ab', 'b'], ['a', 'aa']),
        ('!(@(?(a)))', '!(?(a))', ['aa', 'b'], ['a']),
        ('?(a|@(!(b)))', '?(a|!(b))', ['a', 'c'], ['b']),
    ]
)
def test_promoted_group_reduction_glob(pattern, plain, matches, excludes):
    """A group that is promoted to another type must keep its meaning when it is reduced into its parent."""

    flags = glob.EXTMATCH | glob.FORCEUNIX

    for name in matches:
        assert glob.globmatch(name, pattern, flags=flags), (pattern, name)
        assert glob.globmatch(name, plain, flags=flags), (plain, name)
    for name in excludes:
        assert not glob.globmatch(name, pattern, flags=flags), (pattern, name)
        assert not glob.globmatch(name, plain, flags=flags), (plain, name)


class NoTruthIterable:
    """Model collections such as `numpy` arrays without importing `numpy`."""

    def __init__(self, names):
        """Store the filenames to iterate over."""

        self.names = names

    def __iter__(self):
        """Iterate over filenames without testing the collection's truth value."""

        return iter(self.names)

    def __bool__(self):
        """Reject truth testing, as array collections do."""

        raise ValueError('The truth value of this collection is ambiguous')


@pytest.mark.parametrize('precompiled', [False, True], ids=['direct', 'compiled'])
@pytest.mark.parametrize('names, expected', [
    ([], []),
    (['keep.txt', 'skip.txt', 'readme.md'], ['keep.txt'])
], ids=['empty', 'nonempty'])
def test_filter_iterable_without_truth_value(precompiled, names, expected):
    """Filter names and exclusions using iteration alone."""

    values = NoTruthIterable(names)
    if precompiled:
        actual = glob.compile('*.txt', exclude='skip.txt').filter(values)
    else:
        actual = glob.globfilter(values, '*.txt', exclude='skip.txt')
    assert actual == expected


@pytest.mark.parametrize('pattern', ['**/', 'dir/**/', '**/**/', '**//'])
@pytest.mark.parametrize('filename', ['file.txt', 'dir/file.txt', 'dir', 'dir/sub'])
@pytest.mark.parametrize('as_bytes', [False, True])
def test_realpath_globstar_directory_only(tmp_path, pattern, filename, as_bytes):
    """Keep terminal directory separators when matching a real path with `GLOBSTAR`."""

    (tmp_path / 'dir' / 'sub').mkdir(parents=True)
    (tmp_path / 'file.txt').touch()
    (tmp_path / 'dir' / 'file.txt').touch()
    root = os.fsencode(tmp_path) if as_bytes else str(tmp_path)
    path = os.fsencode(filename) if as_bytes else filename
    pattern = os.fsencode(pattern) if as_bytes else pattern
    slash = b'/' if as_bytes else '/'
    sep = os.fsencode(os.sep) if as_bytes else os.sep
    flags = glob.GLOBSTAR | glob.REALPATH
    matches = glob.glob(pattern, root_dir=root, flags=glob.GLOBSTAR)
    # `glob` returns native separators (`\` on Windows), but `path` always uses `/`
    expected = path in [name.replace(sep, slash).rstrip(slash) for name in matches]

    assert glob.globmatch(path, pattern, root_dir=root, flags=flags) == expected
    assert glob.compile(pattern, flags=flags).match(path, root_dir=root) == expected
    assert glob.globfilter([path], pattern, root_dir=root, flags=flags) == ([path] if expected else [])


@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('pattern', ['**/', '**/**/', 'dir/**/', '**\\/'])
def test_globstar_directory_separator_translation(pattern, as_bytes):
    """Require a directory separator in string matching and translated patterns."""

    flags = glob.GLOBSTAR | glob.FORCEUNIX
    if as_bytes:
        pattern = pattern.encode('ascii')
    for filename, expected in [('dir/file.txt', False), ('dir/sub/', True)]:
        path = filename.encode('ascii') if as_bytes else filename
        assert glob.globmatch(path, pattern, flags=flags) == expected
        include, exclude = glob.translate(pattern, flags=flags)
        assert not exclude
        assert bool(re.fullmatch(include[0], path)) == expected


@pytest.mark.parametrize('as_bytes', [False, True])
def test_terminal_globstar_still_matches_files(as_bytes):
    """Keep the existing file behavior when no directory separator is requested."""

    for pattern in ['**', 'dir/**', '**/**']:
        pattern = pattern.encode('ascii') if as_bytes else pattern
        path = b'dir/file.txt' if as_bytes else 'dir/file.txt'
        assert glob.globmatch(path, pattern, flags=glob.GLOBSTAR | glob.FORCEUNIX)


@pytest.mark.parametrize('pattern', ['**/', 'dir/**/', '**/**/'])
@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('long_globstar', [False, True])
def test_globstar_directory_separator_windows(pattern, as_bytes, long_globstar):
    """Preserve terminal separators in Windows-style pattern translation."""

    flags = glob.FORCEWIN | (glob.GLOBSTARLONG if long_globstar else glob.GLOBSTAR)
    if long_globstar:
        pattern = pattern.replace('**', '***')
    pattern = pattern.replace('/', '\\\\')
    if as_bytes:
        pattern = pattern.encode('ascii')
    for filename, expected in [('dir\\file.txt', False), ('dir\\sub\\', True)]:
        path = filename.encode('ascii') if as_bytes else filename
        assert glob.globmatch(path, pattern, flags=flags) == expected
        for capture in [0, glob.CAPTURE]:
            include, exclude = glob.translate(pattern, flags=flags | capture)
            assert not exclude
            assert bool(re.fullmatch(include[0], path)) == expected


@pytest.mark.parametrize('windows', [False, True])
@pytest.mark.parametrize('as_bytes', [False, True])
def test_globstar_ignored_trailing_escape(windows, as_bytes):
    """Do not treat a dangling escape as a requested directory separator."""

    flags = glob.GLOBSTAR | (glob.FORCEWIN if windows else glob.FORCEUNIX)
    path = 'dir/file.txt'
    for pattern in ['**\\', 'dir/**\\', '**/**\\']:
        value = pattern.encode('ascii') if as_bytes else pattern
        filename = path.encode('ascii') if as_bytes else path
        assert glob.globmatch(filename, value, flags=flags)


@pytest.mark.parametrize('windows', [False, True])
@pytest.mark.parametrize('as_bytes', [False, True])
def test_globstar_directory_separator_before_ignored_escape(windows, as_bytes):
    """Keep a directory separator before an ignored trailing escape."""

    flags = glob.GLOBSTAR | (glob.FORCEWIN if windows else glob.FORCEUNIX)
    pattern = b'**/\\' if as_bytes else '**/\\'
    for filename, expected in [('dir/file.txt', False), ('dir/sub/', True)]:
        value = filename.encode('ascii') if as_bytes else filename
        assert glob.globmatch(value, pattern, flags=flags) == expected


@pytest.mark.parametrize('encode', [str, os.fsencode], ids=['str', 'bytes'])
@pytest.mark.parametrize(
    ('pattern', 'matches', 'excludes'),
    [
        (r'\/a/b/c', ['/a/b/c', R'\a\b\c'], []),
        (r'\/a\/b\/*', ['/a/b/c', R'\a\b\c'], []),
        (r'a\/b', ['a/b', R'a\b'], []),
        (r'c:\/a\/b', ['c:/a/b', R'c:\a\b'], ['/a/b']),
        # Two leading separators are still a UNC path
        (r'\/\/server\/share\/*', ['//server/share/a', R'\\server\share\a'], ['/server/share/a'])
    ]
)
def test_windows_escaped_slash_is_one_separator(pattern, matches, excludes, encode):
    """An escaped slash is a single path separator on Windows, so it does not turn a root into a UNC path."""

    for name in matches:
        assert glob.globmatch(encode(name), encode(pattern), flags=glob.FORCEWIN), (pattern, name)
    for name in excludes:
        assert not glob.globmatch(encode(name), encode(pattern), flags=glob.FORCEWIN), (pattern, name)


@pytest.mark.parametrize('system', [glob.FORCEUNIX, glob.FORCEWIN], ids=['unix', 'windows'])
@pytest.mark.parametrize('encode', [str, os.fsencode], ids=['str', 'bytes'])
@pytest.mark.parametrize('pattern', ['a//b', r'a\/b', r'a\/\/b', r'a/\/b', r'a\//b', r'a\/\/\/b', r'a//**\/\/b'])
def test_repeated_escaped_slashes_are_one_separator(pattern, encode, system):
    """Repeated slashes count as one separator whether they are escaped or not."""

    flags = glob.GLOBSTAR | system
    assert glob.globmatch(encode('a/b'), encode(pattern), flags=flags)
    assert glob.globmatch(encode('a//b'), encode(pattern), flags=flags)
    assert not glob.globmatch(encode('ab'), encode(pattern), flags=flags)
