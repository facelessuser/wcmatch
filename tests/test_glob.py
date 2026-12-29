"""
These test cases are taken straight from `cpython` to ensure our glob works as good as the builtin.

Matches close to the normal glob implementation, but there are a few consciously
made difference in implementation.

1. Our glob will often return things like `.` and `..` matching Bash's behavior.
2. We do not normalize out `.` and `..`, so the norm function below just joins.
3. We escape with backslashes not `[]`.
4. A Window's path separator will be two backslashes in a pattern due to escape logic, not one.
"""
import collections
import contextlib
from wcmatch import glob
from wcmatch import pathlib
from wcmatch import _wcparse
from wcmatch import util
import re
import types
import pytest
import os
import shutil
import sys
import unittest
import warnings
import getpass
from collections.abc import MutableMapping

# Below is general helper stuff that Python uses in `unittests`.  As these
# not meant for users, and could change without notice, include them
# ourselves so we aren't surprised later.
TESTFN = '@test'

# Disambiguate `TESTFN` for parallel testing, while letting it remain a valid
# module name.
TESTFN = "{}_{}_tmp".format(TESTFN, os.getpid())


class EnvironmentVarGuard(MutableMapping):
    """
    Class to help protect the environment variable properly.  Can be used as a context manager.

    Directly ripped from Python support tools so that we can actually try and test `~user` expansion.

    Taken from: https://github.com/python/cpython/blob/main/Lib/test/support/os_helper.py.
    """

    def __init__(self):
        """Initialize."""

        self._environ = os.environ
        self._changed = {}

    def __getitem__(self, envvar):
        """Get item."""

        return self._environ[envvar]

    def __setitem__(self, envvar, value):
        """Set item."""

        # Remember the initial value on the first access
        if envvar not in self._changed:
            self._changed[envvar] = self._environ.get(envvar)
        self._environ[envvar] = value

    def __delitem__(self, envvar):
        """Delete item."""

        # Remember the initial value on the first access
        if envvar not in self._changed:
            self._changed[envvar] = self._environ.get(envvar)
        if envvar in self._environ:
            del self._environ[envvar]

    def keys(self):
        """Get keys."""
        return self._environ.keys()

    def __iter__(self):
        """Iterate."""

        return iter(self._environ)

    def __len__(self):
        """Get length."""
        return len(self._environ)

    def set(self, envvar, value):  # noqa: A003
        """Set variable."""

        self[envvar] = value

    def unset(self, envvar):
        """Unset variable."""

        del self[envvar]

    def copy(self):
        """Copy environment."""

        # We do what `os.environ.copy()` does.
        return dict(self)

    def __enter__(self):
        """Enter."""
        return self

    def __exit__(self, *ignore_exc):
        """Exit."""
        for (k, v) in self._changed.items():
            if v is None:
                if k in self._environ:
                    del self._environ[k]
            else:
                self._environ[k] = v
        os.environ = self._environ  # noqa: B003


@contextlib.contextmanager
def change_cwd(path, quiet=False):
    """
    Return a context manager that changes the current working directory.

    Arguments:
    ---------
      path: the directory to use as the temporary current working directory.
      quiet: if False (the default), the context manager raises an exception
        on error.  Otherwise, it issues only a warning and keeps the current
        working directory the same.

    """

    saved_dir = os.getcwd()
    try:
        os.chdir(path)
    except OSError:
        if not quiet:
            raise
        warnings.warn('tests may fail, unable to change CWD to: ' + path,
                      RuntimeWarning, stacklevel=3)
    try:
        yield os.getcwd()
    finally:
        os.chdir(saved_dir)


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


class Options():
    """Test options."""

    def __init__(self, **kwargs):
        """Initialize."""

        self._options = kwargs

    def get(self, key, default=None):
        """Get option value."""

        return self._options.get(key, default)


class _TestGlob:
    """
    Test glob.

    Each list entry in `cases` is run through the `glob`, then the pattern and results are converted
    to bytes and run trough `glob` again. Results are checked against the provided result list.

    There are a couple special types that can be inserted in the case list that can alter
    the behavior of the cases that follow.

    * `Strings`: These will be printed and then the next case will be processed.
    * `Options`: This object takes keyword parameters that are used to alter the next tests options:
        * `absolute`: When joining path parts, due not append to the temporary directory.
        * `skip`: Skip tests when this is enabled.
        * `cwd_temp`: Switch the current working directory to the temp directory instead of having to prepend
            the temp directory to patterns and results.

    Each test case entry (list) is an array of up to 3 parameters (2 minimum).

    * Pattern: a list of path parts that are to be joined with the current OS separator.
    * Expected result (file names matched by the pattern): a list of sub-lists where each sub-list contains
        path parts that are to be joined with the current OS separator.
        Each path represents a full file path to match.
    * Flags

    The default flags are: `GLOBSTAR` | `EXTGLOB` | `BRACE` | `FOLLOW`. If any of these flags are provided in
    a test case, they will disable the default of the same name. All other flags will enable flags as expected.
    """

    DEFAULT_FLAGS = glob.BRACE | glob.EXTGLOB | glob.GLOBSTAR | glob.FOLLOW

    cases = []

    @classmethod
    def norm(cls, *parts):
        """Normalizes file path (in relation to temp directory)."""

        return os.path.join(cls.tempdir, *parts)

    @classmethod
    def res_norm(cls, *parts, absolute=False, mark=False):
        """Normalize results adding a trailing slash if mark flag is enabled."""

        if not absolute:
            path = os.path.join(cls.tempdir, *parts)
        else:
            path = os.path.join(*parts)
        if mark and os.path.isdir(os.path.join(cls.tempdir, *parts)):
            path = os.path.join(path, b'' if isinstance(path, bytes) else '')
        return path

    @classmethod
    def globjoin(cls, *parts):
        """Joins glob path."""

        sep = cls.globsep
        return sep.join(list(parts))

    @classmethod
    def mktemp(cls, *parts):
        """Make temp directory."""

        filename = cls.norm(*parts)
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

    @classmethod
    def setup_class(cls):
        """Setup."""

        cls.default_negate = '**'
        cls.absolute = False
        cls.skip = False
        cls.cwd_temp = False
        cls.just_negative = False
        if os.sep == '/':
            cls.globsep = os.sep
        else:
            cls.globsep = r'\\'
        cls.tempdir = TESTFN + "_dir"
        cls.setup_fs()

    @classmethod
    def setup_fs(cls):
        """Setup file system."""

    @classmethod
    def teardown_class(cls):
        """Cleanup."""

        retry = 3
        while retry:
            try:
                shutil.rmtree(cls.tempdir)
                retry = 0
            except Exception:  # noqa: PERF203
                retry -= 1

    @staticmethod
    def assert_equal(a, b):
        """Assert equal."""

        assert a == b, "Comparison between objects yielded false."

    @staticmethod
    def assert_count_equal(a, b):
        """Assert count equal."""

        c1 = len(list(a)) if isinstance(a, types.GeneratorType) else len(a)
        c2 = len(list(b)) if isinstance(b, types.GeneratorType) else len(b)
        assert c1 == c2, "Length of %d does not equal %d" % (c1, c2)

    @classmethod
    def glob(cls, *parts, **kwargs):
        """Perform a glob with validation."""

        if parts:
            if len(parts) == 1:
                p = parts[0]
            else:
                p = cls.globjoin(*parts)
            if not cls.absolute:
                p = cls.globjoin(cls.tempdir, p)
        else:
            p = cls.tempdir

        res = glob.glob(p, **kwargs)
        print("RESULTS: ", res)
        if res:
            cls.assert_equal({type(r) for r in res}, {str})
        cls.assert_count_equal(glob.iglob(p, **kwargs), res)

        if 'root_dir' in kwargs and kwargs['root_dir'] is not None:
            kwargs['root_dir'] = os.fsencode(kwargs['root_dir'])

        bres = [os.fsencode(x) for x in res]
        cls.assert_count_equal(glob.glob(os.fsencode(p), **kwargs), bres)
        cls.assert_count_equal(glob.iglob(os.fsencode(p), **kwargs), bres)
        if bres:
            cls.assert_equal({type(r) for r in bres}, {bytes})
        return res

    @classmethod
    def nglob(cls, *parts, **kwargs):
        """Perform a glob with validation."""

        if parts:
            if len(parts) == 1:
                p = parts[0]
            else:
                p = cls.globjoin(*parts)
            if not cls.absolute:
                p = cls.globjoin(cls.tempdir, p)
        else:
            p = cls.tempdir

        p = '!' + p
        if not cls.just_negative:
            if not cls.absolute:
                p = [cls.globjoin(cls.tempdir, cls.default_negate), p]
            else:
                p = [cls.default_negate, p]
        else:
            p = [p]
        res = glob.glob(p, **kwargs)
        print("RESULTS: ", sorted(res))
        if res:
            cls.assert_equal({type(r) for r in res}, {str})
        cls.assert_count_equal(glob.iglob(p, **kwargs), res)

        if 'root_dir' in kwargs and kwargs['root_dir'] is not None:
            kwargs['root_dir'] = os.fsencode(kwargs['root_dir'])

        bres = [os.fsencode(x) for x in res]
        cls.assert_count_equal(glob.glob([os.fsencode(x) for x in p], **kwargs), bres)
        cls.assert_count_equal(glob.iglob([os.fsencode(x) for x in p], **kwargs), bres)
        if bres:
            cls.assert_equal({type(r) for r in bres}, {bytes})
        return res

    @classmethod
    def assertSequencesEqual_noorder(cls, l1, l2):
        """Verify lists match (unordered)."""

        l1 = list(l1)
        l2 = list(l2)
        cls.assert_equal(set(l1), set(l2))
        cls.assert_equal(sorted(l1), sorted(l2))

    @classmethod
    def eval_glob_cases(cls, case):
        """Evaluate glob cases."""

        eq = cls.assertSequencesEqual_noorder

        # for case in self.cases:

        if isinstance(case, Options):
            absolute = case.get('absolute')
            if absolute is not None:
                cls.absolute = absolute
            skip = case.get('skip')
            if skip is not None:
                cls.skip = skip
            cwd_temp = case.get('cwd_temp')
            if cwd_temp is not None:
                cls.cwd_temp = cwd_temp
            just_negative = case.get('just_negative')
            if just_negative is not None:
                cls.just_negative = just_negative
            default_negate = case.get('default_negate')
            if default_negate is not None:
                cls.default_negate = default_negate
            pytest.skip("Change Options")

        if cls.skip:
            pytest.skip("Skipped")

        pattern = case[0]

        flags = cls.DEFAULT_FLAGS
        if len(case) > 2:
            flags ^= case[2]
        negative = flags & glob.N

        results = [
            cls.res_norm(*x, absolute=cls.absolute, mark=flags & glob.MARK) for x in case[1]
        ] if case[1] is not None else None

        print("PATTERN: ", pattern)
        print("FLAGS: ", bin(flags))
        print("NEGATIVE: ", bin(negative))
        print("EXPECTED: ", sorted(results) if results is not None else results)

        if cls.cwd_temp:
            if negative:
                res = cls.nglob(*pattern, flags=flags, root_dir=cls.tempdir)
            else:
                res = cls.glob(*pattern, flags=flags, root_dir=cls.tempdir)
        else:
            res = cls.nglob(*pattern, flags=flags) if negative else cls.glob(*pattern, flags=flags)
        if results is not None:
            eq(res, results)
        print('\n')


