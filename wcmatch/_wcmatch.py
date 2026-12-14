"""Handle path matching."""
from __future__ import annotations
import re
import os
import stat
import copyreg
import functools
from . import util
from typing import Pattern, Match, AnyStr, Generic, Iterable, Any, Literal, overload

# `O_DIRECTORY` may not always be defined
DIR_FLAGS = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0)
# Right half can return an empty set if not supported
SUPPORT_DIR_FD = {os.open, os.stat} <= os.supports_dir_fd and os.scandir in os.supports_fd

RE_WIN_MOUNT = (
    re.compile(r'\\|/|[a-z]:(?:\\|/|$)', re.I),
    re.compile(br'\\|/|[a-z]:(?:\\|/|$)', re.I)
)
RE_MOUNT = (
    re.compile(r'/'),
    re.compile(br'/')
)
RE_WIN_SPLIT = (
    re.compile(r'\\|/'),
    re.compile(br'\\|/')
)
RE_SPLIT = (
    re.compile(r'/'),
    re.compile(br'/')
)
RE_WIN_STRIP = (
    r'\\/',
    br'\\/'
)
RE_STRIP = (
    r'/',
    br'/'
)


# Marks where a captured `globstar` consumes each character, which is where specific symlinks can be forbidden.
# It is a regular expression comment, so it does not change what a pattern matches.
GSTAR_MARK = '(?#gs)'


@functools.lru_cache(maxsize=256, typed=True)
def _forbid_globstar_links(pattern: Pattern[AnyStr], prefixes: tuple[AnyStr, ...]) -> Pattern[AnyStr]:
    """
    Create a pattern that does not let captured `globstar`s consume the given symlinks.

    Each prefix is the text before the name of a symlink in the file name. A `globstar` is not allowed to consume a
    character that follows exactly that text, which keeps it from consuming that symlink.

    Atomic groups are removed, as a `globstar` that may not consume a symlink may need to give up text that the first
    match of the text between two `globstar`s left to it. Without the restriction, they find the same matches.
    """

    if isinstance(pattern.pattern, bytes):
        mark = GSTAR_MARK.encode('latin-1')  # type: Any
        atomic = b'(?>'  # type: Any
        plain = b'(?:'  # type: Any
        forbid = b''.join(b'(?<!\\A' + re.escape(p) + b')' for p in prefixes)  # type: Any
    else:
        mark = GSTAR_MARK
        atomic = '(?>'
        plain = '(?:'
        forbid = ''.join(r'(?<!\A' + re.escape(p) + ')' for p in prefixes)
    return re.compile(pattern.pattern.replace(atomic, plain).replace(mark, forbid), pattern.flags)


def root_is_dir(root: AnyStr | None, dir_fd: int | None = None) -> bool:
    """
    Check that the root directory exists and is a directory.

    Windows normalizes `.` and `..` away before checking a path exists, so a relative path under a bad root
    can appear to exist. Validating the root itself first avoids that.
    """

    try:
        return stat.S_ISDIR(os.stat(root or os.curdir, dir_fd=dir_fd if SUPPORT_DIR_FD else None).st_mode)
    except (OSError, ValueError):
        return False


