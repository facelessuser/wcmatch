# -*- coding: utf-8 -*-
"""Tests for `wcmatch`."""
import unittest
import pytest
import os
import wcmatch.wcmatch as wcmatch
import shutil
from wcmatch import _wcparse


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


class _TestWcmatch(unittest.TestCase):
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
        self.default_flags = wcmatch.R | wcmatch.I | wcmatch.M | wcmatch.SL
        self.errors = []
        self.skipped = 0
        self.skip_records = []
        self.error_records = []
        self.files = []

    def tearDown(self):
        """Cleanup."""

        retry = 3
        while retry:
            try:
                shutil.rmtree(self.tempdir)
                retry = 0
            except Exception:  # noqa: PERF203
                retry -= 1

    def crawl_files(self, walker):
        """Crawl the files."""

        for f in walker.match():
            if f == '<SKIPPED>':
                self.skip_records.append(f)
            elif f == '<ERROR>':
                self.error_records.append(f)
            else:
                self.files.append(f)
        self.skipped = walker.get_skipped()


class TestWcmatch(_TestWcmatch):
    """Test the `WcMatch` class."""

    def setUp(self):
        """Setup."""

        self.tempdir = TESTFN + "_dir"
        self.mktemp('.hidden', 'a.txt')
        self.mktemp('.hidden', 'b.file')
        self.mktemp('.hidden_file')
        self.mktemp('a.txt')
        self.mktemp('b.file')
        self.mktemp('c.txt.bak')

        self.default_flags = wcmatch.R | wcmatch.I | wcmatch.M | wcmatch.SL
        self.errors = []
        self.skipped = 0
        self.skip_records = []
        self.error_records = []
        self.files = []

    def test_full_path_exclude(self):
        """Test full path exclude."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt', exclude_pattern='**/.hidden',
            flags=self.default_flags | wcmatch.DIRPATHNAME | wcmatch.GLOBSTAR | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        self.crawl_files(walker)

        self.assertEqual(sorted(self.files), self.norm_list(['a.txt']))

    def test_full_file(self):
        """Test full file."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '**/*.txt|-**/.hidden/*',
            flags=self.default_flags | wcmatch.FILEPATHNAME | wcmatch.GLOBSTAR | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        self.crawl_files(walker)

        self.assertEqual(sorted(self.files), self.norm_list(['a.txt']))

    def test_non_recursive(self):
        """Test non-recursive search."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt',
            flags=self.default_flags
        )

        self.crawl_files(walker)
        self.assertEqual(self.skipped, 3)
        self.assertEqual(sorted(self.files), self.norm_list(['a.txt']))

    def test_non_recursive_inverse(self):
        """Test non-recursive inverse search."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.*|-*.file',
            flags=self.default_flags
        )

        self.crawl_files(walker)
        self.assertEqual(self.skipped, 2)
        self.assertEqual(sorted(self.files), self.norm_list(['a.txt', 'c.txt.bak']))

    def test_recursive(self):
        """Test non-recursive search."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE
        )

        self.crawl_files(walker)
        self.assertEqual(self.skipped, 3)
        self.assertEqual(sorted(self.files), self.norm_list(['a.txt']))

    def test_recursive_bytes(self):
        """Test non-recursive search."""

        walker = wcmatch.WcMatch(
            os.fsencode(self.tempdir),
            b'*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE
        )

        self.crawl_files(walker)
        self.assertEqual(self.skipped, 3)
        self.assertEqual(sorted(self.files), self.norm_list([b'a.txt']))

    def test_recursive_hidden(self):
        """Test non-recursive search."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        self.crawl_files(walker)
        self.assertEqual(self.skipped, 4)
        self.assertEqual(sorted(self.files), self.norm_list(['.hidden/a.txt', 'a.txt']))

    def test_recursive_hidden_bytes(self):
        """Test non-recursive search with byte strings."""

        walker = wcmatch.WcMatch(
            os.fsencode(self.tempdir),
            b'*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        self.crawl_files(walker)
        self.assertEqual(self.skipped, 4)
        self.assertEqual(sorted(self.files), self.norm_list([b'.hidden/a.txt', b'a.txt']))

    def test_recursive_hidden_folder_exclude(self):
        """Test non-recursive search."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt', exclude_pattern='.hidden',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        self.crawl_files(walker)
        self.assertEqual(self.skipped, 3)
        self.assertEqual(sorted(self.files), self.norm_list(['a.txt']))

    def test_recursive_hidden_folder_exclude_inverse(self):
        """Test non-recursive search with inverse."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt', exclude_pattern='*|-.hidden',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        self.crawl_files(walker)
        self.assertEqual(self.skipped, 4)
        self.assertEqual(sorted(self.files), self.norm_list(['.hidden/a.txt', 'a.txt']))

    def test_abort(self):
        """Test aborting."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        records = 0
        for _f in walker.imatch():
            records += 1
            walker.kill()
        self.assertEqual(records, 1)

        # Reset our test tracker along with the walker object
        self.errors = []
        self.skipped = 0
        self.files = []
        records = 0
        walker.reset()

        self.crawl_files(walker)
        self.assertEqual(sorted(self.files), self.norm_list(['.hidden/a.txt', 'a.txt']))

    def test_abort_directory(self):
        """Test aborting from directory validation."""

        def validate(base, name):
            walker.kill()
            return True

        walker = wcmatch.WcMatch(
            self.tempdir, '*', flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )
        walker.on_validate_directory = validate

        self.crawl_files(walker)
        self.assertEqual(self.files, [])
        self.assertTrue(walker.is_aborted())

    def test_abort_directory_error(self):
        """Test aborting from a directory error."""

        walker = wcmatch.WcMatch(
            self.tempdir, '*', flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )
        walker.on_validate_directory = lambda base, name: self.force_err()
        walker.on_error = lambda base, name: walker.kill()

        self.crawl_files(walker)
        self.assertEqual(self.files, [])
        self.assertTrue(walker.is_aborted())

    def test_abort_early(self):
        """Test aborting early."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt*',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        walker.kill()
        records = 0
        for _f in walker.imatch():
            records += 1

        self.assertTrue(records == 0 or walker.get_skipped() == 0)

    def test_empty_string_dir(self):
        """Test when directory is an empty string."""

        target = '.' + os.sep
        walker = wcmatch.WcMatch(
            '',
            '*.txt*',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )
        self.assertEqual(walker._root_dir, target)

        walker = wcmatch.WcMatch(
            b'',
            b'*.txt*',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )
        self.assertEqual(walker._root_dir, os.fsencode(target))

    def test_empty_string_file(self):
        """Test when file pattern is an empty string."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )
        self.crawl_files(walker)
        self.assertEqual(
            sorted(self.files),
            self.norm_list(
                ['a.txt', '.hidden/a.txt', '.hidden/b.file', 'b.file', '.hidden_file', 'c.txt.bak']
            )
        )

    def test_skip_override(self):
        """Test `on_skip` override."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        walker.on_skip = lambda base, name: '<SKIPPED>'

        self.crawl_files(walker)
        self.assertEqual(len(self.skip_records), 4)

    def test_errors(self):
        """Test errors."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        walker.on_validate_file = lambda base, name: self.force_err()

        self.crawl_files(walker)
        self.assertEqual(sorted(self.files), self.norm_list([]))

        self.errors = []
        self.skipped = 0
        self.files = []

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        walker.on_validate_directory = lambda base, name: self.force_err()

        self.crawl_files(walker)
        self.assertEqual(sorted(self.files), self.norm_list(['a.txt']))

    def test_error_override(self):
        """Test `on_eror` override."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        walker.on_validate_file = lambda base, name: self.force_err()
        walker.on_error = lambda base, name: '<ERROR>'

        self.crawl_files(walker)
        self.assertEqual(len(self.error_records), 2)

    def test_match_base_filepath(self):
        """Test `MATCHBASE` with filepath."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN | wcmatch.FILEPATHNAME | wcmatch.MATCHBASE
        )
        self.crawl_files(walker)
        self.assertEqual(
            sorted(self.files),
            self.norm_list(
                ['a.txt', '.hidden/a.txt']
            )
        )

    def test_match_base_absolute_filepath(self):
        """Test `MATCHBASE` with filepath and an absolute path."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '.hidden/*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN | wcmatch.FILEPATHNAME | wcmatch.MATCHBASE
        )
        self.crawl_files(walker)
        self.assertEqual(
            sorted(self.files),
            self.norm_list(
                ['.hidden/a.txt']
            )
        )

    def test_match_base_anchored_filepath(self):
        """Test `MATCHBASE` with filepath and an anchored pattern."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '/*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN | wcmatch.FILEPATHNAME | wcmatch.MATCHBASE
        )
        self.crawl_files(walker)
        self.assertEqual(
            sorted(self.files),
            self.norm_list(
                ['a.txt']
            )
        )

    def test_match_insensitive(self):
        """Test case insensitive."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            'A.TXT',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.FILEPATHNAME | wcmatch.IGNORECASE
        )
        self.crawl_files(walker)
        self.assertEqual(
            sorted(self.files),
            self.norm_list(
                ['a.txt']
            )
        )

    def test_nomatch_sensitive(self):
        """Test case sensitive does not match."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            'A.TXT',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.FILEPATHNAME | wcmatch.CASE
        )
        self.crawl_files(walker)
        self.assertEqual(
            sorted(self.files),
            self.norm_list(
                []
            )
        )

    def test_match_sensitive(self):
        """Test case sensitive."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            'a.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.FILEPATHNAME | wcmatch.CASE
        )
        self.crawl_files(walker)
        self.assertEqual(
            sorted(self.files),
            self.norm_list(
                ['a.txt']
            )
        )