class Testglob(_TestGlob):
    """
    Test glob.

    See `_TestGlob` class for more information in regards to test case format.
    """

    cases = [
        # Test literal.
        [('a',), [('a',)]],
        [('a', 'D'), [('a', 'D')]],
        [('aab',), [('aab',)]],
        [('zymurgy',), []],
        Options(absolute=True),
        [['*'], None],
        [[os.curdir, '*'], None],
        Options(absolute=False),

        # POSIX
        [('[[:lower:]]',), [('a',)]],

        # Glob one directory
        [('a*',), [('a',), ('aab',), ('aaa',)]],
        [('*a',), [('a',), ('aaa',)]],
        [('.*',), [('.',), ('..',), ('.aa',), ('.bb',)], glob.SCANDOTDIR],
        [('.*',), [('.aa',), ('.bb',)]],
        [('?aa',), [('aaa',)]],
        [('aa?',), [('aaa',), ('aab',)]],
        [('aa[ab]',), [('aaa',), ('aab',)]],
        [('*q',), []],
        [('.',), [('.',)]],
        [('?',), [('a',)]],
        [('[.a]',), [('a',)]],
        [('*.',), []],

        # Glob with braces
        [('{a*,a*}',), [('a',), ('aab',), ('aaa',)]],

        # Glob with braces and "unique" turned off
        [('{a*,a*}',), [('a',), ('aab',), ('aaa',), ('a',), ('aab',), ('aaa',)], glob.Q],

        # Glob with braces and "unique" on while ignoring case
        [('{E*,*F}',), [('EF',)], glob.I],

        # Test recursive glob logic with no symlink following.
        [
            ('**', '*'),
            [
                ('aab',), ('aab', 'F'), ('a',), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'), ('a', 'D'), ('aaa',), ('aaa', 'zzzF'), ('EF',), ('ZZZ',)
            ] if not can_symlink() else [
                ('aab',), ('aab', 'F'), ('a',), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'), ('a', 'D'), ('aaa',), ('aaa', 'zzzF'), ('EF',), ('ZZZ',),
                ('sym1',), ('sym2',), ('sym3',)
            ],
            glob.L
        ],

        [
            ('**',),
            [
                ('',), ('aab',), ('aab', 'F'), ('a',), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'), ('a', 'D'), ('aaa',), ('aaa', 'zzzF'), ('EF',), ('ZZZ',)
            ] if not can_symlink() else [
                ('',), ('aab',), ('aab', 'F'), ('a',), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'), ('a', 'D'), ('aaa',), ('aaa', 'zzzF'), ('EF',), ('ZZZ',),
                ('sym1',), ('sym2',), ('sym3',)
            ],
            glob.L
        ],

        Options(default_negate='**'),
        # Glob inverse
        [
            ('a*', '**'),
            [
                ('EF',), ('ZZZ',), ('',)
            ] if not can_symlink() else [
                ('EF',), ('ZZZ',), ('',), ('sym1',), ('sym3',), ('sym2',),
                ('sym3', 'efg'), ('sym3', 'efg', 'ha'), ('sym3', 'EF')
            ],
            glob.N
        ],

        Options(default_negate='sym3/EF'),
        [
            ('**', 'EF'),
            [],
            glob.N | glob.L
        ],

        [
            ('**', 'EF'),
            [],
            glob.N
        ],

        Options(default_negate='**'),

        # Disable symlinks
        [
            ('a*', '**'),
            [
                ('EF',), ('ZZZ',), ('',)
            ] if not can_symlink() else [
                ('EF',), ('ZZZ',), ('',), ('sym1',), ('sym2',), ('sym3',)
            ],
            glob.N | glob.L
        ],

        Options(cwd_temp=True, absolute=True),
        # Test base matching
        [
            ('*',),
            [
                ('EF',), ('ZZZ',), ('a',), ('a', 'D'), ('a', 'bcd'), ('a', 'bcd', 'EF'),
                ('a', 'bcd', 'efg'), ('a', 'bcd', 'efg', 'ha'), ('aaa',), ('aaa', 'zzzF'), ('aab',),
                ('aab', 'F')
            ] if not can_symlink() else [
                ('EF',), ('ZZZ',), ('a',), ('a', 'D'), ('a', 'bcd'), ('a', 'bcd', 'EF'),
                ('a', 'bcd', 'efg'), ('a', 'bcd', 'efg', 'ha'), ('aaa',), ('aaa', 'zzzF'), ('aab',),
                ('aab', 'F'), ('sym1',), ('sym2',), ('sym3',)
            ],
            glob.L | glob.X
        ],

        # Test that base matching does not occur with a path pattern
        [
            ('aab', '*'),
            [('aab', 'F')],
            glob.L | glob.X
        ],
        Options(cwd_temp=False, absolute=False),

        [
            ('**',),
            [
                ('a', 'bcd', 'EF',), ('a', 'bcd', 'efg', 'ha',), ('a', 'D',),
                ('aaa', 'zzzF',), ('aab', 'F',), ('EF',), ('ZZZ',)
            ] if not can_symlink() else [
                ('a', 'bcd', 'EF',), ('a', 'bcd', 'efg', 'ha',), ('a', 'D',),
                ('aaa', 'zzzF',), ('aab', 'F',), ('EF',), ('sym1',), ('sym2',), ('ZZZ',)
            ],
            glob.L | glob.O
        ],

        # Test nested glob directory
        [
            ('a', 'bcd', 'E*'),
            [('a', 'bcd', 'EF')] if util.is_case_sensitive() else [('a', 'bcd', 'EF'), ('a', 'bcd', 'efg')]
        ],
        [('a', 'bcd', '*g'), [('a', 'bcd', 'efg')]],

        # Test case sensitive and insensitive
        [
            ('a', 'bcd', 'E*'),
            [('a', 'bcd', 'EF')],
            glob.C
        ],
        [
            ('a', 'bcd', 'E*'),
            [('a', 'bcd', 'EF'), ('a', 'bcd', 'efg')],
            glob.I
        ],

        # Test glob directory names.
        [('*', 'D'), [('a', 'D')]],
        [('*', '*a'), []],
        [('a', '*', '*', '*a'), [('a', 'bcd', 'efg', 'ha')]],
        [('?a?', '*F'), [('aaa', 'zzzF'), ('aab', 'F')]],

        # Test glob magic in drive name.
        Options(absolute=True, skip=sys.platform != "win32"),
        [('*:',), []],
        [('?:',), []],
        [(R'\\\\?\\c:\\',), [('\\\\?\\c:\\',)]],
        [(R'\\\\*\\*\\',), []],
        Options(absolute=False, skip=False),

        Options(skip=not can_symlink()),
        # Test broken symlinks
        [('sym*',), [('sym1',), ('sym2',), ('sym3',)]],
        [('sym1',), [('sym1',)]],
        [('sym2',), [('sym2',)]],

        # Test glob symlinks.,
        [('sym3',), [('sym3',)]],
        [('sym3', '*'), [('sym3', 'EF'), ('sym3', 'efg')]],
        [('sym3', ''), [('sym3', '')]],
        [('*', '*F'), [('aaa', 'zzzF'), ('aab', 'F'), ('sym3', 'EF')]],
        Options(skip=False),

        # Test only directories
        [
            ('*', ''),
            [
                ('aab', ''), ('aaa', ''), ('a', '')
            ] if not can_symlink() else [
                ('aab', ''), ('aaa', ''), ('a', ''), ('sym3', '')
            ]
        ],
        Options(skip=util.is_case_sensitive()),
        [
            ('*\\',),
            [
                ("a",), ("aab",), ("aaa",), ("ZZZ",), ("EF",)
            ] if not can_symlink() else [
                ("a",), ("aab",), ("aaa",), ("ZZZ",), ("EF",), ('sym1',), ('sym2',), ('sym3',)
            ]
        ],
        [
            (R'*\\',),
            [
                ('aab', ''), ('aaa', ''), ('a', '')
            ] if not can_symlink() else [
                ('aab', ''), ('aaa', ''), ('a', ''), ('sym3', '')
            ]
        ],
        Options(skip=False),

        # Test `extglob`.
        [('@(a|aa*(a|b))',), [('aab',), ('aaa',), ('a',)]],

        # Test sequences.
        [('[a]',), [('a',)]],
        [('[!b]',), [('a',)]],
        [('[^b]',), [('a',)]],
        [('[!^]',), [('a',)]],
        [('[^!]',), [('a',)]],
        [('[]a]',), [('a',)]],
        [(R'@([\a]|\aaa)',), [('a',), ('aaa',)]],

        Options(absolute=True),
        # Test empty.
        [('',), []],
        Options(absolute=False),

        # Patterns ending with a slash shouldn't match non-directories.
        [('Z*Z', ''), []],
        [('ZZZ', ''), []],
        [('aa*', ''), [('aaa', ''), ('aab', '')]],

        # Test recursion.
        [
            ('**',),
            [
                ('',),
                ('EF',), ('ZZZ',),
                ('a',), ('a', 'D'),
                ('a', 'bcd'),
                ('a', 'bcd', 'EF'),
                ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'),
                ('aaa',), ('aaa', 'zzzF'),
                ('aab',), ('aab', 'F')
            ] if not can_symlink() else [
                ('',),
                ('EF',), ('ZZZ',),
                ('a',), ('a', 'D'),
                ('a', 'bcd'),
                ('a', 'bcd', 'EF'),
                ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'),
                ('aaa',), ('aaa', 'zzzF'),
                ('aab',), ('aab', 'F'),
                ('sym1',), ('sym2',),
                ('sym3',),
                ('sym3', 'EF'),
                ('sym3', 'efg'),
                ('sym3', 'efg', 'ha')
            ]
        ],
        [
            ('**', '**'),
            [
                ('',),
                ('EF',), ('ZZZ',),
                ('a',), ('a', 'D'),
                ('a', 'bcd'),
                ('a', 'bcd', 'EF'),
                ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'),
                ('aaa',), ('aaa', 'zzzF'),
                ('aab',), ('aab', 'F'),
            ] if not can_symlink() else [
                ('',),
                ('EF',), ('ZZZ',),
                ('a',), ('a', 'D'),
                ('a', 'bcd'),
                ('a', 'bcd', 'EF'),
                ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'),
                ('aaa',), ('aaa', 'zzzF'),
                ('aab',), ('aab', 'F'),
                ('sym1',), ('sym2',),
                ('sym3',),
                ('sym3', 'EF'),
                ('sym3', 'efg'),
                ('sym3', 'efg', 'ha')
            ]
        ],
        [
            ('.', '**'),
            [
                ('.', ''),
                ('.', 'EF'), ('.', 'ZZZ'),
                ('.', 'a'), ('.', 'a', 'D'),
                ('.', 'a', 'bcd'),
                ('.', 'a', 'bcd', 'EF'),
                ('.', 'a', 'bcd', 'efg'),
                ('.', 'a', 'bcd', 'efg', 'ha'),
                ('.', 'aaa'), ('.', 'aaa', 'zzzF'),
                ('.', 'aab'), ('.', 'aab', 'F'),
            ] if not can_symlink() else [
                ('.', ''),
                ('.', 'EF'), ('.', 'ZZZ'),
                ('.', 'a'), ('.', 'a', 'D'),
                ('.', 'a', 'bcd'),
                ('.', 'a', 'bcd', 'EF'),
                ('.', 'a', 'bcd', 'efg'),
                ('.', 'a', 'bcd', 'efg', 'ha'),
                ('.', 'aaa'), ('.', 'aaa', 'zzzF'),
                ('.', 'aab'), ('.', 'aab', 'F'),
                ('.', 'sym1'), ('.', 'sym2'),
                ('.', 'sym3'),
                ('.', 'sym3', 'EF'),
                ('.', 'sym3', 'efg'),
                ('.', 'sym3', 'efg', 'ha')
            ]
        ],
        [
            ('**', ''),
            # Directories
            [
                ('',),
                ('a', ''), ('a', 'bcd', ''), ('a', 'bcd', 'efg', ''),
                ('aaa', ''), ('aab', '')
            ] if not can_symlink() else [
                ('',),
                ('a', ''), ('a', 'bcd', ''), ('a', 'bcd', 'efg', ''),
                ('aaa', ''), ('aab', ''),
                ('sym3', ''), ('sym3', 'efg', '')
            ]
        ],
        [
            ('a', '**'),
            [('a', ''), ('a', 'D'), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'), ('a', 'bcd', 'efg', 'ha')]
        ],
        [('a**',), [('a',), ('aaa',), ('aab',)]],
        [
            ('**', 'EF'),
            [('a', 'bcd', 'EF'), ('EF',)] if not can_symlink() else [('a', 'bcd', 'EF'), ('EF',), ('sym3', 'EF')]
        ],
        [
            ('**', '*F'),
            [
                ('a', 'bcd', 'EF'), ('aaa', 'zzzF'), ('aab', 'F'), ('EF',)
            ] if not can_symlink() else [
                ('a', 'bcd', 'EF'), ('aaa', 'zzzF'), ('aab', 'F'), ('EF',), ('sym3', 'EF')
            ]
        ],
        [('**', '*F', ''), []],
        [('**', 'bcd', '*'), [('a', 'bcd', 'EF'), ('a', 'bcd', 'efg')]],
        [('a', '**', 'bcd'), [('a', 'bcd')]],
        Options(cwd_temp=True, absolute=True),
        [
            ('**',),
            [
                ('EF',), ('ZZZ',),
                ('a',), ('a', 'D'),
                ('a', 'bcd'),
                ('a', 'bcd', 'EF'),
                ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'),
                ('aaa',), ('aaa', 'zzzF'),
                ('aab',), ('aab', 'F')
            ] if not can_symlink() else [
                ('EF',), ('ZZZ',),
                ('a',), ('a', 'D'),
                ('a', 'bcd'),
                ('a', 'bcd', 'EF'),
                ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'),
                ('aaa',), ('aaa', 'zzzF'),
                ('aab',), ('aab', 'F'),
                ('sym1',), ('sym2',),
                ('sym3',),
                ('sym3', 'EF'),
                ('sym3', 'efg'),
                ('sym3', 'efg', 'ha')
            ]
        ],
        [
            ('**', '*'),
            [
                ('EF',), ('ZZZ',),
                ('a',), ('a', 'D'),
                ('a', 'bcd'),
                ('a', 'bcd', 'EF'),
                ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'),
                ('aaa',), ('aaa', 'zzzF'),
                ('aab',), ('aab', 'F')
            ] if not can_symlink() else [
                ('EF',), ('ZZZ',),
                ('a',), ('a', 'D'),
                ('a', 'bcd'),
                ('a', 'bcd', 'EF'),
                ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'),
                ('aaa',), ('aaa', 'zzzF'),
                ('aab',), ('aab', 'F'),
                ('sym1',), ('sym2',),
                ('sym3',),
                ('sym3', 'EF'),
                ('sym3', 'efg'),
                ('sym3', 'efg', 'ha')
            ]
        ],
        [
            (os.curdir, '**'),
            [
                ('.', ''),
                ('.', 'EF'), ('.', 'ZZZ'),
                ('.', 'a',), ('.', 'a', 'D'),
                ('.', 'a', 'bcd'),
                ('.', 'a', 'bcd', 'EF'),
                ('.', 'a', 'bcd', 'efg'),
                ('.', 'a', 'bcd', 'efg', 'ha'),
                ('.', 'aaa'), ('.', 'aaa', 'zzzF'),
                ('.', 'aab'), ('.', 'aab', 'F')
            ] if not can_symlink() else [
                ('.', ''),
                ('.', 'EF',), ('.', 'ZZZ'),
                ('.', 'a',), ('.', 'a', 'D'),
                ('.', 'a', 'bcd'),
                ('.', 'a', 'bcd', 'EF'),
                ('.', 'a', 'bcd', 'efg'),
                ('.', 'a', 'bcd', 'efg', 'ha'),
                ('.', 'aaa'), ('.', 'aaa', 'zzzF'),
                ('.', 'aab'), ('.', 'aab', 'F'),
                ('.', 'sym1'), ('.', 'sym2'),
                ('.', 'sym3'),
                ('.', 'sym3', 'EF'),
                ('.', 'sym3', 'efg'),
                ('.', 'sym3', 'efg', 'ha')
            ]
        ],
        [
            (os.curdir, '**', '*'),
            [
                ('.', 'EF'), ('.', 'ZZZ'),
                ('.', 'a',), ('.', 'a', 'D'),
                ('.', 'a', 'bcd'),
                ('.', 'a', 'bcd', 'EF'),
                ('.', 'a', 'bcd', 'efg'),
                ('.', 'a', 'bcd', 'efg', 'ha'),
                ('.', 'aaa'), ('.', 'aaa', 'zzzF'),
                ('.', 'aab'), ('.', 'aab', 'F')
            ] if not can_symlink() else [
                ('.', 'EF',), ('.', 'ZZZ'),
                ('.', 'a',), ('.', 'a', 'D'),
                ('.', 'a', 'bcd'),
                ('.', 'a', 'bcd', 'EF'),
                ('.', 'a', 'bcd', 'efg'),
                ('.', 'a', 'bcd', 'efg', 'ha'),
                ('.', 'aaa'), ('.', 'aaa', 'zzzF'),
                ('.', 'aab'), ('.', 'aab', 'F'),
                ('.', 'sym1'), ('.', 'sym2'),
                ('.', 'sym3'),
                ('.', 'sym3', 'EF'),
                ('.', 'sym3', 'efg'),
                ('.', 'sym3', 'efg', 'ha')
            ]
        ],
        [
            ('**', ''),
            [
                ('a', ''), ('a', 'bcd', ''), ('a', 'bcd', 'efg', ''),
                ('aaa', ''), ('aab', '')
            ] if not can_symlink() else [
                ('a', ''), ('a', 'bcd', ''), ('a', 'bcd', 'efg', ''),
                ('aaa', ''), ('aab', ''),
                ('sym3', ''), ('sym3', 'efg', '')
            ]
        ],
        [
            (os.curdir, '**', ''),
            [
                ('.', ''),
                ('.', 'a', ''), ('.', 'a', 'bcd', ''), ('.', 'a', 'bcd', 'efg', ''),
                ('.', 'aaa', ''), ('.', 'aab', '')
            ] if not can_symlink() else [
                ('.', ''),
                ('.', 'a', ''), ('.', 'a', 'bcd', ''), ('.', 'a', 'bcd', 'efg', ''),
                ('.', 'aaa', ''), ('.', 'aab', ''),
                ('.', 'sym3', ''), ('.', 'sym3', 'efg', '')
            ]
        ],
        [('**', 'zz*F'), [('aaa', 'zzzF')]],
        [('**zz*F',), []],
        [
            ('**', 'EF'),
            [('a', 'bcd', 'EF'), ('EF',)] if not can_symlink() else [('a', 'bcd', 'EF'), ('EF',), ('sym3', 'EF')]
        ],
        Options(just_negative=True, default_negate='**'),
        [
            ('a*', '**'),
            [],
            glob.N
        ],
        Options(just_negative=False, cwd_temp=False, absolute=False),

        # Test the file directly -- without magic.
        [[], [[]]]
    ]

    @classmethod
    def setup_fs(cls):
        """Setup file system."""

        cls.mktemp('a', 'D')
        cls.mktemp('aab', 'F')
        cls.mktemp('.aa', 'G')
        cls.mktemp('.bb', 'H')
        cls.mktemp('aaa', 'zzzF')
        cls.mktemp('ZZZ')
        cls.mktemp('EF')
        cls.mktemp('a', 'bcd', 'EF')
        cls.mktemp('a', 'bcd', 'efg', 'ha')
        cls.can_symlink = can_symlink()
        if cls.can_symlink:
            os.symlink(cls.norm('broken'), cls.norm('sym1'))
            os.symlink('broken', cls.norm('sym2'))
            os.symlink(os.path.join('a', 'bcd'), cls.norm('sym3'))

    @pytest.mark.parametrize("case", cases)
    def test_glob_cases(self, case):
        """Test glob cases."""

        self.eval_glob_cases(case)

    def test_negateall(self):
        """Negate applied to all files."""

        for file in glob.glob('!**/', flags=glob.N | glob.NEGATEALL | glob.G, root_dir=self.tempdir):
            self.assert_equal(os.path.isdir(file), False)

    def test_negateall_bytes(self):
        """Negate applied to all files."""

        for file in glob.glob(b'!**/', flags=glob.N | glob.NEGATEALL | glob.G, root_dir=os.fsencode(self.tempdir)):
            self.assert_equal(os.path.isdir(file), False)

    def test_magic_non_magic(self):
        """Test logic when switching from magic to non-magic patterns."""

        with change_cwd(self.tempdir):
            self.assert_equal(sorted(glob.glob(['**/aab', 'dummy'], flags=glob.G)), ['aab',])

    def test_non_magic_magic(self):
        """Test logic when switching from non-magic to magic patterns."""

        with change_cwd(self.tempdir):
            self.assert_equal(sorted(glob.glob(['dummy', '**/aab'], flags=glob.G)), ['aab',])


class TestGlobStarLong(_TestGlob):
    """Test `***` cases."""

    DEFAULT_FLAGS = glob.BRACE | glob.EXTGLOB | glob.GLOBSTARLONG | glob.MARK | glob.NOUNIQUE

    cases = [
        # Test `globstar` with `globstarlong` enabled
        [
            ('**', '*'),
            [
                ('aab',), ('aab', 'F'), ('a',), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'), ('a', 'D'), ('aaa',), ('aaa', 'zzzF'), ('EF',), ('ZZZ',)
            ] if not can_symlink() else [
                ('aab',), ('aab', 'F'), ('a',), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'), ('a', 'D'), ('aaa',), ('aaa', 'zzzF'), ('EF',), ('ZZZ',),
                ('sym1',), ('sym2',), ('sym3',)
            ]
        ],

        # Test `globstarlong`
        [
            ('***', '*'),
            [
                ('aab',), ('aab', 'F'), ('a',), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'), ('a', 'D'), ('aaa',), ('aaa', 'zzzF'), ('EF',), ('ZZZ',)
            ] if not can_symlink() else [
                ('aab',), ('aab', 'F'), ('a',), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'), ('a', 'D'), ('aaa',), ('aaa', 'zzzF'), ('EF',), ('ZZZ',),
                ('sym1',), ('sym2',), ('sym3',), ('sym3', 'EF'), ('sym3', 'efg'), ('sym3', 'efg', 'ha')
            ]
        ],

        # Enable `FOLLOW`. Should be no changes.
        [
            ('**', '*'),
            [
                ('aab',), ('aab', 'F'), ('a',), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'), ('a', 'D'), ('aaa',), ('aaa', 'zzzF'), ('EF',), ('ZZZ',)
            ] if not can_symlink() else [
                ('aab',), ('aab', 'F'), ('a',), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'), ('a', 'D'), ('aaa',), ('aaa', 'zzzF'), ('EF',), ('ZZZ',),
                ('sym1',), ('sym2',), ('sym3',)
            ],
            glob.L
        ],
        [
            ('***', '*'),
            [
                ('aab',), ('aab', 'F'), ('a',), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'), ('a', 'D'), ('aaa',), ('aaa', 'zzzF'), ('EF',), ('ZZZ',)
            ] if not can_symlink() else [
                ('aab',), ('aab', 'F'), ('a',), ('a', 'bcd'), ('a', 'bcd', 'EF'), ('a', 'bcd', 'efg'),
                ('a', 'bcd', 'efg', 'ha'), ('a', 'D'), ('aaa',), ('aaa', 'zzzF'), ('EF',), ('ZZZ',),
                ('sym1',), ('sym2',), ('sym3',), ('sym3', 'EF'), ('sym3', 'efg'), ('sym3', 'efg', 'ha')
            ],
            glob.L
        ]
    ]

    @classmethod
    def setup_fs(cls):
        """Setup file system."""

        cls.mktemp('a', 'D')
        cls.mktemp('aab', 'F')
        cls.mktemp('.aa', 'G')
        cls.mktemp('.bb', 'H')
        cls.mktemp('aaa', 'zzzF')
        cls.mktemp('ZZZ')
        cls.mktemp('EF')
        cls.mktemp('a', 'bcd', 'EF')
        cls.mktemp('a', 'bcd', 'efg', 'ha')
        cls.can_symlink = can_symlink()
        if cls.can_symlink:
            os.symlink(cls.norm('broken'), cls.norm('sym1'))
            os.symlink('broken', cls.norm('sym2'))
            os.symlink(os.path.join('a', 'bcd'), cls.norm('sym3'))

    @pytest.mark.parametrize("case", cases)
    def test_glob_cases(self, case):
        """Test glob cases."""

        self.eval_glob_cases(case)


class TestGlobMarked(Testglob):
    """Test glob marked."""

    DEFAULT_FLAGS = glob.BRACE | glob.EXTGLOB | glob.GLOBSTAR | glob.FOLLOW | glob.MARK


class TestPathlibNorm(unittest.TestCase):
    """Test normalization cases."""

    def test_norm(self):
        """Test normalization."""

        self.assertEqual(glob.Glob('.')._pathlib_norm('/./test'), '/test')
        self.assertEqual(glob.Glob('.')._pathlib_norm('/.'), '/')
        self.assertEqual(glob.Glob('.')._pathlib_norm('test/.'), 'test')
        self.assertEqual(glob.Glob('.')._pathlib_norm('test/./'), 'test')
        self.assertEqual(glob.Glob('.')._pathlib_norm('./.'), '')
        self.assertEqual(glob.Glob('.')._pathlib_norm('.'), '')
        self.assertEqual(glob.Glob('.')._pathlib_norm('test/./.test/'), 'test/.test')
        self.assertEqual(glob.Glob('.')._pathlib_norm('/.test/'), '/.test')
        self.assertEqual(glob.Glob('.')._pathlib_norm('/../../././.'), '/../..')
        self.assertEqual(glob.Glob('.')._pathlib_norm('./././././'), '')
        self.assertEqual(glob.Glob('.')._pathlib_norm('././../../'), '../..')
        self.assertEqual(glob.Glob('.')._pathlib_norm('/././../../'), '/../..')
        self.assertEqual(glob.Glob('.')._pathlib_norm('/'), '/')
        self.assertEqual(glob.Glob('.')._pathlib_norm('/.'), '/')
        self.assertEqual(glob.Glob('.')._pathlib_norm('./'), '')
        self.assertEqual(glob.Glob('.')._pathlib_norm('./test'), 'test')

    @unittest.skipUnless(sys.platform.startswith('win'), "Windows specific test")
    def test_norm_windows(self):
        """Test normalization on Windows."""

        self.assertEqual(glob.Glob('.')._pathlib_norm('\\.\\test'), '\\test')
        self.assertEqual(glob.Glob('.')._pathlib_norm('\\.'), '\\')
        self.assertEqual(glob.Glob('.')._pathlib_norm('test\\.'), 'test')
        self.assertEqual(glob.Glob('.')._pathlib_norm('test\\.\\'), 'test')
        self.assertEqual(glob.Glob('.')._pathlib_norm('.\\.'), '')
        self.assertEqual(glob.Glob('.')._pathlib_norm('.'), '')
        self.assertEqual(glob.Glob('.')._pathlib_norm('test\\.\\.test\\'), 'test\\.test')
        self.assertEqual(glob.Glob('.')._pathlib_norm('\\.test\\'), '\\.test')
        self.assertEqual(glob.Glob('.')._pathlib_norm('\\..\\..\\.\\.\\.'), '\\..\\..')
        self.assertEqual(glob.Glob('.')._pathlib_norm('.\\.\\.\\.\\.\\'), '')
        self.assertEqual(glob.Glob('.')._pathlib_norm('.\\.\\..\\..\\'), '..\\..')
        self.assertEqual(glob.Glob('.')._pathlib_norm('\\.\\.\\..\\..\\'), '\\..\\..')
        self.assertEqual(glob.Glob('.')._pathlib_norm('\\'), '\\')
        self.assertEqual(glob.Glob('.')._pathlib_norm('\\.'), '\\')
        self.assertEqual(glob.Glob('.')._pathlib_norm('.\\'), '')
        self.assertEqual(glob.Glob('.')._pathlib_norm('.\\test'), 'test')


class TestHidden(_TestGlob):
    """Test hidden specific cases."""

    cases = [
        [('**', '.*'), [('a', '.'), ('a', '..'), ('.aa',), ('.bb',), ('.',), ('..',)], glob.SCANDOTDIR],
        [('*', '.*'), [('a', '.'), ('a', '..')], glob.SCANDOTDIR],
        [('.*',), [('.aa',), ('.bb',), ('.',), ('..',)], glob.SCANDOTDIR],
        [
            ('**', '.*'),
            [
                ('a', '.'), ('a', '..'), ('.aa',), ('.aa', '.'), ('.aa', '..'),
                ('.bb',), ('.bb', '.'), ('.bb', '..'), ('.',), ('..',)
            ],
            glob.D | glob.SCANDOTDIR
        ],
        [
            ('**', '.*|**', '.', '.aa', '.'),
            [
                ('a', '.'), ('a', '..'), ('.aa',), ('.aa', '.'), ('.aa', '..'),
                ('.bb',), ('.bb', '.'), ('.bb', '..'), ('.',), ('..',), ('.', '.aa', '.')
            ],
            glob.D | glob.S | glob.SCANDOTDIR
        ],

        # Test `pathlib` mode. `pathlib` normalizes out `.` directories, so when evaluating unique values,
        # normalize paths with `.`.

        # Prevent matching `.aa` and `.aa/.` (same with `.bb`)
        [('**', '.*'), [('.aa',), ('.bb',)]],
        [('**', '.*'), [('.aa',), ('.bb',)], glob.Z],
        [('**', '.*'), [('.aa',), ('.bb',)], glob.SCANDOTDIR | glob.Z],

        [
            ('**', '.*'),
            [
                ('.aa',), ('.bb',)
            ],
            glob.D
        ],
        # Prevent matching `.aa/.` and `./.aa/.` as they are all the same as `.aa`
        [
            ('**', '.*|**', '.', '.aa', '.'),
            [
                ('.aa',), ('.bb',), ('.', '.aa', '.')
            ],
            glob.D | glob.S
        ],
        # Unique logic is disabled, so we can match `.aa` from one pattern and `./.aa/.` from another pattern.
        # Duplicates are still restricted from a single pattern, so `.aa/.` is not found in the first pattern as
        # `.aa` was already found, but unique results across multi-patterns is not enforced.
        [
            ('**', '.*|**', '.', '.aa', '.'),
            [
                ('.aa',), ('.bb',), ('.', '.aa', '.')
            ],
            glob.D | glob.S | glob.Q
        ],
        # Enable `pathlib` mode to ensure unique across multiple `pathlib` patterns.
        [
            ('**', '.*|**', '.', '.aa', '.'),
            [
                ('.aa',), ('.bb',)
            ],
            glob.D | glob.S | glob._PATHLIB
        ],
        # `NOUNIQUE` disables `pathlib` mode unique filtering.
        [
            ('**', '.*|**', '.', '.aa', '.'),
            [
                ('.aa',), ('.bb',), ('.', '.aa', '.')
            ],
            glob.D | glob.S | glob.Q | glob._PATHLIB
        ],
        # `pathlib` should still filter out duplicates if `.` and trailing slashes are normalized and
        # a single patter is used.
        [
            ('**', '.*'),
            [
                ('.', ), ('..', ), ('.aa',), ('.bb',), ('.bb', '..'),
                ('a', '.'), ('a', '..'), ('.aa', '..')
            ],
            glob.D | glob.S | glob.SCANDOTDIR | glob._PATHLIB
        ],

        Options(default_negate='**/./.*/*'),

        # `SCANDOTDIR` does not change our patterns (the negate pattern for instance),
        # just what is returned when scanning a folder with a wildcard.
        [
            ('**', '.*', '.aa', '*'),
            [
                ('.', '.bb', 'H')
            ],
            glob.D | glob.S | glob.N
        ],

        # Should we allow this? Or should `NODOTDIR` not apply to `NEGATE` patterns.
        [
            ('**', '.*', '.aa', '*'),
            [
                ('.', '.bb', 'H'), ('.', '.aa', 'G')
            ],
            glob.D | glob.S | glob.N | glob.Z
        ],

        Options(default_negate='**')
    ]

    @classmethod
    def setup_fs(cls):
        """Setup file system."""

        cls.mktemp('a', 'D')
        cls.mktemp('a', 'a')
        cls.mktemp('.aa', 'G')
        cls.mktemp('.bb', 'H')

    @pytest.mark.parametrize("case", cases)
    def test_glob_cases(self, case):
        """Test glob cases."""

        self.eval_glob_cases(case)


class TestCWD(_TestGlob):
    """Test files in the current working directory."""

    @classmethod
    def setup_fs(cls):
        """Setup file system."""

        cls.mktemp('a', 'D')
        cls.mktemp('aab', 'F')
        cls.mktemp('.aa', 'G')
        cls.mktemp('.bb', 'H')
        cls.mktemp('aaa', 'zzzF')
        cls.mktemp('ZZZ')
        cls.mktemp('EF')
        cls.mktemp('a', 'bcd', 'EF')
        cls.mktemp('a', 'bcd', 'efg', 'ha')
        cls.can_symlink = can_symlink()
        if cls.can_symlink:
            os.symlink(cls.norm('broken'), cls.norm('sym1'))
            os.symlink('broken', cls.norm('sym2'))
            os.symlink(os.path.join('a', 'bcd'), cls.norm('sym3'))

    def test_dots_cwd(self):
        """Test capture of dot files with recursive glob."""

        with change_cwd(self.tempdir):
            self.assert_equal(sorted(glob.glob(['**/.*', '!**/.', '!**/..'], flags=glob.G | glob.N)), ['.aa', '.bb'])

    def test_cwd(self):
        """Test root level glob on current working directory."""

        with change_cwd(self.tempdir):
            self.assert_equal(glob.glob('EF'), ['EF'])

    def test_cwd_root_dir(self):
        """Test root level glob when we switch directory via `root_dir`."""

        self.assert_equal(glob.glob('EF', root_dir=self.tempdir), ['EF'])

    @pytest.mark.parametrize("pattern, root_dir, expected", [
        ('EF', '', ['EF']),
        ('E*', '', ['EF']),
        ('**/EF', '', ['EF', os.path.join('a', 'bcd', 'EF')]),
        (b'EF', b'', [b'EF']),
        (b'E*', b'', [b'EF']),
        (b'**/EF', b'', [b'EF', os.path.join(b'a', b'bcd', b'EF')]),
    ])
    def test_cwd_empty_root_dir(self, pattern, root_dir, expected):
        """Treat an empty root directory as the current directory."""

        with change_cwd(self.tempdir):
            self.assert_equal(sorted(glob.glob(pattern, root_dir=root_dir, flags=glob.G)), sorted(expected))

    @pytest.mark.skipif(not glob.SUPPORT_DIR_FD, reason="dir_fd is not supported on this system")
    @pytest.mark.parametrize("pattern, root_dir, expected", [
        ('EF', '', ['EF']),
        ('E*', '', ['EF']),
        ('**/EF', '', ['EF', os.path.join('a', 'bcd', 'EF')]),
        (b'EF', b'', [b'EF']),
        (b'E*', b'', [b'EF']),
        (b'**/EF', b'', [b'EF', os.path.join(b'a', b'bcd', b'EF')]),
    ])
    def test_cwd_fd_empty_root_dir(self, pattern, root_dir, expected):
        """Resolve an empty root directory relative to the supplied descriptor."""

        dir_fd = os.open(self.tempdir, os.O_RDONLY | os.O_DIRECTORY)
        try:
            self.assert_equal(
                sorted(glob.glob(pattern, root_dir=root_dir, dir_fd=dir_fd, flags=glob.G)),
                sorted(expected)
            )
        finally:
            os.close(dir_fd)

    def test_cwd_root_dir_pathlike(self):
        """Test root level glob when we switch directory via `root_dir` with a path-like object."""

        self.assert_equal(glob.glob('EF', root_dir=pathlib.Path(self.tempdir)), ['EF'])

    @pytest.mark.skipif(not glob.SUPPORT_DIR_FD, reason="dir_fd is not supported on this system")
    def test_cwd_fd_dir(self):
        """Test file descriptor."""

        dir_fd = os.open(self.tempdir, os.O_RDONLY | os.O_DIRECTORY)
        self.assert_equal(glob.glob('EF', dir_fd=dir_fd), ['EF'])
        os.close(dir_fd)

    @pytest.mark.skipif(not glob.SUPPORT_DIR_FD, reason="dir_fd is not supported on this system")
    @pytest.mark.parametrize("pattern, root_dir, expected", [
        (b'EF', None, [b'EF']),
        (b'E*', None, [b'EF']),
        (b'a/bcd/E*', None, [b'a/bcd/EF']),
        (b'**/EF', None, [b'EF', b'a/bcd/EF']),
        (b'E*', b'a/bcd', [b'EF']),
        ('**/EF', None, ['EF', 'a/bcd/EF']),
    ])
    def test_cwd_fd_dir_name_type(self, pattern, root_dir, expected):
        """Keep descriptor-based directory entries in the pattern's string type."""

        dir_fd = os.open(self.tempdir, os.O_RDONLY | os.O_DIRECTORY)
        try:
            self.assert_equal(
                sorted(glob.glob(pattern, root_dir=root_dir, dir_fd=dir_fd, flags=glob.G)),
                sorted(expected)
            )
        finally:
            os.close(dir_fd)

    @pytest.mark.skipif(not glob.SUPPORT_DIR_FD, reason="dir_fd is not supported on this system")
    @pytest.mark.skipif(sys.platform == "darwin", reason="macOS cannot create file names with undecodable bytes")
    def test_cwd_fd_dir_bytes_surrogateescape(self):
        """Preserve undecodable bytes when scanning through a directory descriptor."""

        name = b'raw-\xff'
        path = os.path.join(os.fsencode(self.tempdir), name)
        with open(path, 'wb'):
            pass
        dir_fd = os.open(self.tempdir, os.O_RDONLY | os.O_DIRECTORY)
        try:
            self.assert_equal(glob.glob(b'raw-*', dir_fd=dir_fd), [name])
        finally:
            os.close(dir_fd)
            os.unlink(path)

    @pytest.mark.skipif(not glob.SUPPORT_DIR_FD, reason="dir_fd is not supported on this system")
    def test_cwd_fd_dir_zero(self):
        """Test file descriptor `0`, which is a valid directory descriptor when standard input was closed."""

        dir_fd = os.open(self.tempdir, os.O_RDONLY | os.O_DIRECTORY)
        stdin = os.dup(0)
        try:
            os.dup2(dir_fd, 0)
            self.assert_equal(glob.glob('EF', dir_fd=0), ['EF'])
        finally:
            os.dup2(stdin, 0)
            os.close(stdin)
            os.close(dir_fd)

    @pytest.mark.skipif(not glob.SUPPORT_DIR_FD, reason="dir_fd is not supported on this system")
    def test_cwd_dir_fd_globmatch(self):
        """Test file descriptor on `globmatch`."""

        dir_fd = os.open(self.tempdir, os.O_RDONLY | os.O_DIRECTORY)
        self.assert_equal(glob.globmatch('EF', 'EF', dir_fd=dir_fd, flags=glob.REALPATH), True)
        os.close(dir_fd)

    @pytest.mark.skipif(glob.SUPPORT_DIR_FD, reason="dir_fd is supported on this system")
    def test_cwd_dir_fd_globmatch_unsupported(self):
        """Test file descriptor on unsupported system."""

        # Windows doesn't support `dir_fd`, let's fabricate a scenario and verify it doesn't match.
        dir_fd = 1
        self.assert_equal(glob.globmatch('EF', 'EF', dir_fd=dir_fd, flags=glob.REALPATH), False)

    @pytest.mark.skipif(not glob.SUPPORT_DIR_FD, reason="dir_fd is not supported on this system")
    def test_cwd_dir_fd_globmatch_no_follow(self):
        """Test file descriptor with `globmatch`, but cover link logic."""

        dir_fd = os.open(self.tempdir, os.O_RDONLY | os.O_DIRECTORY)
        self.assert_equal(
            glob.globmatch('a/bcd/EF', 'a/**/EF', dir_fd=dir_fd, flags=glob.REALPATH | glob.GLOBSTAR),
            True
        )
        os.close(dir_fd)

    @pytest.mark.skipif(glob.SUPPORT_DIR_FD, reason="dir_fd is supported on this system")
    def test_cwd_dir_fd_globmatch_no_follow_unsupported(self):
        """Test file descriptor with `globmatch` on unsupported systems, but cover link logic."""

        # Windows doesn't support `dir_fd`, let's fabricate a scenario and verify it doesn't match.
        dir_fd = 1
        self.assert_equal(
            glob.globmatch('a/bcd/EF', 'a/**/EF', dir_fd=dir_fd, flags=glob.REALPATH | glob.GLOBSTAR),
            False
        )

    @pytest.mark.skipif(not glob.SUPPORT_DIR_FD, reason="dir_fd is not supported on this system")
    def test_cwd_dir_fd_root_dir(self):
        """Test file descriptor and root directory together."""

        dir_fd = os.open(self.tempdir, os.O_RDONLY | os.O_DIRECTORY)
        root_dir = 'a'
        self.assert_equal(glob.glob('bcd/EF', dir_fd=dir_fd, root_dir=root_dir), [os.path.join('bcd', 'EF')])
        os.close(dir_fd)

    @pytest.mark.skipif(not glob.SUPPORT_DIR_FD, reason="dir_fd is not supported on this system")
    def test_cwd_dir_fd_root_dir_globmatch_no_follow(self):
        """Test file descriptor and root directory on `globmatch`, but cover link logic."""

        dir_fd = os.open(self.tempdir, os.O_RDONLY | os.O_DIRECTORY)
        root_dir = 'a'
        self.assert_equal(
            glob.globmatch('bcd/EF', '**/EF', dir_fd=dir_fd, root_dir=root_dir, flags=glob.REALPATH | glob.GLOBSTAR),
            True
        )
        os.close(dir_fd)


class TestCase(_TestGlob):
    """Test files in the current working directory."""

    @classmethod
    def setup_fs(cls):
        """Setup file system."""

        cls.mktemp('a')
        cls.mktemp('A')

    def test_case(self):
        """Test case."""

        # Python actually just assumes Windows is case insensitive and everything else isn't.
        # By default, we assume what Python assumes, but let's check to be sure before we assert.
        if len(os.listdir(self.tempdir)) == 1:
            pytest.skip("Skipped")
        else:
            assert len(glob.glob('*', root_dir=self.tempdir)) == 2

    @pytest.mark.parametrize('patterns', ['*', ['a*', 'A*']], ids=['single', 'multiple'])
    def test_case_unique(self, patterns):
        """Test files that only differ by case are both returned when ignoring case."""

        if len(os.listdir(self.tempdir)) == 1:
            pytest.skip("Skipped")
        else:
            assert sorted(glob.glob(patterns, flags=glob.I, root_dir=self.tempdir)) == ['A', 'a']


@pytest.mark.parametrize(
    ('name', 'literal', 'matched'),
    [
        ('\u0131', 'i', True),
        ('\u0130', 'i', True),
        ('\u017f', 's', True),
        ('\u03c2', '\u03c3', True),
        ('i\u0307', '\u0130', False),
        ('\u212a', 'k', True),
        ('Name', 'name', True),
        ('x', 'i', False)
    ]
)
@pytest.mark.parametrize('layout', ['file', 'directory', 'wildcard-parent'])
def test_case_insensitive_unicode_literals(tmp_path, name, literal, matched, layout):
    """Literal path parts use the same case rules as wildcard parts and `globmatch`."""

    if layout == 'directory':
        relative = os.path.join(name, 'leaf.txt')
        pattern = literal + '/leaf.txt'
    elif layout == 'wildcard-parent':
        relative = os.path.join('sub', name + '.txt')
        pattern = '*/' + literal + '.txt'
    else:
        relative = name + '.txt'
        pattern = literal + '.txt'

    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    expected = [relative] if matched else []

    assert glob.globmatch(relative, pattern, flags=glob.I) == matched
    assert glob.glob(pattern, root_dir=tmp_path, flags=glob.I) == expected
    assert list(glob.iglob(pattern, root_dir=tmp_path, flags=glob.I)) == expected
    assert [os.path.relpath(p, tmp_path) for p in pathlib.Path(tmp_path).glob(pattern, flags=glob.I)] == expected
    assert glob.glob(pattern, root_dir=tmp_path, flags=glob.I | glob.C) == []


@pytest.mark.parametrize('binary', [False, True])
def test_case_insensitive_escaped_literals(tmp_path, binary):
    """Case-insensitive literal matching preserves escaped punctuation and byte patterns."""

    name = 'name[.+].TXT'
    (tmp_path / name).touch()
    root = os.fsencode(tmp_path) if binary else str(tmp_path)
    filename = os.fsencode(name) if binary else name
    pattern = glob.escape(filename.lower())

    assert glob.glob(pattern, root_dir=root, flags=glob.I) == [filename]
    assert glob.glob(pattern, root_dir=root, flags=glob.I | glob.C) == []


class TestGlobCornerCase(_TestGlob):
    """
    Some tests that need a very specific file set to test against for corner cases.

    See `_TestGlob` class for more information in regards to test case format.
    """

    cases = [
        # Test very specific, special cases.
        [('a[/]b',), [('a[', ']b',)]],
        [('@(a/b)',), []],
        [('@(a[/]b)',), []],
        [('test[',), [('test[',)]],
        [(R'a\/b',), [('a', 'b')]],
        [(R'a[\/]b',), [('a[', ']b')]],

        Options(skip=util.is_case_sensitive()),
        [('a[\\',), [('a[',)]],
        [('@(a[\\',), [('@(a[',)]],
        [(R'a[\\',), [('a[', '')]],
        [(R'@(a[\\',), [('@(a[', '')]],
        Options(skip=False)
    ]

    @classmethod
    def setup_fs(cls):
        """Setup file system."""

        cls.mktemp('test[')
        cls.mktemp('a', 'b')
        cls.mktemp('a[', ']b')
        cls.mktemp('@(a', 'b)')
        cls.mktemp('@(a[', ']b)')
        cls.can_symlink = can_symlink()

    @pytest.mark.parametrize("case", cases)
    def test_glob_cases(self, case):
        """Test glob cases."""

        self.eval_glob_cases(case)


class TestGlobCornerCaseMarked(Testglob):
    """Test glob marked."""

    DEFAULT_FLAGS = glob.BRACE | glob.EXTGLOB | glob.GLOBSTAR | glob.FOLLOW | glob.MARK


@pytest.mark.parametrize('encode', [str, os.fsencode], ids=['str', 'bytes'])
@pytest.mark.parametrize(
    'pattern,expected',
    [
        ('[a-}-x]', ['-', 'a', 'b', 'x', 'y', '}']),
        (R'[a-\}-x]', ['-', 'a', 'b', 'x', 'y', '}']),
        (R'[a-\}-x0]', ['-', '0', 'a', 'b', 'x', 'y', '}']),
        (R'[a-\}--0]', ['-', '0', 'a', 'b', 'x', 'y', '}']),
        (R'[a-\]-0]', ['-', '0']),
        (R'[!a-\]-0]', ['5', ']', 'a', 'b', 'x', 'y', '}']),
    ]
)
def test_glob_escaped_range_end(tmp_path, encode, pattern, expected):
    """A hyphen after a range that ends with an escaped character is not a range delimiter."""

    for name in ('-', '0', '5', ']', 'a', 'b', 'x', 'y', '}'):
        (tmp_path / name).touch()

    results = glob.glob(encode(pattern), root_dir=encode(str(tmp_path)))
    assert sorted(results) == sorted(encode(e) for e in expected)


class TestGlobEscapes(unittest.TestCase):
    """Test escaping."""

    def check_escape(self, arg, expected, unix=None):
        """Verify escapes."""

        flags = 0
        if unix is False:
            flags = glob.FORCEWIN
        elif unix is True:
            flags = glob.FORCEUNIX

        self.assertEqual(glob.escape(arg, unix=unix), expected)
        self.assertEqual(glob.escape(os.fsencode(arg), unix=unix), os.fsencode(expected))
        self.assertTrue(
            glob.globmatch(
                arg,
                glob.escape(arg, unix=unix),
                flags=flags
            )
        )

    def test_escape(self):
        """Test path escapes."""

        check = self.check_escape
        check('abc', 'abc')
        check('[', R'\[')
        check('?', R'\?')
        check('*', R'\*')
        check('[[_/*?*/_]]', R'\[\[_/\*\?\*/_\]\]')
        check('/[[_/*?*/_]]/', R'/\[\[_/\*\?\*/_\]\]/')

    @unittest.skipUnless(sys.platform.startswith('win'), "Windows specific test")
    def test_escape_windows(self):
        """Test windows escapes."""

        check = self.check_escape
        check('a:\\?', R'a:\\\?')
        check('b:\\*', R'b:\\\*')
        check('\\\\?\\c:\\?', R'\\\\?\\c:\\\?')
        check('\\\\*\\*\\*', R'\\\\*\\*\\\*')
        check('//?/c:/?', R'//?/c:/\?')
        check('//*/*/*', R'//*/*/\*')
        check('//[^what]/name/temp', R'//[^what]/name/temp')

    def test_escape_forced_windows(self):
        """Test forced windows escapes."""

        check = self.check_escape
        check('a:\\?', R'a:\\\?', unix=False)
        check('b:\\*', R'b:\\\*', unix=False)
        check('\\\\?\\c:\\?', R'\\\\?\\c:\\\?', unix=False)
        check('\\\\*\\*\\*', R'\\\\*\\*\\\*', unix=False)
        check('//?/c:/?', R'//?/c:/\?', unix=False)
        check('//*/*/*', R'//*/*/\*', unix=False)
        check(
            '//./Volume{b75e2c83-0000-0000-0000-602f00000000}/temp',
            R'//./Volume\{b75e2c83-0000-0000-0000-602f00000000\}/temp',
            unix=False
        )
        check('//[^what]/name/temp', R'//[^what]/name/temp', unix=False)

    def test_escape_forced_unix(self):
        """Test forced windows Unix."""

        check = self.check_escape
        check('a:\\?', R'a:\\\?', unix=True)
        check('b:\\*', R'b:\\\*', unix=True)
        check('\\\\?\\c:\\?', R'\\\\\?\\c:\\\?', unix=True)
        check('\\\\*\\*\\*', R'\\\\\*\\\*\\\*', unix=True)
        check('//?/c:/?', R'//\?/c:/\?', unix=True)
        check('//*/*/*', R'//\*/\*/\*', unix=True)
        check('//[^what]/name/temp', R'//\[^what\]/name/temp', unix=True)


class TestWindowsDriveSplit(unittest.TestCase):
    """Test splitting a pattern after a Windows drive."""

    def test_extglob_after_escaped_backslash_drive(self):
        """A drive ending in an escaped backslash does not escape the extended group after it."""

        flags = glob.EXTGLOB | glob.FORCEWIN
        for drive in (R'C:\\', R'\\\\server\\share\\'):
            parts = glob._GlobSplit(drive + '@(a/b)', flags).split()
            expected = glob._GlobSplit(drive.replace(R'\\', '/') + '@(a/b)', flags).split()
            self.assertEqual(len(parts), 2)
            self.assertEqual(parts, expected)


@unittest.skipUnless(sys.platform.startswith('win'), "Windows specific test")
class TestWindowsDriveCase(unittest.TestCase):
    """Test Windows drive case."""

    RE_DRIVE = re.compile(r'((?:\\|/){2}[^\\/]+(?:\\|/){1}[^\\/]+|[a-z]:)((?:\\|/){1}|$)', re.I)

    def test_drive_insensitive(self):
        """Test drive case insensitivity."""

        cwd = os.getcwd()
        filepath = os.path.join(cwd, 'README.md')
        self.assertEqual([filepath], glob.glob(filepath.replace('\\', '\\\\')))
        self.assertEqual(
            [self.RE_DRIVE.sub(lambda m: m.group(0).upper(), filepath)],
            glob.glob(filepath.replace('\\', '\\\\').upper())
        )
        self.assertEqual(
            [self.RE_DRIVE.sub(lambda m: m.group(0).lower(), filepath)],
            glob.glob(filepath.replace('\\', '\\\\').lower())
        )

    def test_drive_sensitive(self):
        """Test drive case sensitivity (they'll be insensitive regardless of case flag)."""

        cwd = os.getcwd()
        filepath = os.path.join(cwd, 'README.md')
        self.assertEqual([filepath], glob.glob(filepath.replace('\\', '\\\\'), flags=glob.C))
        self.assertEqual(
            [self.RE_DRIVE.sub(lambda m: m.group(0).upper(), filepath)],
            glob.glob(self.RE_DRIVE.sub(lambda m: m.group(0).upper(), filepath).replace('\\', '\\\\'), flags=glob.C)
        )
        self.assertEqual(
            [self.RE_DRIVE.sub(lambda m: m.group(0).lower(), filepath)],
            glob.glob(self.RE_DRIVE.sub(lambda m: m.group(0).lower(), filepath).replace('\\', '\\\\'), flags=glob.C)
        )


@skip_unless_symlink
class TestSymlinkLoopGlob(unittest.TestCase):
    """Symlink loop test case."""

    DEFAULT_FLAGS = glob.BRACE | glob.EXTGLOB | glob.GLOBSTAR | glob.FOLLOW

    def globjoin(self, *parts):
        """Joins glob path."""

        sep = os.fsencode(self.globsep) if isinstance(parts[0], bytes) else self.globsep
        return sep.join(list(parts))

    def setUp(self):
        """Setup."""

        if os.sep == '/':
            self.globsep = os.sep
        else:
            self.globsep = r'\\'

    def test_selflink(self):
        """Test self links."""

        tempdir = TESTFN + "_dir"
        os.makedirs(tempdir)
        self.addCleanup(shutil.rmtree, tempdir)
        with change_cwd(tempdir):
            os.makedirs('dir')
            create_empty_file(os.path.join('dir', 'file'))
            os.symlink(os.curdir, os.path.join('dir', 'link'))

            results = glob.glob('**', flags=self.DEFAULT_FLAGS)
            self.assertEqual(len(results), len(set(results)))
            results = set(results)
            depth = 0
            while results:
                path = os.path.join(*(['dir'] + ['link'] * depth))
                self.assertIn(path, results)
                results.remove(path)
                if not results:
                    break
                path = os.path.join(path, 'file')
                self.assertIn(path, results)
                results.remove(path)
                depth += 1

            results = glob.glob(os.path.join('**', 'file'), flags=self.DEFAULT_FLAGS)
            self.assertEqual(len(results), len(set(results)))
            results = set(results)
            depth = 0
            while results:
                path = os.path.join(*(['dir'] + ['link'] * depth + ['file']))
                self.assertIn(path, results)
                results.remove(path)
                depth += 1

            results = glob.glob(self.globjoin('**', ''), flags=self.DEFAULT_FLAGS)
            self.assertEqual(len(results), len(set(results)))
            results = set(results)
            depth = 0
            while results:
                path = os.path.join(*(['dir'] + ['link'] * depth + ['']))
                self.assertIn(path, results)
                results.remove(path)
                depth += 1


@pytest.mark.skipif(sys.platform.startswith('win'), reason="Windows does not allow newlines in file names")
class TestTrailingNewline(unittest.TestCase):
    """Test file names that end with a newline."""

    def setUp(self):
        """Setup."""

        self.tempdir = TESTFN + "_dir"
        os.makedirs(os.path.join(self.tempdir, 'd\n'))
        self.addCleanup(shutil.rmtree, self.tempdir)
        for name in ('a.py', 'b.py\n', '.\n', '..\n', os.path.join('d\n', 'f')):
            create_empty_file(os.path.join(self.tempdir, name))

    def glob(self, pattern, flags=0):
        """Glob in the temporary directory."""

        root_dir = os.fsencode(self.tempdir) if isinstance(pattern, bytes) else self.tempdir
        return sorted(glob.glob(pattern, flags=flags, root_dir=root_dir))

    def test_wildcard_does_not_match_before_newline(self):
        """Test that a wildcard segment does not match a name that only matches without its trailing newline."""

        self.assertEqual(self.glob('*.py'), ['a.py'])
        self.assertEqual(self.glob('b.p[y]'), [])
        self.assertEqual(self.glob('?/f'), [])
        self.assertEqual(self.glob(b'*.py'), [b'a.py'])

    def test_dot_names_with_newline(self):
        """Test that dot names followed by a newline are not treated as `.` and `..`."""

        self.assertEqual(self.glob('*', glob.DOTGLOB), ['.\n', '..\n', 'a.py', 'b.py\n', 'd\n'])
        self.assertEqual(self.glob('!(*.py)', glob.EXTGLOB), ['b.py\n', 'd\n'])
        self.assertEqual(self.glob('?\n/f'), [os.path.join('d\n', 'f')])

    def test_nodir_with_newline(self):
        """Test that `NODIR` excludes directories with a newline in the name."""

        self.assertEqual(self.glob('*', glob.NODIR), ['a.py', 'b.py\n'])
        self.assertEqual(self.glob(b'*', glob.NODIR), [b'a.py', b'b.py\n'])


class TestGlobPaths(unittest.TestCase):
    """Test `glob` paths."""

    def test_escaped_root(self):
        """An escaped leading slash still denotes the root."""

        self.assertEqual(glob.glob(r'\/'), [os.sep])
        self.assertEqual(glob.glob(br'\/'), [os.fsencode(os.sep)])

    @unittest.skipUnless(not sys.platform.startswith('win'), "Linux/Unix specific test")
    def test_root_unix(self):
        """Test that `glob` translates the root properly."""

        # On Linux/Unix, this should translate to the root.
        # Basically, we should not return an empty set.
        results = glob.glob('/*')
        self.assertTrue(len(results) > 0)
        self.assertTrue('/' not in results)

    @unittest.skipUnless(sys.platform.startswith('win'), "Windows specific test")
    def test_root_win(self):
        """Test that `glob` translates the root properly."""

        # On Windows, this should translate to the current drive.
        # Basically, we should not return an empty set.
        results = glob.glob('/*')
        self.assertTrue(len(results) > 0)
        self.assertTrue('\\' not in results)

        results = glob.glob(R'\\*')
        self.assertTrue(len(results) > 0)
        self.assertTrue('\\' not in results)

    def test_start(self):
        """Test that starting directory/files are handled properly."""

        self.assertEqual(
            sorted(['docs', 'wcmatch', 'readme.md']),
            sorted([each.lower() for each in glob.glob(['BAD', 'docs', 'WCMATCH', 'readme.MD'], flags=glob.I)])
        )


class TestExcludes(unittest.TestCase):
    """Test expansion limits."""

    def test_translate_exclude(self):
        """Test excludes."""

        results = glob.glob('**/*.md', exclude='**/README.md', flags=glob.GLOBSTAR)
        self.assertTrue('README.md' not in results)


@unittest.skipUnless(os.path.expanduser('~') != '~', "Requires expand user functionality")
class TestTilde(unittest.TestCase):
    """Test tilde cases."""

    def test_tilde(self):
        """Test tilde."""

        files = os.listdir(os.path.expanduser('~'))
        self.assertEqual(len(glob.glob('~/*', flags=glob.T | glob.D)), len(files))

    def test_tilde_bytes(self):
        """Test tilde in bytes."""

        files = os.listdir(os.path.expanduser(b'~'))
        self.assertEqual(len(glob.glob(b'~/*', flags=glob.T | glob.D)), len(files))

    def test_tilde_user(self):
        """Test tilde user cases."""

        if sys.platform.startswith('win'):
            # In CI, and maybe on other systems, we cannot be sure we'll be able to get the user.
            # So fake it by using our own user name with the current `USERPROFILE` path.
            with EnvironmentVarGuard() as env:
                userpath = os.environ.get('USERPROFILE')
                env.clear()
                user = 'test_user'
                env['USERPROFILE'] = userpath
                env['USERNAME'] = 'test_user'

                files = os.listdir(userpath)
                self.assertEqual(len(glob.glob('~{}/*'.format(user), flags=glob.T | glob.D)), len(files))
        else:
            # Accommodate non-Windows user behavior
            user = None
            if not sys.platform.startswith('win'):
                try:
                    user = getpass.getuser()
                except ModuleNotFoundError:
                    pass

            if user is None:
                # Last ditch effort to get a user.
                user = os.path.basename(os.path.expanduser('~'))

            userpath = os.path.expanduser('~{}'.format(user))
            files = os.listdir(userpath)
            self.assertEqual(len(glob.glob('~{}/*'.format(user), flags=glob.T | glob.D)), len(files))

    def test_tilde_minusnegate(self):
        """Test tilde in an exclusion pattern with `MINUSNEGATE`."""

        self.assertEqual(len(glob.glob(['~/*', '-~/*'], flags=glob.T | glob.D | glob.N | glob.M)), 0)

    def test_tilde_disabled(self):
        """Test when tilde is disabled."""

        self.assertEqual(len(glob.glob('~/*', flags=glob.D)), 0)


class TestExpansionLimit(unittest.TestCase):
    """Test expansion limits."""

    def test_limit_glob(self):
        """Test expansion limit of `glob`."""

        with self.assertRaises(_wcparse.PatternLimitException):
            glob.glob('{1..11}', flags=glob.BRACE, limit=10)

    def test_limit_iglob(self):
        """Test expansion limit of `iglob`."""

        with self.assertRaises(_wcparse.PatternLimitException):
            list(glob.iglob('{1..11}', flags=glob.BRACE, limit=10))

    def test_limit_split(self):
        """Test split limit."""

        with self.assertRaises(_wcparse.PatternLimitException):
            list(glob.iglob('|'.join(['a'] * 11), flags=glob.SPLIT, limit=10))

    def test_limit_brace_glob(self):
        """Test limit with brace and split."""

        with self.assertRaises(_wcparse.PatternLimitException):
            list(
                glob.iglob(
                    '{{{},{}}}'.format('|'.join(['a'] * 6), '|'.join(['a'] * 5)),
                    flags=glob.SPLIT | _wcparse.BRACE,
                    limit=10
                )
            )

    def test_limit_wrap(self):
        """Test limit that wraps internally."""

        with self.assertRaises(_wcparse.PatternLimitException):
            list(
                glob.iglob(
                    ['|'.join(['a'] * 10), '|'.join(['a'] * 5)],
                    flags=glob.SPLIT | _wcparse.BRACE,
                    limit=10
                )
            )


@pytest.mark.parametrize('globber', [glob.glob, glob.iglob], ids=['glob', 'iglob'])
@pytest.mark.parametrize('encode', [str, os.fsencode], ids=['str', 'bytes'])
@pytest.mark.parametrize(
    'patterns, exclude, flags, limit',
    [
        (['a'], ['b'], 0, 1),
        (['a', 'b'], ['c'], 0, 2),
        (['a'], ['b', 'c'], 0, 2),
        (['a'], ['a'], 0, 1),
        (['a', 'a'], ['b'], 0, 2),
        (['{a,b}'], ['c'], glob.BRACE, 2),
        (['a'], ['{b,c}'], glob.BRACE, 2),
        (['a|b'], ['c'], glob.SPLIT, 2),
        (['a'], ['b|c'], glob.SPLIT, 2)
    ],
    ids=['single', 'includes', 'excludes', 'overlap', 'duplicates',
         'brace-includes', 'brace-excludes', 'split-includes', 'split-excludes']
)
def test_glob_exclude_shares_limit(globber, encode, patterns, exclude, flags, limit, tmp_path):
    """Count include and exclude expansions against one budget before scanning."""

    with pytest.raises(_wcparse.PatternLimitException):
        list(globber(
            [encode(p) for p in patterns],
            exclude=[encode(p) for p in exclude],
            root_dir=encode(str(tmp_path)),
            flags=flags,
            limit=limit
        ))


@pytest.mark.parametrize('globber', [glob.glob, glob.iglob], ids=['glob', 'iglob'])
@pytest.mark.parametrize('encode', [str, os.fsencode], ids=['str', 'bytes'])
@pytest.mark.parametrize('limit', [0, -1], ids=['zero', 'negative'])
@pytest.mark.parametrize('exclude', [None, 'c'], ids=['without-exclude', 'with-exclude'])
def test_glob_unlimited_multiple_patterns(globber, encode, limit, exclude, tmp_path):
    """Keep unlimited brace expansion after processing an earlier pattern."""

    for name in ('a', 'b', 'c'):
        (tmp_path / name).touch()
    results = list(globber(
        [encode('a'), encode('{b,c}')],
        exclude=encode(exclude) if exclude is not None else None,
        root_dir=encode(str(tmp_path)),
        flags=glob.BRACE,
        limit=limit
    ))
    expected = ('a', 'b', 'c') if exclude is None else ('a', 'b')
    assert sorted(results) == [encode(name) for name in expected]


@pytest.mark.parametrize('globber', [glob.glob, glob.iglob], ids=['glob', 'iglob'])
@pytest.mark.parametrize('encode', [str, os.fsencode], ids=['str', 'bytes'])
@pytest.mark.parametrize('extra_flags', [0, glob.NODIR], ids=['default', 'nodir'])
def test_glob_exclude_limit_boundary(globber, encode, extra_flags, tmp_path):
    """Allow the exact budget and do not charge an implicit directory filter."""

    for name in ('a', 'b', 'c'):
        (tmp_path / name).touch()
    assert list(globber(
        encode('{a,b}'),
        exclude=encode('b'),
        root_dir=encode(str(tmp_path)),
        flags=glob.BRACE | extra_flags,
        limit=3
    )) == [encode('a')]


@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('dotmatch', [False, True])
def test_optional_group_glob_directory(tmp_path, as_bytes, dotmatch):
    """Directory scans omit hidden entries unless `DOTMATCH` is requested."""

    for name in ['.hidden', 'a.hidden', 'visible']:
        (tmp_path / name).touch()
    flags = glob.EXTGLOB
    expected = ['a.hidden', 'visible']
    if dotmatch:
        flags |= glob.DOTMATCH
        expected.insert(0, '.hidden')
    pattern, root_dir = '?(a)*', str(tmp_path)
    if as_bytes:
        pattern, root_dir = pattern.encode(), os.fsencode(root_dir)
        expected = [name.encode() for name in expected]

    assert sorted(glob.glob(pattern, root_dir=root_dir, flags=flags)) == expected


@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('dotmatch', [False, True])
@pytest.mark.parametrize('pattern', ['*.env', '?(old-)@(*.env)', '@(*).env', '?(a)*.env', '*@(*.env)'])
def test_wildcard_start_glob_directory(tmp_path, as_bytes, dotmatch, pattern):
    """Directory scans do not let a wildcard that matches nothing reveal a hidden entry."""

    for name in ['.env', 'a.env', '.notes.env']:
        (tmp_path / name).touch()
    flags = glob.EXTGLOB
    expected = ['a.env']
    if dotmatch:
        flags |= glob.DOTMATCH
        expected = ['.env', '.notes.env', 'a.env']
    root_dir = str(tmp_path)
    if as_bytes:
        pattern, root_dir = pattern.encode(), os.fsencode(root_dir)
        expected = [name.encode() for name in expected]

    assert sorted(glob.glob(pattern, root_dir=root_dir, flags=flags)) == expected


@pytest.mark.parametrize('globber', [glob.glob, glob.iglob], ids=['glob', 'iglob'])
@pytest.mark.parametrize('encode', [str, os.fsencode], ids=['str', 'bytes'])
@pytest.mark.parametrize('target_is_directory', [False, True], ids=['file', 'directory'])
@pytest.mark.parametrize('suffix, flags', [('**', glob.GLOBSTAR), ('***', glob.GLOBSTARLONG)])
def test_globstar_requires_directory_prefix(tmp_path, globber, encode, target_is_directory, suffix, flags):
    """A literal prefix of a recursive glob must name a directory."""

    target = tmp_path / 'target'
    if target_is_directory:
        target.mkdir()
    else:
        target.touch()
    expected = [encode(os.path.join('target', ''))] if target_is_directory else []

    assert list(globber(
        encode('target/' + suffix), root_dir=encode(str(tmp_path)), flags=flags
    )) == expected


@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize('root_kind', ['missing', 'file', 'directory'])
@pytest.mark.parametrize('globber', [glob.glob, glob.iglob])
def test_scandotdir_requires_directory_scan(tmp_path, as_bytes, root_kind, globber):
    """Synthetic dot entries are only returned for directories that can be scanned."""

    root = tmp_path / 'root'
    if root_kind == 'file':
        root.touch()
    elif root_kind == 'directory':
        root.mkdir()
    pattern, root_dir = '.*', str(root)
    expected = ['.', '..'] if root_kind == 'directory' else []
    if as_bytes:
        pattern, root_dir = pattern.encode(), os.fsencode(root_dir)
        expected = [name.encode() for name in expected]

    assert sorted(globber(pattern, root_dir=root_dir, flags=glob.SCANDOTDIR)) == expected


@pytest.mark.parametrize('encode', [str, os.fsencode], ids=['str', 'bytes'])
@pytest.mark.parametrize('root_kind', ['missing', 'file', 'directory'])
def test_literal_dot_prefix_requires_directory_root(tmp_path, encode, root_kind):
    """Literal dot prefixes must exist relative to the selected root directory."""

    root = tmp_path / 'root'
    if root_kind == 'file':
        root.touch()
    elif root_kind == 'directory':
        root.mkdir()
    root_dir = encode(str(root))
    for pattern in ['./', '../', './**', './***']:
        expected = [encode(os.path.join('..' if pattern == '../' else '.', ''))] if root_kind == 'directory' else []
        for globber in (glob.glob, glob.iglob):
            assert list(globber(encode(pattern), root_dir=root_dir, flags=glob.GLOBSTARLONG)) == expected
        assert glob.globfilter(
            expected, encode(pattern), root_dir=root_dir, flags=glob.GLOBSTARLONG | glob.REALPATH
        ) == expected


@pytest.mark.skipif(not glob.SUPPORT_DIR_FD, reason='Requires directory descriptor support')
@pytest.mark.parametrize('encode', [str, os.fsencode], ids=['str', 'bytes'])
def test_literal_dot_prefix_respects_dir_fd(tmp_path, encode):
    """Check special directory prefixes relative to the directory descriptor."""

    (tmp_path / 'file').touch()
    (tmp_path / 'directory').mkdir()
    dir_fd = os.open(tmp_path, os.O_RDONLY)
    try:
        for name in ['missing', 'file', 'directory']:
            expected = [encode(os.path.join('.', ''))] if name == 'directory' else []
            for globber in (glob.glob, glob.iglob):
                assert list(globber(encode('./**'), root_dir=encode(name), dir_fd=dir_fd, flags=glob.G)) == expected
    finally:
        os.close(dir_fd)


class TestInputTypes(unittest.TestCase):
    """Test input types."""

    def test_cwd_root_dir_pathlike_bytes_str(self):
        """Test root level glob when we switch directory via `root_dir` with a path-like object."""

        with self.assertRaises(TypeError):
            glob.glob(b'docs/*', root_dir=pathlib.Path('.'))

    def test_cwd_root_dir_bytes_str(self):
        """Test root level glob when we switch directory via `root_dir` with a path-like object."""

        with self.assertRaises(TypeError):
            glob.glob(b'docs/*', root_dir='.')

    def test_cwd_root_dir_str_bytes(self):
        """Test root level glob when we switch directory via `root_dir` with a path-like object."""

        with self.assertRaises(TypeError):
            glob.glob('docs/*', root_dir=b'.')

    def test_cwd_root_dir_empty(self):
        """Test empty patterns with current working directory."""

        self.assertEqual(glob.glob([], root_dir='.'), [])


@pytest.mark.parametrize('as_bytes', [False, True])
@pytest.mark.parametrize(
    'pattern,expected',
    [
        ('**/*/**/*.txt', {'a/a/x.txt': 2, 'a/a/a/x.txt': 3}),
        ('**/a/**/*.txt', {'a/a/x.txt': 2, 'a/a/a/x.txt': 3}),
        ('**/*/**/*/**/*.txt', {'a/a/x.txt': 1, 'a/a/a/x.txt': 3}),
        (
            '**/a/**',
            {
                'a/': 1, 'a/a': 1, 'a/a/': 1, 'a/a/x.txt': 2, 'a/a/a': 2, 'a/a/a/': 1, 'a/a/a/x.txt': 3
            }
        ),
        ('**/*/**/../x.txt', {'a/a/a/../x.txt': 3})
    ]
)
def test_overlapping_globstar_results(tmp_path, as_bytes, pattern, expected):
    """A result is unique by default, otherwise it is returned once for each way the pattern matches it."""

    (tmp_path / 'a' / 'a' / 'a').mkdir(parents=True)
    (tmp_path / 'a' / 'a' / 'x.txt').touch()
    (tmp_path / 'a' / 'a' / 'a' / 'x.txt').touch()
    root = str(tmp_path)
    expected = {os.path.join(*k.split('/')): v for k, v in expected.items()}
    if as_bytes:
        root = os.fsencode(root)
        pattern = os.fsencode(pattern)
        expected = {os.fsencode(k): v for k, v in expected.items()}

    results = glob.glob(pattern, root_dir=root, flags=glob.GLOBSTAR)
    assert sorted(results) == sorted(expected)

    results = glob.glob(pattern, root_dir=root, flags=glob.GLOBSTAR | glob.NOUNIQUE)
    assert collections.Counter(results) == expected


@pytest.mark.parametrize('flags', [0, glob.NOUNIQUE, glob.FOLLOW])
@pytest.mark.parametrize(
    'pattern',
    ['**/*.txt', '**/*/*.txt', '**/b/**/*.txt', '**/*/**/*.txt', '**/*/**/*/**/*.txt']
)
def test_globstar_lists_each_directory_once(tmp_path, monkeypatch, pattern, flags):
    """No matter how many ways there are to reach a directory, it should only be searched once."""

    (tmp_path / 'b' / 'b' / 'b' / 'b').mkdir(parents=True)
    (tmp_path / 'b' / 'b' / 'b' / 'b' / 'x.txt').touch()

    listed = []
    scandir = os.scandir

    def record(path):
        listed.append(path)
        return scandir(path)

    monkeypatch.setattr('wcmatch.glob.os.scandir', record)

    assert glob.glob(pattern, root_dir=str(tmp_path), flags=glob.GLOBSTAR | flags)
    assert len(listed) == len(set(listed)) == 5


def _unique_tree(root):
    """Create a tree where there is often more than one way to reach a file."""

    (root / 'a' / 'a' / '.h').mkdir(parents=True)
    for name in ('x.txt', 'a/a/x.txt', 'a/a/.h/x.txt'):
        (root / name).touch()


@pytest.mark.parametrize('flags', [0, glob.SCANDOTDIR, glob.SCANDOTDIR | glob.NODOTDIR, glob.NODOTDIR])
@pytest.mark.parametrize(
    'pattern',
    ['**', '**/', '**/*.txt', '**/*/**/*.txt', '**/a/**', 'a/**/', '*/a/*', '**/./**/*.txt']
)
def test_single_pattern_keeps_no_results(tmp_path, pattern, flags):
    """A single pattern that cannot find duplicates should return unique results without retaining them."""

    _unique_tree(tmp_path)
    walker = glob.Glob(pattern, root_dir=str(tmp_path), flags=glob.GLOBSTAR | flags)
    results = list(walker.glob())

    assert results
    assert len(results) == len(set(results))
    assert not walker.seen


@pytest.mark.parametrize(
    'pattern,flags',
    [
        ('**/a/**/', 0),
        ('**/a/**', glob.MARK),
        ('**/a/**/', glob.SCANDOTDIR)
    ]
)
def test_single_pattern_filters_duplicates(tmp_path, pattern, flags):
    """A single pattern that can find the same path in two ways must filter the results."""

    _unique_tree(tmp_path)
    flags |= glob.GLOBSTAR
    results = glob.glob(pattern, root_dir=str(tmp_path), flags=flags)
    assert len(results) == len(set(results))

    # Confirm that this is a case with duplicates to filter.
    repeats = glob.glob(pattern, root_dir=str(tmp_path), flags=flags | glob.NOUNIQUE)
    assert len(repeats) > len(set(repeats))
    assert set(repeats) == set(results)


@pytest.mark.parametrize(
    'pattern,flags',
    [
        ('**/a/**', 0),
        ('**/a/**/', 0),
        ('**/./**/*.txt', 0),
        ('**/.*/**/*.txt', glob.SCANDOTDIR),
        ('**/*/**/*.txt', glob.SCANDOTDIR),
        ('**/*.txt', 0)
    ]
)
def test_single_pattern_pathlib_unique(tmp_path, pattern, flags):
    """`pathlib` normalizes paths, but should still only return unique results."""

    _unique_tree(tmp_path)
    results = list(pathlib.Path(str(tmp_path)).glob(pattern, flags=glob.GLOBSTAR | flags))
    assert results
    assert len(results) == len(set(results))


@pytest.mark.parametrize(
    'patterns,flags',
    [
        (['**/*.txt', 'a/**'], 0),
        ('{**/*.txt,a/**}', glob.BRACE),
        ('**/*.txt|a/**', glob.SPLIT)
    ]
)
def test_multiple_patterns_keep_results(tmp_path, patterns, flags):
    """Multiple patterns must retain results to filter duplicates."""

    _unique_tree(tmp_path)
    walker = glob.Glob(patterns, root_dir=str(tmp_path), flags=glob.GLOBSTAR | flags)
    results = list(walker.glob())

    assert len(results) == len(set(results))
    assert walker.seen


@pytest.mark.parametrize('pattern', ['*', '@(*)', '!(x)', '?(x)*', '*(?)', '@(.|..)'])
def test_groups_do_not_return_special_directories(tmp_path, pattern):
    """Unlike `fnmatch`, `.` and `..` are directories, so a pattern that starts with a group never returns them."""

    (tmp_path / '.a').touch()
    flags = glob.EXTGLOB | glob.DOTGLOB | glob.SCANDOTDIR
    expected = [] if pattern == '@(.|..)' else ['.a']
    assert glob.glob(pattern, root_dir=str(tmp_path), flags=flags) == expected
    assert glob.globfilter(['.', '..', '.a'], pattern, flags=glob.EXTGLOB | glob.DOTGLOB) == expected


class _FakeEntry:
    """Minimal directory entry for simulating POSIX filenames with backslashes on any platform."""

    def __init__(self, name, is_dir=False):
        """Initialize."""

        self.name = name
        self._is_dir = is_dir

    def is_dir(self):
        """Return whether entry is a directory."""

        return self._is_dir

    def is_symlink(self):
        """Return whether entry is a symlink."""

        return False

    def is_junction(self):
        """Return whether entry is a junction."""

        return False

    def stat(self, *, follow_symlinks=True):
        """Return a minimal stat object."""

        return types.SimpleNamespace(st_reparse_tag=0)


def _mock_scandir(entries):
    """Create a fake `os.scandir` returning the given entries."""

    class _FakeScan:
        def __enter__(self):
            return iter(entries)

        def __exit__(self, *args):
            return False

    return lambda path: _FakeScan()


@pytest.mark.parametrize('as_bytes', [False, True], ids=['str', 'bytes'])
def test_unix_glob_nodir_keeps_backslash_files(tmp_path, monkeypatch, as_bytes):
    """On POSIX, `NODIR` must not treat regular files containing backslashes as directories."""

    monkeypatch.setattr(util, 'platform', lambda: 'linux')
    entries = [
        _FakeEntry('foo\\'),
        _FakeEntry('a\\.'),
        _FakeEntry('a\\..'),
        _FakeEntry('.\\'),
        _FakeEntry('..\\'),
        _FakeEntry('sub', is_dir=True),
    ]
    monkeypatch.setattr(glob.os, 'scandir', _mock_scandir(entries))

    pattern = b'*' if as_bytes else '*'
    root_dir = os.fsencode(tmp_path) if as_bytes else str(tmp_path)
    results = glob.glob(pattern, root_dir=root_dir, flags=glob.NODIR | glob.DOTGLOB)
    expected = ['foo\\', 'a\\.', 'a\\..', '.\\', '..\\']
    if as_bytes:
        expected = [os.fsencode(name) for name in expected]

    assert sorted(results) == sorted(expected)


@pytest.mark.parametrize('as_bytes', [False, True], ids=['str', 'bytes'])
def test_unix_glob_pathlib_norm_preserves_backslashes(tmp_path, monkeypatch, as_bytes):
    """On POSIX, `pathlib` deduplication must not treat backslashes as path separators."""

    monkeypatch.setattr(util, 'platform', lambda: 'linux')
    names = ['a\\', 'a\\.', 'a\\b', 'a\\.\\b', '.\\a', 'a']
    monkeypatch.setattr(glob.os, 'scandir', _mock_scandir([_FakeEntry(n) for n in names]))

    patterns = [b'*', b'*a*'] if as_bytes else ['*', '*a*']
    root_dir = os.fsencode(tmp_path) if as_bytes else str(tmp_path)
    walker = glob.Glob(patterns, root_dir=root_dir, flags=glob._PATHLIB | glob.DOTGLOB)
    results = list(walker.glob())
    expected = [os.fsencode(n) for n in names] if as_bytes else names

    assert sorted(results) == sorted(expected)
    if as_bytes:
        assert walker._pathlib_norm(b'./a') == b'a'
        assert walker._pathlib_norm(b'a/./b') == b'a/b'
        assert walker._pathlib_norm(b'a/.') == b'a'
        assert walker._pathlib_norm(b'a\\.') == b'a\\.'
        assert walker._pathlib_norm(b'a\\.\\b') == b'a\\.\\b'
        assert walker._pathlib_norm(b'.\\a') == b'.\\a'
    else:
        assert walker._pathlib_norm('./a') == 'a'
        assert walker._pathlib_norm('a/./b') == 'a/b'
        assert walker._pathlib_norm('a/.') == 'a'
        assert walker._pathlib_norm('a\\.') == 'a\\.'
        assert walker._pathlib_norm('a\\.\\b') == 'a\\.\\b'
        assert walker._pathlib_norm('.\\a') == '.\\a'


@pytest.mark.parametrize('as_bytes', [False, True], ids=['str', 'bytes'])
def test_windows_glob_uses_windows_nodir_and_pathlib_norm(tmp_path, monkeypatch, as_bytes):
    """On Windows, `Glob` must continue using Windows-aware `NODIR` and `pathlib` normalization."""

    monkeypatch.setattr(util, 'platform', lambda: 'windows')
    pattern = b'*' if as_bytes else '*'
    root_dir = os.fsencode(tmp_path) if as_bytes else str(tmp_path)
    walker = glob.Glob(pattern, root_dir=root_dir, flags=glob.NODIR | glob._PATHLIB)

    if as_bytes:
        assert walker.re_no_dir is _wcparse.RE_WIN_NO_DIR[util.BYTES]
        assert walker.re_pathlib_norm is glob._RE_WIN_PATHLIB_DOT_NORM[util.BYTES]
        assert walker._pathlib_norm(b'a\\.\\b') == b'a\\b'
        assert walker._pathlib_norm(b'a\\.') == b'a'
    else:
        assert walker.re_no_dir is _wcparse.RE_WIN_NO_DIR[util.UNICODE]
        assert walker.re_pathlib_norm is glob._RE_WIN_PATHLIB_DOT_NORM[util.UNICODE]
        assert walker._pathlib_norm('a\\.\\b') == 'a\\b'
        assert walker._pathlib_norm('a\\.') == 'a'


@pytest.mark.skipif(sys.platform.startswith('win'), reason='Windows forbids backslashes in file names')
def test_posix_real_backslash_files_nodir_and_pathlib(tmp_path):
    """Real POSIX files containing backslashes work with `NODIR` and `pathlib.Path.glob`."""

    names = ['foo\\', 'a\\', 'a\\.', 'a\\..', 'a\\b', 'a\\.\\b', '.\\a', 'a']
    for name in names:
        (tmp_path / name).touch()
    (tmp_path / 'sub').mkdir()

    assert sorted(glob.glob('*', root_dir=str(tmp_path), flags=glob.NODIR | glob.DOTGLOB)) == sorted(names)
    assert sorted(
        glob.glob(b'*', root_dir=os.fsencode(tmp_path), flags=glob.NODIR | glob.DOTGLOB)
    ) == sorted(os.fsencode(n) for n in names)

    pathlib_results = list(pathlib.Path(str(tmp_path)).glob(['*', '*a*'], flags=pathlib.NODIR | pathlib.DOTGLOB))
    assert sorted(p.name for p in pathlib_results) == sorted(names)
