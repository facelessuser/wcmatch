# `wcmatch.pathlib`

```py
from wcmatch import pathlib
```

> [!new] New 5.0
> `wcmatch.pathlib` was added in `wcmatch` 5.0.

## Overview

`pathlib` is a library that contains subclasses of Python's [`pathlib`][pathlib] `Path` and `PurePath` classes, and
their Posix and Windows subclasses, with the purpose of overriding the default `glob` behavior with Wildcard Match's
very own [`glob`](./glob.md). This allows a user of `pathlib` to use all of the glob enhancements that Wildcard Match
provides. This includes features such as extended glob patterns, brace expansions, and more.

This documentation does not mean to exhaustively describe the [`pathlib`][pathlib] library, just the differences
introduced by Wildcard Match's implementation. Please check out Python's [`pathlib`][pathlib] documentation to learn
more about [`pathlib`][pathlib] in general. Also, to learn more about the underlying glob library being used, check out
the documentation for Wildcard Match's [`glob`](./glob.md).

## Multi-Pattern Limits

Many of the API functions allow passing in multiple patterns or using either [`BRACE`](#brace) or
[`SPLIT`](#split) to expand a pattern in to more patterns. The number of allowed patterns is limited `1000`, but
you can raise or lower this limit via the keyword option `limit`. If you set `limit` to `0`, there will
be no limit.

> [!new] New 6.0
> The imposed pattern limit and corresponding `limit` option was introduced in 6.0.

### Differences

The API is the same as Python's default [`pathlib`][pathlib] except for the few differences related to file globbing and
matching:

-   Each `pathlib` object's [`glob`](#glob), [`rglob`](#rglob), and [`match`](#match) methods are now
    driven by the [`wcmatch.glob`](./glob.md) library. As a result, some of the defaults and accepted parameters are
    different. Also, many new optional features can be enabled via [flags](#flags).

-   [`glob`](#glob), [`rglob`](#rglob), and  [`match`](#match) can take a single string pattern or a list
    of patterns. They also accept [flags](#flags) via the `flags` keyword. This matches the interfaces found detailed in
    our [`glob`](./glob.md) documentation.

-   [`glob`](#glob), [`rglob`](#rglob), and [`match`](#match) do not enable [`GLOBSTAR`](#globstar)
    or [`DOTGLOB`](#dotglob) by default. These flags must be passed in to take advantage of this functionality.

-   A [`globmatch`](#globmatch) function has been added to `PurePath` classes (and `Path` classes which are derived from
    `PurePath`) which is like [`match`](#match) except performs a "full" match. Python 3.13 added a similar
    function called [`full_match`](#full_match) which came long after our [`globmatch`](#globmatch) support was added.
    In recent versions we've also added [`full_match`](#full_match) as an alias to our [`globmatch`](#globmatch)
    function. See [`match`](#match), [`globmatch`](#globmatch), and [`full_match`](#full_match) for more information.

-   If file searching methods ([`glob`](#glob) and [`rglob`](#rglob)) are given multiple patterns, they will
    ensure duplicate results are filtered out. This only occurs when more than one inclusive pattern is given, or a
    pattern is expanded into multiple, inclusive patterns via [`BRACE`](#brace) or [`SPLIT`](#split). When
    this occurs, an internal set is kept to track the results returned so that duplicates can be filtered. This will not
    occur if only a single, inclusive pattern is given or the [`NOUNIQUE`](#nounique) flag is specified, with the few
    exceptions described under [`NOUNIQUE`](#nounique).

-   Python's [`pathlib`][pathlib] has logic to ignore `.` when used as a directory in both the file path and glob
    pattern. We do not alter how [`pathlib`][pathlib] stores paths, but our implementation allows explicit use of `.` as
    a literal directory and will match accordingly. With that said, since [`pathlib`][pathlib] normalizes paths by
    removing `.` directories, in most cases, you won't notice the difference, except when it comes to a path that is
    literally just `.`.

    Python's default glob:

    ```py play
    import pathlib
    list(pathlib.Path('.').glob('docs/./src'))
    ```

    Ours:

    ```py play
    from wcmatch import pathlib
    list(pathlib.Path('.').glob('docs/./src'))
    ```

    Python's default glob:

    ```py play exceptions
    import pathlib
    pathlib.Path('.').match('.')
    ```

    Ours:

    ```py play
    from wcmatch import pathlib
    pathlib.Path('.').match('.')
    ```

### Similarities

-   [`glob`](#glob), [`rglob`](#rglob), and [`match`](#match) should mimic the basic behavior of
    Python's original [`pathlib`][pathlib] library, just with the enhancements and configurability that Wildcard
    Match's [`glob`](./glob.md) provides.

-   [`glob`](#glob) and [`rglob`](#rglob) will yield an iterator of the results.

-   [`rglob`](#rglob) will exhibit the same *recursive* behavior.

-   [`match`](#match) will match using the same *recursive* behavior as [`rglob`](#rglob).

## Classes

#### `pathlib.PurePath` {: #purepath}

`PurePath` is Wildcard Match's version of Python's `PurePath` class. Depending on the system, it will create either a
[`PureWindowsPath`](#purewindowspath) or a [`PurePosixPath`](#pureposixpath) object. Both objects will
utilize [`wcmatch.glob`](./glob.md) for all glob related actions.

`PurePath` objects do **not** touch the filesystem. They include the methods [`match`](#match) and
[`globmatch`](#globmatch) (amongst others). You can force the path to access the filesystem if you give either
function the [`REALPATH`](#realpath) flag. We do not restrict this, but we do not enable it by default.
[`REALPATH`](#realpath) simply forces the match to check the filesystem to see if the file exists and is a
directory or not.

```py play
from wcmatch import pathlib
pathlib.PurePath('docs/src')
```

`PurePath` classes implement the [`match`](#match) and [`globmatch`](#globmatch) methods:

```py play
from wcmatch import pathlib
p = pathlib.PurePath('docs/src')
p.match('src')
p.globmatch('**/src', flags=pathlib.GLOBSTAR)
```

#### `pathlib.PureWindowsPath` {: #purewindowspath}

`PureWindowsPath` is Wildcard Match's version of Python's `PureWindowsPath`. The `PureWindowsPath` class is useful if
you'd like to have the ease that `pathlib` offers when working with a path, but don't want it to access the filesystem.
This is also useful if you'd like to manipulate Windows path strings on a Posix system. This class will utilize Wildcard
Match's [`glob`](./glob.md) for all glob related actions. The class is subclassed from [`PurePath`](#purepath).

```py play
from wcmatch import pathlib
import os
os.name
pathlib.PureWindowsPath('c:/some/path')
```

#### `pathlib.PurePosixPath` {: #pureposixpath}

`PurePosixPath` is Wildcard Match's version of Python's `PurePosixPath`. The `PurePosixPath` class is useful if
you'd like to have the ease that `pathlib` offers when working with a path, but don't want it to access the filesystem.
This is also useful if you'd like to manipulate Posix path strings on a Windows system. This class will utilize Wildcard
Match's [`glob`](./glob.md) for all glob related actions. The class is subclassed from [`PurePath`](#purepath).

```py play
from wcmatch import pathlib
import os
os.name
pathlib.PurePosixPath('/usr/local/bin')
```

#### `pathlib.Path` {: #path}

`Path` is Wildcard Match's version of Python's `Path` class. Depending on the system, it will create either a
[`WindowsPath`](#windowspath) or a [`PosixPath`](#posixpath) object. Both objects will
utilize [`wcmatch.glob`](./glob.md) for all glob related actions.

`Path` classes are subclassed from the [`PurePath`](#purepath) objects, so you get all the features of the `Path`
class in addition to the [`PurePath`](#purepath) class features. `Path` objects have access to the filesystem.
They include the [`PurePath`](#purepath) methods [`match`](#match) and [`globmatch`](#globmatch)
(amongst others). Since these methods are [`PurePath`](#purepath) methods, they do not touch the filesystem. But,
you can force them to access the filesystem if you give either function the [`REALPATH`](#realpath) flag. We do
not restrict this, but we do not enable it by default. [`REALPATH`](#realpath) simply forces the match to check
the filesystem to see if the file exists and is a directory or not.

```py play
from wcmatch import pathlib
pathlib.PurePath('docs/src')
```

`Path` classes implement the [`glob`](#glob) and [`globmatch`](#rglob) methods:

```py play
from wcmatch import pathlib
p = pathlib.Path('docs/src')
p.match('src')
p.globmatch('**/src', flags=pathlib.GLOBSTAR)
list(p.glob('**/*.txt', flags=pathlib.GLOBSTAR))
list(p.rglob('*.txt'))
```

#### `pathlib.WindowsPath` {: #windowspath}

`WindowsPath` is Wildcard Match's version of Python's `WindowsPath`. The `WindowsPath` class is useful if you'd like to
have the ease that `pathlib` offers when working with a path and be able to manipulate or gain access to information
of a real file. You cannot instantiate this class on a Posix system. This class will utilize Wildcard Match's
[`glob`](./glob.md) for all glob related actions. The class is subclassed from [`Path`](#path).

#### `pathlib.PosixPath` {: #posixpath}

`PosixPath` is Wildcard Match's version of Python's `PosixPath`. The `PosixPath` class is useful if you'd like to
have the ease that `pathlib` offers when working with a path and be able to manipulate or gain access to information
of a real file. You cannot instantiate this class on a Windows system. This class will utilize Wildcard Match's
[`glob`](./glob.md) for all glob related actions. The class is subclassed from [`Path`](#path).

## Methods

#### `PurePath.match` {: #match}

```py
def match(self, patterns, *, flags=0, limit=1000, exclude=None):
```

`match` takes a pattern (or list of patterns), and flags.  It also allows configuring the [max pattern
limit](#multi-pattern-limits). Exclusion patterns can be specified via the `exclude` parameter which takes a pattern or
a list of patterns. It will return a boolean indicating whether the object's file path was matched by the pattern(s).

`match` mimics Python's `pathlib` version of `match`. Python's `match` uses a right to left evaluation that behaves
like [`rglob`](#rglob) but as a matcher instead of a globbing function. Wildcard Match emulates this behavior as well.
What this means is that when provided with a path `some/path/name`, the patterns `name`, `path/name` and `some/path/name`
will all match. Essentially, it matches what [`rglob`](#rglob) returns.

`match` does not access the filesystem, but you can force the path to access the filesystem if you give it the
[`REALPATH`](#realpath) flag. We do not restrict this, but we do not enable it by default.
[`REALPATH`](#realpath) simply forces the match to check the filesystem to see if the file exists, if it is a
directory or not, and whether it is a symlink.

Since [`Path`](#path) is derived from [`PurePath`](#purepath), this method is also available in
[`Path`](#path) objects.

```py play
from wcmatch import pathlib
p = pathlib.PurePath('docs/src')
p.match('src')
```

> [!new] New 6.0
> `limit` was added in 6.0.

> [!new] New 8.4
> `exclude` parameter was added.

#### `PurePath.globmatch` {: #globmatch}

```py
def globmatch(self, patterns, *, flags=0, limit=1000, exclude=None):
```

`globmatch` takes a pattern (or list of patterns), and flags.  It also allows configuring the [max pattern
limit](#multi-pattern-limits). Exclusion patterns can be specified via the `exclude` parameter which takes a pattern or
a list of patterns. It will return a boolean indicating whether the objects file path was matched by the pattern(s).

`globmatch` is similar to [`match`](#match) except it does not use the same recursive logic that
[`match`](#match) does. In all other respects, it behaves the same.

`globmatch` does not access the filesystem, but you can force the path to access the filesystem if you give it the
[`REALPATH`](#realpath) flag. We do not restrict this, but we do not enable it by default.
[`REALPATH`](#realpath) simply forces the match to check the filesystem to see if the file exists, if it is a
directory or not, and whether it is a symlink.

Since [`Path`](#path) is derived from  [`PurePath`](#purepath), this method is also available in
[`Path`](#path) objects.

```py play
from wcmatch import pathlib
p = pathlib.PurePath('docs/src')
p.globmatch('**/src', flags=pathlib.GLOBSTAR)
```

> [!new] New 6.0
> `limit` was added in 6.0.

> [!new] New 8.4
> `exclude` parameter was added.

#### `PurePath.full_match` {: #full_match}

> [!new] New 10.0

```py
def full_match(self, patterns, *, flags=0, limit=1000, exclude=None):
```

Python 3.13 added the new `full_match` method to `PurePath` objects. Essentially, this does for normal `pathlib`
what our existing `PurePath.globmatch` has been doing prior to Python 3.13. We've added an alias for
`PurePath.full_match` that redirects to [`PurePath.globmatch`](#globmatch) for completeness.

#### `Path.glob` {: #glob}

```py
def glob(self, patterns, *, flags=0, limit=1000, exclude=None):
```

`glob` takes a pattern (or list of patterns) and flags. It also allows configuring the [max pattern
limit](#multi-pattern-limits). It will crawl the file system, relative to the current [`Path`](#path) object, returning
a generator of [`Path`](#path) objects. If a file/folder matches any regular, inclusion pattern, it is considered a
match.  If a file matches *any* exclusion pattern (specified via `exclude` or using negation patterns when enabling the
[`NEGATE`](#negate) flag), then it will not be returned.

This method calls our own [`iglob`](./glob.md#iglob) implementation, and as such, should behave in the same manner
in respect to features, the one exception being that instead of returning path strings in the generator, it will return
[`Path`](#path) objects.

The one difference between this `glob` and the [`iglob`](./glob.md#iglob) API is that this function does not accept
the `root_dir` parameter. All searches are relative to the object's path, which is evaluated relative to the current
working directory.

```py play
from wcmatch import pathlib
p = pathlib.Path('docs/src')
list(p.glob('**/*.txt', flags=pathlib.GLOBSTAR))
```

> [!new] New 6.0
> `limit` was added in 6.0.

> [!new] New 8.4
> `exclude` parameter was added.

#### `Path.rglob` {: #rglob}

```py
def rglob(self, patterns, *, flags=0, limit=1000, exclude=None):
```

`rglob` takes a pattern (or list of patterns) and flags. It also allows configuring the [max pattern
limit](#multi-pattern-limits). It will crawl the file system, relative to the current [`Path`](#path) object, returning
a generator of [`Path`](#path) objects. If a file/folder matches any regular patterns, it is considered a match.  If a
file matches *any* exclusion pattern (specified via `exclude` or using negation patterns when enabling the
[`NEGATE`](#negate) flag), then it will be not be returned.

`rglob` mimics Python's [`pathlib`][pathlib] version of `rglob` in that it uses a recursive logic. What this means is
that when you are matching a path in the form `some/path/name`, the patterns `name`, `path/name` and `some/path/name`
will all match. Essentially, the pattern behaves as if a [`GLOBSTAR`](#globstar) pattern of `**/` was added at
the beginning of the pattern.

`rglob` is similar to [`glob`](#glob) except for the use of recursive logic. In all other respects, it behaves
the same.

```py play
from wcmatch import pathlib
p = pathlib.Path('docs/src')
list(p.rglob('*.txt'))
```

> [!new] New 6.0
> `limit` was added in 6.0.

> [!new] New 8.4
> `exclude` parameter was added.

## Flags

#### `pathlib.CASE, pathlib.C` {: #case}

`CASE` forces case sensitivity. `CASE` has higher priority than [`IGNORECASE`](#ignorecase).

On Windows, drive letters (`C:`) and UNC sharepoints (`//host/share`) portions of a path will still be treated case
insensitively, but the rest of the path will have case sensitive logic applied.

#### `pathlib.IGNORECASE, pathlib.I` {: #ignorecase}

`IGNORECASE` forces case insensitivity. [`CASE`](#case) has higher priority than `IGNORECASE`.

#### `pathlib.RAWCHARS, pathlib.R` {: #rawchars}

`RAWCHARS` causes string character syntax to be parsed in raw strings: `#!py r'\u0040'` --> `#!py r'@'`. This will
handle standard string escapes and Unicode including `#!py r'\N{CHAR NAME}'`.

#### `pathlib.NEGATE, pathlib.N` {: #negate}

`NEGATE` causes patterns that start with `!` to be treated as exclusion patterns. A pattern of `!*.py` would exclude any
Python files. Exclusion patterns cannot be used by themselves though, and must be paired with a normal, inclusion
pattern, either by utilizing the [`SPLIT`](#split) flag, or providing multiple patterns in a list. Assuming the
[`SPLIT`](#split) flag, this means using it in a pattern such as `inclusion|!exclusion`.

If it is desired, you can force exclusion patterns, when no inclusion pattern is provided, to assume all files match
unless the file matches the excluded pattern. This is done with the [`NEGATEALL`](#negateall) flag.

`NEGATE` enables [`DOTGLOB`](#dotglob) in all exclude patterns, this cannot be disabled. This will not affect the
inclusion patterns.

If `NEGATE` is set and exclusion patterns are passed via a matching or glob function's `exclude` parameter, `NEGATE`
will be ignored and the `exclude` patterns will be used instead. Either `exclude` or `NEGATE` should be used, not both.

#### `pathlib.NEGATEALL, pathlib.A` {: #negateall}

`NEGATEALL` can force exclusion patterns, when no inclusion pattern is provided, to assume all files match unless the
file matches the excluded pattern. Essentially, it means if you use a pattern such as `!*.md`, it will assume two
patterns were given: `**` and `!*.md`, where `!*.md` is applied to the results of `**`, and `**` is specifically treated
as if [`GLOBSTAR`](#globstar) was enabled.

Dot files will not be returned unless [`DOTGLOB`](#dotglob) is enabled. Symlinks will also be ignored in the
return unless [`FOLLOW`](#follow) is enabled.

#### `pathlib.MINUSNEGATE, pathlib.M` {: #minusnegate}

When `MINUSNEGATE` is used with [`NEGATE`](#negate), exclusion patterns are recognized by a pattern starting with
`-` instead of `!`. This plays nice with the extended glob feature which already uses `!` in patterns such as `!(...)`.

#### `pathlib.GLOBSTAR, pathlib.G` {: #globstar}

`GLOBSTAR` enables the feature where `**` matches zero or more directories.

#### `pathlib.GLOBSTARLONG, pathlib.GL` {: #globstarlong}

> [!new] New 10.0

When `GLOBSTARLONG` is enabled `***` will act like `**`, but will cause symlinks to be traversed as well. Be aware
of the [risks of traversing symlinks](#follow).

Enabling `GLOBSTARLONG` automatically enables [`GLOBSTAR`](#globstar).

[`FOLLOW`](#follow) will be ignored and `***` will be required to traverse a symlink. But it should be noted that when
using [`MATCHBASE`](#matchbase) and [`FOLLOW`](#follow) with `GLOBSTARLONG`, that [`FOLLOW`](#follow) will cause the
implicit leading `**` that [`MATCHBASE`](#matchbase) applies to act as an implicit `***`.

#### `pathlib.FOLLOW, pathlib.L` {: #follow}

`FOLLOW` will cause `GLOBSTAR` patterns (`**`) to match and traverse symlink directories.

`FOLLOW` will have no affect if using [`GLOBSTARLONG`](#globstarlong) and an explicit `***` will be required to traverse
a symlink. `FOLLOW` will have an affect if enabled with [`GLOBSTARLONG`](#globstarlong) and [`MATCHBASE`](#matchbase)
and will cause the implicit leading `**` that `MATCHBASE` applies to act as an implicit `***`.

> [!warning] Symlink Traversal Risks
> Only traverse symlinks in directories that you trust.
>
> -   A symlink can lead outside of the directory being searched, so files elsewhere on the system can be returned or
>     matched.
> -   Loops are not detected. A symlink that points back to a directory containing it is traversed over and over until
>     the operating system refuses to resolve the path. Just two such symlinks can create billions of paths, far too
>     many to finish searching, and the results can exhaust memory.
> -   Loops are not needed to cause this. A chain of a few dozen directories, each with two symlinks to the next one,
>     also creates billions of paths.
>
> Not using `FOLLOW` or `***` does not avoid every symlink. It only keeps `**` from traversing them, while other parts
> of a pattern, such as `*` or a literal name, still do. And as symlinks are checked while a search is running, no
> symlink rule can be relied upon if the directory is changed during the search.

> [!note] Windows Junctions
> On Windows, junctions are treated the same as symlink directories. This includes volumes mounted on a folder, which
> Windows identifies in the same way as junctions. So `**` will not traverse a drive mounted on a folder unless
> [`FOLLOW`](#follow) (or `***` with [`GLOBSTARLONG`](#globstarlong)) is used.

#### `pathlib.REALPATH, pathlib.P` {: #realpath}

In the past, only `glob` and `iglob` operated on the filesystem, but with `REALPATH`, other functions will now operate
on the filesystem as well: [`globmatch`](#globmatch) and [`match`](#match).

Normally, functions such as [`globmatch`](#globmatch) would simply match a path with regular expression and
return the result. The functions were not concerned with whether the path existed or not. It didn't care if it was even
valid for the operating system.

`REALPATH` forces [`globmatch`](#globmatch) and [`match`](#match) to treat the path as a real file path
for the given system it is running on. It will augment the patterns used to match files and enable additional logic so
that the path must meet the following in order to match:

-   Path must exist.
-   Directories that are symlinks will not be matched by [`GLOBSTAR`](#globstar) patterns (`**`) unless the
    [`FOLLOW`](#follow) flag is enabled.
-   If [`GLOBSTARLONG`](#globstarlong) is enabled, `***` will traverse symlinks, [`FOLLOW`](#follow) will be ignored
    except if [`MATCHBASE`](#matchbase) is also enabled, in that case, the implicit leading `**` added by
    [`MATCHBASE`](#matchbase) will act as `***`. This also affects the implicit leading `**` adding by
    [`rglob`](#rglob).
-   When presented with a pattern where the match must be a directory, but the file path being compared doesn't indicate
    the file is a directory with a trailing slash, the command will look at the filesystem to determine if it is a
    directory.
-   Paths must match in relation to the current working directory unless the pattern is constructed in a way to
    indicates an absolute path.

#### `pathlib.DOTGLOB, pathlib.D` {: #dotglob}

By default, globbing and matching functions will not match file or directory names that start with `.` unless matched
with a literal dot. `DOTMATCH` allows the meta characters (such as  `[]`, `*`, or `?`) to match dots like any other
character.

Alternatively `DOTMATCH` will also be accepted for consistency with the other provided libraries. Both flags are exactly
the same and are provided as a convenience in case the user finds one more intuitive than the other since `DOTGLOB` is
often the name used in Bash.

#### `pathlib.NODOTDIR, pathlib.Z` {: #nodotdir}

`NOTDOTDIR` fundamentally changes how glob patterns deal with `.` and `..`. This is great if you'd prefer a more Zsh
feel when it comes to special directory matching. When `NODOTDIR` is enabled, "magic" patterns, such as `.*`, will not
match the special directories of `.` and `..`. In order to match these special directories, you will have to use
literal glob patterns of `.` and `..`. This can be used in all glob API functions that accept flags, and will affect
inclusion patterns as well as exclusion patterns.

```py play
from wcmatch import pathlib
pathlib.Path('..').match('.*')
pathlib.Path('..').match('.*', flags=pathlib.NODOTDIR)
pathlib.Path('..').match('..', flags=pathlib.NODOTDIR)
```

Also affects exclusion patterns:

```py play
from wcmatch import pathlib
list(pathlib.Path('.').glob(['docs/..', '!*/.*'], flags=pathlib.NEGATE))
list(pathlib.Path('.').glob(['docs/..', '!*/.*'], flags=pathlib.NEGATE | pathlib.NODOTDIR))
list(pathlib.Path('.').glob(['docs/..', '!*/..'], flags=pathlib.NEGATE | pathlib.NODOTDIR))
```

When combined with [`DOTGLOB`](#dotglob), `NODOTDIR` also keeps matching fast when a pattern has several `**` with
text between them that starts with a dot, such as `**/.*/**/test/**/*.py` or `**/@(src|.cache)/**/test/**/*.py`. A `**`
cannot match `.` and `..`, so without `NODOTDIR` the time to reject a long path can grow quickly with every such `**`.
See [Security Considerations](./index.md#security-considerations).

[`SCANDOTDIR`](#scandotdir) makes `glob` return `.` and `..` from a directory scan, which `NODOTDIR` stops a "magic"
pattern like `.*` from matching, so enabling both is rarely practical.

> [!new] New 7.0
> `NODOTDIR` was added in 7.0.

#### `pathlib.SCANDOTDIR, pathlib.SD` {: #scandotdir}

> [!warning] Not recommended for `pathlib`
> `pathlib` supports all of the same flags that the [`wcmatch.glob`](./glob.md) library does. But due to how
> `pathlib` normalizes the paths that get returned, enabling `SCANDOTDIR` will only give confusing duplicates if using
> patterns such as `.*`. This is not a bug, but is something to be aware of.

`SCANDOTDIR` controls the directory scanning behavior of [`glob`](#glob) and [`rglob`](#rglob). The directory scanner
of these functions do not return `.` and `..` in their results. This means unless you use an explicit `.` or `..` in
your glob pattern, `.` and `..` will not be returned. When `SCANDOTDIR` is enabled, `.` and `..` will be returned when a
directory is scanned causing "magic" patterns, such as `.*`, to match `.` and `..`.

This only controls the directory scanning behavior and not how glob patterns behave. Exclude patterns, which filter,
the returned results via [`NEGATE`](#negate), can still match `.` and `..` with "magic" patterns such as `.*` regardless
of whether `SCANDOTDIR` is enabled or not. It will also have no affect on [`globmatch`](#globmatch). To fundamentally
change how glob patterns behave, you can use [`NODOTDIR`](#nodotdir).

```py play
from wcmatch import pathlib
list(pathlib.Path('.').glob('**/.*', flags=pathlib.GLOBSTAR | pathlib.DOTGLOB))
list(pathlib.Path('.').glob('**/.*', flags=pathlib.GLOBSTAR | pathlib.DOTGLOB | pathlib.SCANDOTDIR))
```

> [!new] New 7.0
> `SCANDOTDIR` was added in 7.0.

#### `pathlib.NUMRANGE, pathlib.ZN` {: #numrange}

`NUMRANGE` enables ZSH style numerical ranges. This can be more preferable in some ways than using [`BRACE`](#brace) as
`NUMRANGE` generates an inline regular expression that captures the range of numbers, while [`BRACE`](#brace) will
force pattern expansions. On the other hand, `NUMRANGE` does not allow the same amount of control over the ranges that
[`BRACE`](#brace) affords.

Ranges are specified using the form `<0-9>` with positive values. The first value in the range must be less than or equal
to the second number; otherwise, the pattern will match nothing. The minimum or maximum number can be omitted, and if
so, the range will zero and infinity for the minimum and maximum, respectively. Lastly, numbers greater than 19 digits
will be truncated.

While numbers can be padding with leading zeros, padding the numbers does not actually control anything. ZSH style
number ranges always consume leading zeros, regardless of whether numbers are padding with zeros in the input.

> [!new] New 11.0
> `NUMRANGE` was added in 6.0.

#### `pathlib.EXTGLOB, pathlib.E` {: #extglob}

`EXTGLOB` enables extended pattern matching which includes special pattern lists such as `+(...)`, `*(...)`, `?(...)`,
etc. Pattern lists allow for multiple patterns within them separated by `|`. See the globbing
[syntax overview](glob.md#syntax) for more information.

Alternatively `EXTMATCH` will also be accepted for consistency with the other provided libraries. Both flags are exactly
the same and are provided as a convenience in case the user finds one more intuitive than the other since `EXTGLOB` is
often the name used in Bash.

> [!tip] EXTGLOB and NEGATE
> When using `EXTGLOB` and [`NEGATE`](#negate) together, if a pattern starts with `!(`, the pattern will not
> be treated as a [`NEGATE`](#negate) pattern (even if `!(` doesn't yield a valid `EXTGLOB` pattern). To negate
> a pattern that starts with a literal `(`, you must escape the bracket: `!\(`.

> [!note] Inverse groups
> Inverse groups, `!(...)`, that align to Bash behaviors are difficult to fully represent in regular expressions,
> especially when it comes to interaction with some "greedy" patterns. This is not a bug in Wildcard Match per se, but
> just a limitation of the approach. Inverse groups should be viewed as an approximation of extended inverse groups in
> Bash.
>
> It should be noted that attempts to align behavior closer to Bash for specific cases can unalign behavior in other
> areas, so we tried to pick the best balance we can.
>
> Requests for fixes in specific case alignment will be considered, but only after considering how practical the use
> case is, how it may impact existing cases, and the complexity required to achieve it vs the value gained and
> performance impact.
>
> Inverse groups also copy what follows them into themselves, so patterns with many chained or nested inverse groups,
> such as `!(a*)!(a*)!(a*)`, become exponentially larger with every group. Translation is refused with an exception
> once the regular expression for them passes a fixed size, `100000` characters. Patterns with a few inverse groups
> are nowhere near this.

> [!warning]
> When using extended glob patterns, groups are translated from glob groups to regular expression groups: `+(...)` ->
> `(...)+`, and so they are susceptible to the same kinds of performance based exploits that can occur in normal
> regular expression.
>
> Additionally, `!(...)` are an approximation of Bash's implementation and require some complex handling and patterns.
> These too can be susceptible to performance issues, especially when paired with bad patterns.
>
> Be thoughtful about the patterns you create with these groups, and if in important, time critical production systems,
> if the risk is not tolerable, do not enable. Read more about performance based issues in Regular Expressions
> [here][regular-expression-redos].

#### `pathlib.BRACE, pathlib.B` {: #brace}

`BRACE` enables Bash style brace expansion: `a{b,{c,d}}` --> `ab ac ad`. Brace expansion is applied before anything
else. When applied, a pattern will be expanded into multiple patterns. Each pattern will then be parsed separately.

Duplicate patterns will be discarded[^1] by default, and [`glob`](#glob) and [`rglob`](#rglob) will return only
unique results. If you need [`glob`](#glob) or [`rglob`](#rglob) to behave more like Bash and return all
results, you can set [`NOUNIQUE`](#nounique). [`NOUNIQUE`](#nounique) has no effect on matching functions
such as [`globmatch`](#globmatch) and [`match`](#match).

Brace also allows generating ranges of numbers (`{0..100}`). Number ranges can also be specified at specific increments
(`{0..6..2}`). If needed, padding with leading zeros can be used for files that pad their values (`{000..006}`). Numbers
can be positive or negative.

Character ranges can also be specified, with or without numerical increments (`{a..z}`).

For simple patterns, it may make more sense to use [`EXTGLOB`](#extglob) which will only generate a single
pattern which will perform much better: `@(ab|ac|ad)`. Additionally, [`NUMRANGE`](#numrange) can be used for simple
number ranges.

> [!warning] Massive Expansion Risk
> 1.  It is important to note that each pattern is crawled separately, so patterns such as `{1..100}` would generate
>     **one hundred** patterns. In a match function ([`globmatch`](#globmatch)), that would cause a hundred
>     compares, and in a file crawling function ([`glob`](#glob)), it would cause the file system to be crawled one
>     hundred times. Sometimes patterns like this are needed, so construct patterns thoughtfully and carefully.
>
> 2.  `BRACE` and [`SPLIT`](#split) both expand patterns into multiple patterns. Using these two syntaxes
>     simultaneously can exponential increase duplicate patterns:
>
>     ```py play
>     from wcmatch import _wcparse
>     list(_wcparse.expand('test@(this{|that,|other})|*.py', pathlib.BRACE | pathlib.SPLIT | pathlib.EXTMATCH, 1000))
>     ```
>
>     This effect is reduced as redundant, identical patterns are optimized away[^1], but when using crawling
>     functions (like in [`glob`](#glob)) *and* [`NOUNIQUE`](#nounique) that optimization is removed, and all
>     of those patterns will be crawled. For this reason, especially when using functions like [`glob`](#glob), it is
>     recommended to use one syntax or the other.

[^1]: Identical patterns are only reduced by comparing case sensitively as POSIX character classes are case sensitive:
`[[:alnum:]]` =/= `[[:ALNUM:]]`.

#### `pathlib.SPLIT, pathlib.S` {: #split}

`SPLIT` is used to take a string of multiple patterns that are delimited by `|` and split them into separate patterns.
This is provided to help with some interfaces that might need a way to define multiple patterns in one input. It pairs
really well with [`EXTGLOB`](#extglob) and takes into account sequences (`[]`) and extended patterns (`*(...)`)
and will not parse `|` within them.  You can also escape the delimiters if needed: `\|`.

Duplicate patterns will be discarded[^1] by default, and [`glob`](#glob) and [`rglob`](#rglob) will return only
unique results. If you need [`glob`](#glob) or [`rglob`](#rglob) to behave more like Bash and return all
results, you can set [`NOUNIQUE`](#nounique). [`NOUNIQUE`](#nounique) has no effect on matching functions
such as [`globmatch`](#globmatch) and [`match`](#match).

While `SPLIT` is not as powerful as [`BRACE`](#brace), it's syntax is very easy to use, and when paired with
[`EXTGLOB`](#extglob), it feels natural and comes a bit closer. It is also much harder to create massive
expansions of patterns with it, except when paired *with* [`BRACE`](#brace). See [`BRACE`](#brace) and
its warnings related to pairing it with `SPLIT`.

```py play
from wcmatch import pathlib
list(pathlib.Path('.').glob('README.md|LICENSE.md', flags=pathlib.SPLIT))
```

#### `pathlib.NOUNIQUE, pathlib.Q` {: #nounique}

`NOUNIQUE` is used to disable Wildcard Match's unique results return. This mimics Bash's output behavior if that is
desired.

```py play
from wcmatch import pathlib
list(pathlib.Path('.').glob('{*,README}.md', flags=pathlib.BRACE | pathlib.NOUNIQUE))
list(pathlib.Path('.').glob('{*,README}.md', flags=pathlib.BRACE ))
```

By default, only unique paths are returned in [`glob`](#glob) and [`rglob`](#rglob). Normally this is what a
programmer would want from such a library, so input patterns are reduced to unique patterns[^1] to reduce excessive
matching with redundant patterns and excessive crawls through the file system. Also, as two different patterns that have
been fed into [`glob`](#glob) may match the same file, the results are also filtered as to not return the
duplicates.

Unique results are accomplished by filtering out duplicate patterns and by retaining an internal set of returned files
to determine duplicates. The internal set of files is not retained if only a single, inclusive pattern is provided.
Exclusive patterns via [`NEGATE`](#negate) will not trigger the logic, but singular inclusive patterns that use
pattern expansions due to [`BRACE`](#brace) or [`SPLIT`](#split) will act as if multiple patterns were
provided, and will trigger the duplicate filtering logic. Lastly, if [`SCANDOTDIR`](#scandotdir) is enabled, even
singular inclusive patterns will trigger duplicate filtering logic to protect against cases where `pathlib` will
normalize two unique results to be the same path, such as `.hidden` and `.hidden/.` which get normalized to `.hidden`.
For the same reason, a single pattern will trigger the logic if it contains `.` as a literal directory.

A single pattern will also trigger the duplicate filtering logic if it has a [`GLOBSTAR`](#globstar) (`**`) at the end
and another one earlier. For instance, `**/a/**` can match the directory `a/a` in two ways, once with a trailing slash
which [`pathlib`][pathlib] removes.

`NOUNIQUE` disables all of the aforementioned "unique" optimizations, but only for [`glob`](#glob) and
[`rglob`](#rglob). Functions like [`globmatch`](#globmatch) and [`match`](#match) would get no
benefit from disabling "unique" optimizations as they only match what they are given.

> [!new] New in 6.0
> "Unique" optimizations were added in 6.0, along with `NOUNIQUE`.

#### `pathlib.MATCHBASE, pathlib.X` {: #matchbase}

`MATCHBASE`, when a pattern has no slashes in it, will cause all glob related functions to seek for any file anywhere in
the tree with a matching basename, or in the case of [`match`](#match) and [`globmatch`](#globmatch),
path whose basename matches. `MATCHBASE` is sensitive to files and directories that start with `.` and will not match
such files and directories if [`DOTGLOB`](#dotglob) is not enabled.

```py play
from wcmatch import pathlib
list(pathlib.Path('.').glob('*.txt', flags=pathlib.MATCHBASE))
```

#### `pathlib.NODIR, pathlib.O` {: #nodir}

`NODIR` will cause all glob related functions to return only matched files. In the case of
[`PurePath`](#purepath) classes, this may not be possible as those classes do not access the file system, nor
will they retain trailing slashes.

```py play
from wcmatch import pathlib
list(pathlib.Path('.').glob('*', flags=pathlib.NODIR))
list(pathlib.Path('.').glob('*'))
```