@skip_unless_symlink
class TestWcmatchSymlink(_TestWcmatch):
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

        self.default_flags = wcmatch.R | wcmatch.I | wcmatch.M
        self.errors = []
        self.skipped = 0
        self.skip_records = []
        self.error_records = []
        self.files = []

    def test_symlinks(self):
        """Test symlinks."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN | wcmatch.SYMLINKS
        )

        self.crawl_files(walker)
        self.assertEqual(
            sorted(self.files),
            self.norm_list(
                ['a.txt', '.hidden/a.txt', 'sym1/a.txt']
            )
        )

    def test_avoid_symlinks(self):
        """Test avoiding symlinks."""

        walker = wcmatch.WcMatch(
            self.tempdir,
            '*.txt',
            flags=self.default_flags | wcmatch.RECURSIVE | wcmatch.HIDDEN
        )

        self.crawl_files(walker)
        self.assertEqual(
            sorted(self.files),
            self.norm_list(
                ['a.txt', '.hidden/a.txt']
            )
        )


class TestExpansionLimit(unittest.TestCase):
    """Test expansion limits."""

    def test_default_limit_file_pattern(self):
        """Accept file patterns up to the documented default limit."""

        for count in (33, 1000):
            for as_bytes in (False, True):
                with self.subTest(count=count, as_bytes=as_bytes):
                    pattern = '{1..' + str(count) + '}'
                    root = b'.' if as_bytes else '.'
                    if as_bytes:
                        pattern = pattern.encode('ascii')
                    matcher = wcmatch.WcMatch(root, pattern, flags=wcmatch.BRACE)
                    name = str(count).encode('ascii') if as_bytes else str(count)
                    self.assertTrue(matcher.compare_file(name))

    def test_default_limit_exclude_pattern(self):
        """Accept directory exclusions up to the documented default limit."""

        for count in (33, 1000):
            for as_bytes in (False, True):
                with self.subTest(count=count, as_bytes=as_bytes):
                    pattern = '{1..' + str(count) + '}'
                    root = b'.' if as_bytes else '.'
                    if as_bytes:
                        pattern = pattern.encode('ascii')
                    matcher = wcmatch.WcMatch(root, exclude_pattern=pattern, flags=wcmatch.BRACE)
                    name = str(count).encode('ascii') if as_bytes else str(count)
                    self.assertFalse(matcher.compare_directory(name))

    def test_default_limit_exceeded(self):
        """Reject file and exclusion patterns beyond the default limit."""

        for parameter in ('file_pattern', 'exclude_pattern'):
            for as_bytes in (False, True):
                with self.subTest(parameter=parameter, as_bytes=as_bytes):
                    root = b'.' if as_bytes else '.'
                    pattern = b'{1..1001}' if as_bytes else '{1..1001}'
                    with self.assertRaises(_wcparse.PatternLimitException):
                        wcmatch.WcMatch(root, flags=wcmatch.BRACE, **{parameter: pattern})

    def test_limit_wcmatch(self):
        """Test expansion limit of `globmatch`."""

        with self.assertRaises(_wcparse.PatternLimitException):
            wcmatch.WcMatch('.', '{1..11}', flags=wcmatch.BRACE, limit=10)


@pytest.mark.skipif(os.name != 'nt', reason='Windows drive-relative paths')
@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('recursive', [False, True])
@pytest.mark.parametrize('pathname', [False, True])
@pytest.mark.parametrize('explicit_dot', [False, True])
def test_drive_relative_root(tmp_path, monkeypatch, as_bytes, recursive, pathname, explicit_dot):
    """A bare drive must search that drive's current directory, just like an explicit dot."""

    monkeypatch.chdir(tmp_path)
    (tmp_path / 'leaf.txt').touch()
    (tmp_path / 'sub').mkdir()
    (tmp_path / 'sub' / 'leaf.txt').touch()
    root = os.path.splitdrive(str(tmp_path))[0] + ('.' if explicit_dot else '')
    flags = (wcmatch.RECURSIVE if recursive else 0) | (wcmatch.FILEPATHNAME if pathname else 0)
    pattern = '**/*.txt' if pathname and recursive else '*.txt'
    if pathname and recursive:
        flags |= wcmatch.GLOBSTAR
    names = ['leaf.txt', os.path.join('sub', 'leaf.txt')] if recursive else ['leaf.txt']
    if as_bytes:
        root, pattern = os.fsencode(root), os.fsencode(pattern)
        names = [os.fsencode(name) for name in names]
    original_walk = os.walk

    def restricted_walk(top, **kwargs):
        """Reject accidental drive-root scanning before walking the real fixture."""

        assert os.path.normcase(os.fsdecode(os.path.abspath(top))) == os.path.normcase(str(tmp_path))
        yield from original_walk(top, **kwargs)

    monkeypatch.setattr(wcmatch.os, 'walk', restricted_walk)
    assert sorted(wcmatch.WcMatch(root, pattern, flags=flags).match()) == sorted(
        os.path.join(root, name) for name in names
    )