class _Match(Generic[AnyStr]):
    """Match the given pattern."""

    def __init__(
        self,
        filename: AnyStr,
        include: tuple[Pattern[AnyStr], ...],
        exclude: tuple[Pattern[AnyStr], ...] | None,
        real: bool,
        path: bool,
        follow: bool
    ) -> None:
        """Initialize."""

        self.filename = filename  # type: AnyStr
        self.include = include  # type: tuple[Pattern[AnyStr], ...]
        self.exclude = exclude  # type: tuple[Pattern[AnyStr], ...] | None
        self.real = real
        self.path = path
        self.follow = follow
        self.ptype: Literal[0, 1] = util.BYTES if isinstance(self.filename, bytes) else util.UNICODE

    def _find_link(
        self,
        m: Match[AnyStr],
        filename: AnyStr,
        is_win: bool,
        symlinks: dict[tuple[int | None, AnyStr], bool],
        root: AnyStr,
        dir_fd: int | None
    ) -> int:
        """
        Find the first symlink that a captured `globstar` traversed.

        Return the index in the file name where the symlink's name starts, or `-1` if there are none.
        """

        split = (RE_WIN_SPLIT if is_win else RE_SPLIT)[self.ptype]  # type: Any
        strip = (RE_WIN_STRIP if is_win else RE_STRIP)[self.ptype]  # type: Any

        end = len(filename) - 1
        for i, star in enumerate(m.groups(), 1):
            if star:
                # A globstar group that reaches the end of the path either stops just
                # before the final separator of a directory, or extends to the end of
                # a file's name. Its last component is the matched entry itself, which
                # may be a symlink: only symlinks in earlier components mean the
                # globstar actually traversed a link.
                at_end = m.end(i) == end or m.end(i) == len(filename)
                parts = split.split(star.strip(strip))
                base = os.path.join(root, filename[:m.start(i)])
                cursor = m.start(i)
                last_part = len(parts)
                for j, part in enumerate(parts, 1):
                    start = filename.index(part, cursor)
                    cursor = start + len(part)
                    base = os.path.join(base, part)
                    if at_end and j == last_part:
                        continue
                    key = (dir_fd, base)
                    is_link = symlinks.get(key, None)
                    if is_link is None:
                        if dir_fd is None:
                            # Junctions are treated the same as symlinks.
                            is_link = util.is_link(base)
                        else:
                            try:
                                st = os.lstat(base, dir_fd=dir_fd)
                            except (OSError, ValueError):  # pragma: no cover
                                is_link = False
                            else:
                                is_link = stat.S_ISLNK(st.st_mode)
                        symlinks[key] = is_link
                    if is_link:
                        return start
        return -1

    def _fs_match(
        self,
        pattern: Pattern[AnyStr],
        filename: AnyStr,
        is_win: bool,
        follow: bool,
        symlinks: dict[tuple[int | None, AnyStr], bool],
        root: AnyStr,
        dir_fd: int | None
    ) -> bool:
        """
        Match path against the pattern.

        Since `globstar` doesn't match symlinks (unless `FOLLOW` is enabled), we must look for symlinks.
        If we identify a symlink in a `globstar` match, we know this result should not actually match.

        We only check for the symlink if we know we are looking at a directory.
        And we only call `lstat` if we can't find it in the cache.

        We know we need to check the directory if:

        1. If the match has not reached the end of the path and directory is in `globstar` match.
        2. Or the match is at the end of the path and the directory is not the last part of `globstar` match.

        A regular expression only gives us one way to split the path between the `globstar`s and the rest of the
        pattern, but a different split may avoid the symlink. For instance, `**/*/**/*.css` can match
        `assets/linked/app.css` with `*` matching the symlink `linked`, but the regular expression may first choose
        to have the second `**` consume it. `glob` explores every split, so when a symlink is found, we match
        again with `globstar`s forbidden from consuming that symlink to find another split.
        """

        m = pattern.fullmatch(filename)
        if not m:
            return False
        if follow:
            return True

        prefixes = []  # type: list[AnyStr]
        while m:
            try:
                link = self._find_link(m, filename, is_win, symlinks, root, dir_fd)
            except OSError:  # pragma: no cover
                return False
            if link < 0:
                return True
            prefixes.append(filename[:link])
            m = _forbid_globstar_links(pattern, tuple(prefixes)).fullmatch(filename)

        return False

    def _match_real(
        self,
        symlinks: dict[tuple[int | None, AnyStr], bool],
        root: AnyStr,
        dir_fd: int | None
    ) -> bool:
        """Match real filename includes and excludes."""

        is_win = util.platform() == "windows"

        if isinstance(self.filename, bytes):
            sep = b'/'
            is_dir = (RE_WIN_SPLIT if is_win else RE_SPLIT)[1].match(self.filename[-1:]) is not None
        else:
            sep = '/'
            is_dir = (RE_WIN_SPLIT if is_win else RE_SPLIT)[0].match(self.filename[-1:]) is not None

        try:
            if dir_fd is None:
                is_file_dir = os.path.isdir(os.path.join(root, self.filename))
            else:
                try:
                    st = os.stat(os.path.join(root, self.filename), dir_fd=dir_fd)
                except (OSError, ValueError):  # pragma: no cover
                    is_file_dir = False
                else:
                    is_file_dir = stat.S_ISDIR(st.st_mode)
        except OSError:  # pragma: no cover
            return False

        if not is_dir and is_file_dir:
            is_dir = True
            filename = self.filename + sep
        else:
            filename = self.filename

        matched = False
        for pattern in self.include:
            if self._fs_match(pattern, filename, is_win, self.follow, symlinks, root, dir_fd):
                matched = True
                break

        if matched:
            if self.exclude:
                for pattern in self.exclude:
                    if self._fs_match(pattern, filename, is_win, True, symlinks, root, dir_fd):
                        matched = False
                        break

        return matched

    def match(
        self,
        root_dir: AnyStr | None = None,
        dir_fd: int | None = None,
        root_ok: bool | None = None,
        symlinks: dict[tuple[int | None, AnyStr], bool] | None = None
    ) -> bool:
        """
        Match.

        `root_ok` can be provided if the caller has already verified the root is a directory,
        which saves checking it again for every file name. `symlinks` can be provided to share
        which paths are symlinks between the file names matched in a single operation.
        """

        if self.real:
            if isinstance(self.filename, bytes):
                root = root_dir if root_dir is not None else b'.'  # type: AnyStr
            else:
                root = root_dir if root_dir is not None else '.'

            if dir_fd is not None and not SUPPORT_DIR_FD:
                dir_fd = None

            path_type = bytes if isinstance(self.filename, bytes) else str
            if not isinstance(root, path_type):
                raise TypeError(
                    "The filename and root directory should be of the same type, not {} and {}".format(
                        type(self.filename), type(root_dir)
                    )
                )

            if self.include and not isinstance(self.include[0].pattern, path_type):
                raise TypeError(
                    "The filename and pattern should be of the same type, not {} and {}".format(
                        type(self.filename), type(self.include[0].pattern)
                    )
                )

            re_mount = (RE_WIN_MOUNT if util.platform() == "windows" else RE_MOUNT)[self.ptype]  # type: Pattern[AnyStr]  # type: ignore[assignment]
            is_abs = re_mount.match(self.filename) is not None

            if is_abs:
                exists = os.path.lexists(self.filename)
            else:
                if root_ok is None:
                    root_ok = root_is_dir(root, dir_fd)

                if not root_ok:
                    exists = False
                elif dir_fd is None:
                    exists = os.path.lexists(os.path.join(root, self.filename))
                else:
                    try:
                        os.lstat(os.path.join(root, self.filename), dir_fd=dir_fd)
                    except (OSError, ValueError):  # pragma: no cover
                        exists = False
                    else:
                        exists = True

            if exists:
                if symlinks is None:
                    symlinks = {}
                return self._match_real(symlinks, root, dir_fd)
            else:
                return False

        matched = False
        for pattern in self.include:
            if pattern.fullmatch(self.filename):
                matched = True
                break

        if matched:
            matched = True
            if self.exclude:
                for pattern in self.exclude:
                    if pattern.fullmatch(self.filename):
                        matched = False
                        break
        return matched