@pytest.mark.skipif(os.name != 'nt', reason='Windows UNC paths')
@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('trailing_separator', [False, True])
def test_unc_root_filepathname(monkeypatch, as_bytes, trailing_separator):
    """UNC shares still strip the root separator when matching relative file paths."""

    root, name, pattern = r'\\server\share' + ('\\' if trailing_separator else ''), 'leaf.txt', '*.txt'
    if as_bytes:
        root, name, pattern = os.fsencode(root), os.fsencode(name), os.fsencode(pattern)

    def virtual_walk(top, **kwargs):
        """Return a fixture without accessing a network share."""

        yield top, [], [name]

    monkeypatch.setattr(wcmatch.os, 'walk', virtual_walk)
    result = wcmatch.WcMatch(root, pattern, flags=wcmatch.FILEPATHNAME | wcmatch.HIDDEN).match()
    assert result == [os.path.join(root, name)]


@pytest.mark.parametrize('when', ['early', 'scan', 'directory', 'file'])
def test_abort_stops_scanning(tmp_path, monkeypatch, when):
    """Do not scan the root or another directory after a kill request."""

    (tmp_path / 'sub').mkdir()
    (tmp_path / 'first.txt').touch()
    walker = wcmatch.WcMatch(str(tmp_path), '*.txt', flags=wcmatch.RECURSIVE | wcmatch.HIDDEN)
    scanned = []
    scandir = os.scandir

    def track(path):
        """Record actual directory reads, not just the files returned."""

        scanned.append(path)
        if when == 'scan':
            walker.kill()
        return scandir(path)

    def abort(base, name):
        """Abort while validating a directory."""

        walker.kill()
        return True

    monkeypatch.setattr(os, 'scandir', track)
    if when == 'early':
        walker.kill()
    elif when == 'directory':
        walker.on_validate_directory = abort

    for _ in walker.imatch():
        walker.kill()

    assert walker.is_aborted()
    assert len(scanned) == (0 if when == 'early' else 1)


def test_prune_directories_in_one_pass(monkeypatch):
    """Pruning a wide directory should not repeatedly search its remaining children."""

    comparisons = 0

    class Name(str):
        """Count comparisons independently of filesystem and machine speed."""

        __hash__ = str.__hash__

        def __eq__(self, other):
            nonlocal comparisons
            comparisons += 1
            return super().__eq__(other)

    names = [Name(f'{kind}{i}') for i in range(32) for kind in ('keep', 'skip')]

    def walk(root, followlinks):
        """Like `os.walk`, descend into the directories left in the original list."""

        dirs = names.copy()
        yield root, dirs, []
        for name in dirs:
            yield os.path.join(root, name), [], ['file.txt']

    monkeypatch.setattr(os, 'walk', walk)
    flags = wcmatch.RECURSIVE | wcmatch.HIDDEN | wcmatch.SYMLINKS
    walker = wcmatch.WcMatch('.', '*.txt', 'skip*', flags=flags)

    assert walker.match() == [os.path.join('.', f'keep{i}', 'file.txt') for i in range(32)]
    assert comparisons <= len(names)


def test_falsy_skip_record(tmp_path):
    """Only None suppresses a skip record."""

    (tmp_path / 'skip.txt').touch()
    walker = wcmatch.WcMatch(str(tmp_path), '*.py')
    walker.on_skip = lambda base, name: 0

    assert walker.match() == [0]
    assert walker.get_skipped() == 1