class WcRegexp(util.Immutable, Generic[AnyStr]):
    """File name match object."""

    _include: tuple[Pattern[AnyStr], ...]
    _exclude: tuple[Pattern[AnyStr], ...] | None
    _real: bool
    _path: bool
    _follow: bool
    _hash: int

    __slots__ = ("_include", "_exclude", "_real", "_path", "_follow", "_hash")

    def __init__(
        self,
        include: tuple[Pattern[AnyStr], ...],
        exclude: tuple[Pattern[AnyStr], ...] | None = None,
        real: bool = False,
        path: bool = False,
        follow: bool = False
    ):
        """Initialization."""

        super().__init__(
            _include=include,
            _exclude=exclude,
            _real=real,
            _path=path,
            _follow=follow,
            _hash=hash(
                (
                    type(self),
                    type(include), include,
                    type(exclude), exclude,
                    type(real), real,
                    type(path), path,
                    type(follow), follow
                )
            )
        )

    def __hash__(self) -> int:
        """Hash."""

        return self._hash

    def __len__(self) -> int:
        """Length."""

        return len(self._include) + (len(self._exclude) if self._exclude is not None else 0)

    def __eq__(self, other: Any) -> bool:
        """Equal."""

        return (
            isinstance(other, WcRegexp) and
            self._include == other._include and
            self._exclude == other._exclude and
            self._real == other._real and
            self._path == other._path and
            self._follow == other._follow
        )

    def __ne__(self, other: Any) -> bool:
        """Equal."""

        return (
            not isinstance(other, WcRegexp) or
            self._include != other._include or
            self._exclude != other._exclude or
            self._real != other._real or
            self._path != other._path or
            self._follow != other._follow
        )

    def match(
        self,
        filename: AnyStr | os.PathLike[AnyStr],
        root_dir: AnyStr | os.PathLike[AnyStr] | None = None,
        dir_fd: int | None = None
    ) -> bool:
        """Filter filenames."""

        return _Match(
            os.fspath(filename),
            self._include,
            self._exclude,
            self._real,
            self._path,
            self._follow
        ).match(
            root_dir=os.fspath(root_dir) if root_dir is not None else None,
            dir_fd=dir_fd
        )

    @overload
    def filter(
        self,
        filenames: Iterable[AnyStr],
        root_dir: AnyStr | os.PathLike[AnyStr] | None = None,
        dir_fd: int | None = None
    ) ->  list[AnyStr]:
        ...

    @overload
    def filter(
        self,
        filenames: Iterable[os.PathLike[AnyStr]],
        root_dir: AnyStr | os.PathLike[AnyStr] | None = None,
        dir_fd: int | None = None
    ) ->  list[os.PathLike[AnyStr]]:
        ...

    @overload
    def filter(
        self,
        filenames: Iterable[AnyStr | os.PathLike[AnyStr]],
        root_dir: AnyStr | os.PathLike[AnyStr] | None = None,
        dir_fd: int | None = None
    ) ->  list[AnyStr | os.PathLike[AnyStr]]:
        ...

    def filter(
        self,
        filenames: Iterable[AnyStr] | Iterable[os.PathLike[AnyStr]] | Iterable[AnyStr | os.PathLike[AnyStr]],
        root_dir: AnyStr | os.PathLike[AnyStr] | None = None,
        dir_fd: int | None = None
    ) ->  list[AnyStr] | list[os.PathLike[AnyStr]] | list[AnyStr | os.PathLike[AnyStr]]:
        """Filter filenames."""

        rdir = os.fspath(root_dir) if root_dir is not None else None
        # The root is the same for every file name, so only check it once.
        root_ok = root_is_dir(rdir, dir_fd) if self._real else None
        # File names often share directories, so only check each one for being a symlink once per call.
        symlinks = {}  # type: dict[tuple[int | None, AnyStr], bool]
        matches = [
            filename
            for filename in filenames
            if _Match(
                os.fspath(filename),
                self._include,
                self._exclude,
                self._real,
                self._path,
                self._follow
            ).match(
                root_dir=rdir,
                dir_fd=dir_fd,
                root_ok=root_ok,
                symlinks=symlinks
            )
        ]
        return matches


class WcMatcher(util.Immutable, Generic[AnyStr]):
    """Pre-compiled matcher object."""

    _matcher: WcRegexp[AnyStr]
    _hash: int

    __slots__ = ('_matcher', '_hash')

    def __init__(self, matcher: WcRegexp[AnyStr]) -> None:
        """Initialize."""

        super().__init__(
            _matcher=matcher,
            _hash=hash(
                (
                    type(self),
                    type(matcher), matcher,
                )
            )
        )

    def __hash__(self) -> int:
        """Hash."""

        return self._hash

    def __eq__(self, other: Any) -> bool:
        """Equal."""

        return (
            isinstance(other, WcMatcher) and
            self._matcher == other._matcher
        )

    def __ne__(self, other: Any) -> bool:
        """Equal."""

        return (
            not isinstance(other, WcMatcher) or
            self._matcher != other._matcher
        )


copyreg.pickle(WcRegexp, lambda p: (WcRegexp, (p._include, p._exclude, p._real, p._path, p._follow)))