@pytest.mark.parametrize('directory', [False, True])
def test_falsy_error_record(tmp_path, directory):
    """Return an empty error record for either kind of validation failure."""

    def fail(base, name):
        """Simulate an error without depending on file permissions."""

        raise OSError(name)

    walker = wcmatch.WcMatch(str(tmp_path), '*.txt', flags=wcmatch.RECURSIVE)
    if directory:
        (tmp_path / 'sub').mkdir()
        (tmp_path / 'sub' / 'nested.txt').touch()
        walker.on_validate_directory = fail
    else:
        (tmp_path / 'file.txt').touch()
        walker.on_validate_file = fail
    walker.on_error = lambda base, name: ''

    assert list(walker.imatch()) == ['']


@pytest.mark.parametrize('slash', ['/', r'\/', r'\/\/'])
def test_escaped_slash_anchors_pattern(tmp_path, slash):
    """A leading slash anchors a pattern to the root directory whether it is escaped or not."""

    (tmp_path / 'sub').mkdir()
    for name in ('a.txt', 'sub/a.txt'):
        (tmp_path / name).touch()

    flags = wcmatch.RECURSIVE | wcmatch.FILEPATHNAME | wcmatch.DIRPATHNAME | wcmatch.MATCHBASE
    root = str(tmp_path / 'a.txt')
    nested = str(tmp_path / 'sub' / 'a.txt')
    assert sorted(wcmatch.WcMatch(str(tmp_path), 'a.txt', flags=flags).match()) == [root, nested]
    assert wcmatch.WcMatch(str(tmp_path), slash + 'a.txt', flags=flags).match() == [root]
    assert wcmatch.WcMatch(str(tmp_path), 'a.txt', slash + 'sub', flags=flags).match() == [root]
