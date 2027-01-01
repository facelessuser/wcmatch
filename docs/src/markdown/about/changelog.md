# Changelog

## Unreleased

-   **FIX**: Reject non-ASCII digits in hexadecimal and Unicode escapes with `RAWCHARS`. A malformed escape
    could otherwise be interpreted as a wildcard.
-   **FIX**: Avoid scanning the root or the next directory after `WcMatch` has received a `kill()` request.
-   **FIX**: Speed up file name matching and filtering without `REALPATH`. These operations no longer allocate a
    separate matcher for each name.
-   **FIX**: Fix a glob pattern with a Windows drive that ends with an escaped backslash, e.g. `C:\\@(a/b)`, escaping
    the character after the drive, so an extended group there was split apart at its `/`.
-   **FIX**: Fix a range with an escaped backslash as an end point on Windows without `PATHNAME`, e.g. `[\\-a]` also
    matching digits and uppercase letters, or `[0-\\]` also matching `/`.
-   **FIX**: Raise `SyntaxError`, as for other invalid character escapes, instead of `KeyError` for an unknown name in
    `\N{...}` with `RAWCHARS`.
-   **FIX**: Raise `SyntaxError` instead of `ValueError` for a `\U` escape past the last Unicode character, e.g.
    `\U00110000`, with `RAWCHARS`.
-   **FIX**: Keep `fnmatch` from splitting a pattern at a pipe inside a character set after an escaped backslash
    on Windows when using `SPLIT`.
-   **FIX**: On non-Windows systems, treat a leading escaped slash as the root in `glob` and reject such absolute
    patterns in `pathlib.Path.glob`.
-   **FIX**: Avoid repeatedly searching and shifting the list of subdirectories when `WcMatch` excludes many
    folders under the same parent.
-   **FIX**: Fix a pattern with a `**` (`GLOBSTAR`) taking a long time to reject a path that has a long run of
    separators, e.g. `src/**/` with `src` followed by a thousand `/` and a name. The time grew with the cube of the
    length of the run if the pattern ended with `**/`, and with the square of it if anything else followed the `**`. A
    run of separators can no longer be split between a `**` and what follows it, so the time now grows linearly.

## 13.0.2

-   **FIX**: Require `bracex` 3.4 for latest bug fixes.
-   **FIX**: Fix a path to a symlinked directory that ends with more than one separator, e.g. `dir/link//`, not matching
    a `**` that matches the symlink itself, with `REALPATH` and without `FOLLOW`. The symlink was treated as if it had
    been traversed. Issue found and fixed by (@farasashraf).
-   **FIX**: Fix a pattern with a number range before the first `*` of a path component and another range after the
    last `*`, e.g. `<0->*<0->.log` or `cam<0-9>*<0-59>.jpg`, taking a long time to reject a long name, with
    `NUMRANGE`. The time grew with the cube of the length of the name. The text before the first `*` is now made
    atomic when it has a number range, as the text between two `*` already was, unless it also has an extended group of
    variable length.
-   **FIX**: Fix a sequence with a hyphen right after a range that ends with an escaped character, e.g. `[a-\}-x]` or
    `[a-\]-0]`. The hyphen was treated as a range delimiter instead of a character, so the pattern matched the wrong
    characters, or raised an exception, e.g. `[a-\}-x0]`. The escape no longer changes how the rest of the sequence is
    parsed, so `[a-\}-x]` matches the same characters as `[a-}-x]`. Also, what follows a POSIX class that ends a range
    is no longer treated as the end of that range, which could drop the class and the hyphen, e.g. `[&-[:alpha:]&]`, or
    raise an exception when another class followed, e.g. `[a-[:alpha:][:digit:]]`.
-   **FIX**: Fix a sequence that starts with a backwards range followed by `^`, e.g. `[b-a^]` or `[b-a^x]`. The
    backwards range was removed, which left the `^` first, so it negated the sequence: `[b-a^]` matched any character
    instead of only `^`, and `[b-a^x]` matched any character except `x`. A `^` left first by a removed backwards range
    is now escaped, so it stays a character. The same applies to a `[` left first in this way, e.g. `[b-a[]`, which made
    `re` warn of a possible nested set.
-   **FIX**: Type the return of `pathlib.Path.glob` and `pathlib.Path.rglob` as an `Iterator` of `Path` objects instead
    of an `Iterable`. Both return a generator, as documented, but type checkers rejected using them with `next()`.

## 13.0.1

-   **FIX**: Require `bracex` 3.3 for additional bug fixes.
-   **FIX**: Fix a pattern with several `*` and extended groups between them, e.g. `*@(a|b)*@(a|b)*c` or
    `*+(a)*+(a)*c`, taking a long time to reject a long name, with `EXTMATCH`/`EXTGLOB`. The time grew with the cube of
    the length of the name, or much worse. When every pattern of an `@(...)` group matches the same number of
    characters, the group no longer prevents the optimization that avoids this. Except with `CAPTURE`, neither does
    such a `+(...)` group, or a `*(...)` or `?(...)` group, that is right next to a `*`. Other groups still do, as
    described in the security considerations. Issue found by (@flying-adventure).
-   **FIX**: Fix a pattern with several chained or nested inverse groups, e.g. `!(a*)!(a*)!(a*)`, using unbounded memory
    while it was translated, with `EXTMATCH`/`EXTGLOB`. The text that follows an inverse group is copied into it, so
    the regular expression doubled or tripled in size with every group, and a pattern under 100 bytes could use
    gigabytes of memory, which limiting the size of a pattern did not prevent. Translation now stops, before the text
    is built, with a `PatternLimitException` once what an inverse group is built from passes `100000` characters.
    Patterns with a handful of inverse groups, even in loops or in other inverse groups, are not affected. Chained
    inverse groups that are not inside another group also no longer copy what follows them a third time, so the
    regular expression only doubles in size with every group. The security considerations now describe this. Issue
    found by (@CyberVexryn).
-   **FIX**: Fix a name that ends with a newline being treated as if the newline were the end of the path. With
    `DOTGLOB`/`DOTMATCH`, a file named `.\n` or `..\n` was treated as `.` or `..`, so `*` did not match it and `glob`
    did not return it, and with `EXTGLOB`/`EXTMATCH`, `!(*.py)` did not match `test.py\n`. Also, `glob` no longer
    matches a wildcard path component against a name that only matches without its trailing newline, e.g. `*.py`
    returned `test.py\n`. Internally, the generated patterns now use `\Z` instead of `$` to check for the end of a path
    component and the end of the pattern, so the output of `translate` changes accordingly, and no longer matches a
    name without its trailing newline when used with `re.match`.
-   **FIX**: Fix `NODIR` not excluding a directory if its path contains a newline.
-   **FIX**: Fix an inverse group that contains an escaped backslash, e.g. `a!(\\)*`, not matching names such as `a\b` on
    non-Windows systems, where a backslash is an ordinary character and not a path separator. The same is fixed for a
    slash in an inverse group with `fnmatch`, which has no path separators.
-   **FIX**: Fix `fnmatch` patterns that start with an extended group, e.g. `@(?/)*`, not matching names that start with
    `./` or `../`, or that are exactly `.` or `..`, even if `DOTMATCH` is enabled or the group has a pattern that starts
    with a dot. `fnmatch` does not deal with paths, so such names are not special, and `*` already matched them with
    `DOTMATCH`. This does not affect `glob` or `globmatch`.
-   **FIX**: On Windows, or with `FORCEWIN`, fix an escaped slash, `\/`, being treated as two path separators instead of
    one. With `fnmatch`, `a\/b` did not match `a/b`, and with `glob` and `globmatch`, a pattern such as `\/a/b/c` was
    mistaken for a UNC path.
-   **FIX**: On non-Windows systems, fix repeated slashes not being treated as one by `globmatch` when they are escaped,
    e.g. `a\/\/b` did not match `a/b`, even though `a//b` did and `glob` returned it for either pattern.
-   **FIX**: On non-Windows systems, fix a leading escaped slash, e.g. `\/*.txt`, not anchoring a `WcMatch` pattern to the
    root directory with `FILEPATHNAME` or `DIRPATHNAME`.
-   **FIX**: On non-Windows systems, fix `glob` treating a backslash in a file name as a path separator in some cases.
    With `NODIR`, files such as `foo\` or `a\.` were excluded as if they were directories, and `pathlib` could drop a
    file as a duplicate of another, e.g. `a\.` and `a\`. Issue found and fixed by (@cosmoh8sgrass).
-   **FIX**: Fix a number range with a very long number, e.g. more than 4300 digits, raising a `ValueError` with
    `NUMRANGE` instead of the number being truncated to 19 digits. Also, a range whose minimum is only greater than its
    maximum once they are truncated no longer matches unrelated numbers. Issue found by (@rahul05ranjan).

## 13.0

-   **BREAK**: On Windows, treat junctions, which include volumes mounted on a folder, the same as symlinks. A `**` no
    longer traverses them unless `FOLLOW`, or `***` with `GLOBSTARLONG`, is used, and `WcMatch` no longer crawls them
    unless `SYMLINKS` is used.
-   **FIX**: Fix a pattern with several `**` (`GLOBSTAR`) and text between them, e.g. `**/src/**/test/**/*.py`, taking
    seconds to reject a long path that does not match, as the time grew quickly with every `**`. The text between two
    `**` is now only matched once, as it already was for a single `*`, so the time grows linearly with the length of
    the path. This includes stars, number ranges, and extended glob groups between the `**`, and it applies to
    `REALPATH` as well. Some cases are not improved, as the text can match a name that a `**` cannot: a group with an
    alternative that starts with a dot, e.g. `@(src|.cache)`, a dot after only groups that can match nothing, e.g.
    `?(a).git`, a wildcard like `.*` that can match `.` and `..` with `DOTMATCH`, and, with `REALPATH`, a path that
    exists and crosses a symlink. Enabling `NODOTDIR` along with `DOTMATCH` avoids all of these except the symlink
    case. The `GLOBSTAR` flag is now listed in the security considerations. Issue found by (@msoltanov) and
    (@GeniusKangaroo).
-   **FIX**: `fnmatch` allows inputs of `pathlib` objects, so fix typing to reflect that.
-   **FIX**: Improve typing for filter functions.
-   **FIX**: Improve `glob` performance with `GLOBSTAR`. A directory is no longer searched again for every way a
    pattern can reach it, which was very slow for patterns with more than one `**`, e.g. `**/*/**/*.py`. The results
    are unchanged, including how often each is returned with `NOUNIQUE`, but they may be returned in a different order.
-   **FIX**: `glob` no longer keeps a set of returned files, to filter out duplicates, when a single pattern cannot
    return any, so `iglob` doesn't use more memory with each result.
-   **FIX**: Fix a single pattern returning a file more than once with `SCANDOTDIR`, e.g. `**/*/**/*.txt`.
-   **FIX**: Improve `globfilter` performance with `REALPATH`. A directory is now checked for being a symlink once per
    call instead of once for every file name under it, so a change made to it during a call may not be noticed.
-   **FIX**: Fix a pattern with several `*` failing to match when a number range (`NUMRANGE`) with no upper bound
    follows one of them, e.g. `*<5->*0` did not match `100`. This was a regression introduced in 11.2. Such a range now
    tries the shortest number first, so with `CAPTURE`, the text may be divided differently between a group that holds
    the range and what follows it.
-   **FIX**: Fix an `EXTGLOB` group that can match nothing, e.g. `*(a)`, `?(a)`, or `@(a|)`, matching an empty path
    component, which a `*` does not. For instance, `src/*(a)` matched `src/` and `src/*(a)/x` matched `src//x`, so
    `globmatch` with `REALPATH` matched a directory like `src` for `*/*(a)` where `glob` did not.
-   **FIX**: Match an empty path as Bash and Python's `fnmatch` do. A pattern that is a single path component that can
    match nothing now matches it, e.g. `*`, `!(a)`, and `@(*)`, which `fnmatch` and `globmatch` rejected, and a pattern
    that follows a `**`, or that has more than one path component, does not, e.g. `**/*(a)`, which matched it. With
    `MATCHBASE`, a `**` is implied before the pattern, so only `''` and `**` match it.
-   **FIX**: Reject relative `REALPATH` matches when `root_dir` is missing or is not a directory, including Windows
    paths whose `.` or `..` components would otherwise hide the invalid root.
-   **FIX**: Fix two nested `EXTGLOB`/`EXTMATCH` `!(...)` groups, e.g. `!(!(.hidden))` or `@(!(!(.*)))`, matching the
    leading dot of a file name when `DOTGLOB`/`DOTMATCH` is disabled. Neither Bash nor `CAPTURE` matched such names.
-   **FIX**: Fix an `EXTGLOB`/`EXTMATCH` `!(...)` group inside another group not matching an empty path, e.g. `@(!(a))`
    with `CAPTURE`, or `@(!(a)|b)` and `+(!(a))` with or without it.
-   **FIX**: Fix a `ValueError` for some patterns with nested `EXTGLOB`/`EXTMATCH` `!(...)` groups, e.g. `!(!(!()|))`
    with `CAPTURE`, or `!(!(!()|)|!(!()|))`.
-   **FIX**: Fix `CAPTURE` changing what some patterns with nested `EXTGLOB`/`EXTMATCH` `!(...)` groups match, e.g.
    `+(!(!(!(b*))))*` did not match `b`. Everything inside a `!(...)` group is now parsed the same way with and without
    `CAPTURE`. The text may be divided differently between the capturing groups.
-   **FIX**: Fix an `EXTGLOB`/`EXTMATCH` `!(...)` group in a `?(...)` or `*(...)` group which is a whole alternative of
    another group, e.g. `@(?(!(*.py))|x)` did not match `a.pyc`.
-   **FIX**: Fix an `EXTGLOB`/`EXTMATCH` `@(...)` or `+(...)` group that can match nothing, inside another group,
    letting  a literal dot after it match the leading dot of a file name without `CAPTURE`, e.g. `@(x|@(?(a)).b)`
    matched `.b`. A few unusual patterns that Bash matches this way no longer match, e.g. `*(@(?(a)).).` no longer
    matches `...`.

## 12.0.4

-   **FIX**: Include `bracex` 3.2.4 for minor bug fix.
-   **FIX**: Avoid returning nonexistent directories for literal `.` and `..` prefixes when `root_dir` is missing or
    is not a directory.

## 12.0.3

-   **FIX**: Fix `GLOBTILDE` not expanding `~` in an exclusion pattern when `MINUSNEGATE` is enabled, e.g. `-~/*.py`.

## 12.0.2

-   **FIX**: Require `bracex` 3.2.3 for a minor slash handling fix.
-   **FIX**: Fix the implicit `**` added by `MATCHBASE` (or by `pathlib`'s `match`) being stacked on top of a pattern
    that already starts with `**` or `***`. `globmatch` and `match` would match dot files and directories without
    `DOTGLOB`, e.g. `**` with `MATCHBASE` matched `a/.hidden/file`, and `match('**/x')` matched `a/.hidden/x`, which is
    not what `glob` and `rglob` return. In `glob`, `***` with `MATCHBASE` and `GLOBSTARLONG` stopped traversing
    symlinks as `***` was treated as a plain name pattern.
-   **FIX**: When `MATCHBASE` or `pathlib`'s `match` and `rglob` add an implicit `**`, and `GLOBSTARLONG` and `FOLLOW`
    are enabled, the implicit `**` acts as `***`. As with any consecutive globstars, when it collapses with a `**` that
    starts the pattern, the result must still traverse symlinks, e.g. `rglob('**/a.txt')` traverses symlinks, just like
    `rglob('***/a.txt')`, and `glob('**')` with `MATCHBASE` does too. `glob` also no longer treats a pattern
    with a slash, like `**/**`, as having no slash just because its consecutive globstars collapse to one, which
    disagreed with `globmatch`.
-   **FIX**: Fix `globmatch` with `REALPATH` rejecting a path that `glob` returns when a directory symlink can be
    matched by a non-globstar component, e.g. `**/*/**/*.css` matching `assets/linked/app.css` where `linked` is a
    symlink. The matcher now considers other ways of splitting the path between the `**`s and the rest of the pattern,
    rather than only the first one the regular expression picks.

## 12.0.1

-   **FIX**: Require `bracex` 3.2.2 for bug fixes.
-   **FIX**: Fix a non-terminal globstar consuming the final filename when the following extended group can match
    nothing, e.g. `**/?(a)` matching `b`. This also affects the implicit globstar used by `MATCHBASE` and
    `pathlib.match`.
-   **FIX**: Fix `globmatch` with `REALPATH` rejecting a symlinked file when it is matched by a trailing `**`
    (e.g. `**` or `dir/**`), disagreeing with `glob` and Bash, which both return such files.
-   **FIX**: Preserve directory symlink traversal when collapsing adjacent `**` and `***` components with
    `GLOBSTARLONG`, regardless of their order.

## 12.0

-   **BREAK**: Various fixes to `!(...)` patterns to more closely align to Bash. 100% Bash behavior is impossible with
    regular expression, but behavior in many ways was improved, but there may be some surprising behavior changes.

    -   **FIX**: Fix an `EXTGLOB`/`EXTMATCH` inverse group, `!(...)`, inside another group ignoring the rest of its
        alternative and the text that follows the group, e.g. `@(!(a)b)` and `@(x|!(a))b` matched `ab`. They now follow
        the same rule as inverse groups that are not in a group. Inside `+(...)` and `*(...)` groups, the rest is the
        remainder of the alternative and the text after the loop. The rest of the alternative was ignored since 7.0.1,
        and the text after the group since 2.2.1.
    -   **FIX**: Fix an `EXTGLOB`/`EXTMATCH` inverse group, `!(...)`, inside another inverse group not ending where the
        text consumed by the outer group ends, e.g. `!(!(a)|b)` matched `aa` and `!(a!(b))` matched `aba`. This also
        caused `translate()` with `CAPTURE` to match differently than without it for these patterns. This was a
        regression in 7.0.1.
    -   **FIX**: An `EXTGLOB`/`EXTMATCH` inverse group, `!(...)`, whose patterns can only match text up to some length,
        e.g. `!(foo)`, `!(a|bc)`, or `!(?(a)b)`, now matches any other text, whatever follows it, as it does in Bash.
        For instance, `!(foo)*.txt` now matches `foo.txt` and `foobar.txt`, `!(a)*` matches `a`, and `+(!(foo))` matches
        `foo`. Inverse groups with patterns that can match text of any length, e.g. `!(*.js)`, still need to know what
        follows them and behave as before. Inverse groups inside other inverse groups follow the same rules, e.g.
        `!(!(a)|b)*` matches `a` and `ab`, `!(!(a)*)` matches nothing, and `!(a!(b)*)` no longer matches `ab`.
    -   **FIX**: An `EXTGLOB`/`EXTMATCH` inverse group, `!(...)`, whose patterns cannot match nothing can now match
        nothing whenever the rest of the pattern matches, as it does in Bash, even when its patterns can match text of
        any length. For instance, `!(*.js)*` and `!(a*)*` now match any name (following dot rules), where
        `!(*.js)*` rejected `a.js` and `a.json`.

-   **BREAK**: Match Bash logic such that `@(*|.a).b` can match `.b` in an extended pattern if the pattern contains an
    explicit leading `.` in one of the alternatives exists. In this scenario, `*` is allowed to match nothing before
    `.b`, but `*` won't physically match the `.`.
-   **NEW**: Generate tighter regular expressions with the same behavior.
-   **FIX**: A leading `*` can no longer match nothing so that a literal dot can match the leading dot of a file name,
    e.g. `*.env` no longer matches `.env` unless `DOTGLOB`/`DOTMATCH` is enabled. This agrees with Bash, Python's
    `glob`, and `fnmatch`, which already behaved this way. Use `.*env` to explicitly match hidden names.
-   **FIX**: Fix `glob` and `iglob` missing a file name without a directory part, e.g. `a.txt`, when `dir_fd` is file
    descriptor `0`, which a directory can get when it is opened while standard input is closed.
-   **FIX**: Fix `WcMatch` returning a file after `kill` is called from a directory validation hook or its error
    handler.
-   **FIX**: Preserve bare drive roots such as `D:` in `WcMatch` on Windows, so searches use that drive's current
    directory instead of its root directory.
-   **FIX**: Fix a `?` or bracket expression after a leading `*` matching the leading dot of a file name, e.g. `*?a`
    matching `.a`.
-   **FIX**: Fix a wildcard in an `EXTGLOB`/`EXTMATCH` group, such as `?(old-)@(*)`, matching the leading dot of a file
    name when the text before it, e.g. an optional group or the start of another group slot, matched nothing. Wildcards
    in later iterations of a repeated group, e.g. `+(.?|*)` and `.a.`, are no longer wrongly restricted.
-   **FIX**: Fix an `EXTGLOB`/`EXTMATCH` `@(...)` or `+(...)` group that can match nothing, e.g. `@(?(a))`,
    `+(*(a))` or `@(a|?(b))`, letting a literal dot after it match the leading dot of a file name, e.g.
    `@(?(a)).hidden` matching `.hidden`. Such a group must match something, so it can no longer be skipped to reach
    the dot, as in Bash, unless `DOTGLOB`/`DOTMATCH` is enabled or an alternative starts with a dot.
-   **FIX**: Fix a `?` or bracket expression at the start of a repeated `EXTGLOB` group matching a path separator in
    `globmatch` and related functions, e.g. `+(?)` matching `a/b`. This was a regression in 11.0.1.
-   **FIX**: Fix an `EXTGLOB`/`EXTMATCH` group that is simplified to a different group type, e.g. `@(+(b))` or
    `@(!(b))`, losing its meaning when it is then reduced into its parent group. Repeats and negations were dropped,
    e.g. `@(a|@(!(b)))` matched `b` and not `c`, and `!(@(+(a)))` matched `aa`. This was a regression in 11.0.
-   **FIX**: Preserve byte file names when globbing with `dir_fd`, including names requiring surrogate escaping.
-   **FIX**: Use the same case-insensitive matching for literal and wildcard path components in `glob` and `iglob`,
    including Unicode case equivalences.
-   **FIX**: Preserve a terminal directory separator after `GLOBSTAR` patterns in `globmatch`, `globfilter`, and
    translated patterns. Patterns such as `**/` and `dir/**/` no longer match regular files.
-   **FIX**: Require the literal prefix of recursive `glob` and `iglob` patterns such as `file/**` to name a directory.
-   **FIX**: Count duplicate exclusion expansions toward the shared pattern limit in compiled matchers and translation.
-   **FIX**: Treat an empty `root_dir` (`''` or `b''`) as the current directory in `glob` and `iglob`, including when
    the directory is selected with `dir_fd`.
-   **FIX**: Fix `glob` and `iglob` returning synthetic `.` and `..` matches with `SCANDOTDIR` when a directory
    cannot be opened for scanning.
-   **FIX**: Require `bracex` 3.2.1 which contains a number of brace related bug fixes.

## 11.2

-   **NEW**: Drop support for Python 3.10.
-   **FIX**: Require `bracex` 3.2 for various bug fixes.
-   **FIX**: Filter filename iterables without evaluating their "truthiness", allowing collections such as `numpy`
    arrays (@Lushiyao5).
-   **FIX**: Improve performance when multiple `*` are used for file name matching. Performance is only improved in
    cases where variable length `EXTGLOB` patterns would not interfere with matching. Issue found by (@gistrec).
-   **FIX**: Apply one pattern limit to includes and exclusions when scanning with `glob` and `iglob`, and preserve
    unlimited expansion across multiple patterns with negative limits.
-   **FIX**: Use the documented default limit of 1000 patterns in `WcMatch` instead of 32.
-   **FIX**: Preserve unlimited pattern expansion with exclusions in compiled matchers and translation, and enforce
    finite limits when exclusions consume the entire pattern budget.
-   **FIX**: Fix an invalid regular expression error when an `EXTGLOB`/`EXTMATCH` inverse group, `!(...)`, is followed
    by an extended group that contains another extended group, e.g. `!(a)@(b|*(c))`.
-   **FIX**: Fix an `EXTGLOB`/`EXTMATCH` star group, `*(...)`, being matched as literal text when it directly follows
    another `*`, e.g. `a**(b)`.
-   **FIX**: Fix `glob` and `iglob` returning the same path twice when two patterns find it and case is ignored, e.g.
    `['A*', '*b']` with `IGNORECASE` and a file named `Ab`. Files that only differ by case are no longer treated as
    duplicates when the file system is case sensitive.
-   **FIX**: According to Bash, a file name that starts with an extended group should never match `.` or `..`.
-   **FIX**: Preserve leading-dot restrictions for wildcards after extended groups that can match an empty string,
    such as `?(a)*`, and avoid returning `.` and `..` from these directory scans.
-   **FIX**: Fix `rglob` treating a pattern that starts with `**` or `***` as if it started with `*`, e.g. `**/a.txt`
    with `GLOBSTAR` missed `a.txt` in the searched folder and returned `a.txt` from inside a symlinked folder.

## 11.1

-   **NEW**: Add support for Python 3.15.
-   **FIX**: Fix `WindowsPath` subclass construction on Python 3.12+ (#238).
-   **FIX**: Fix symlink prefixes for multiple `GLOBSTAR` captures (#239).

## 11.0.1

-   **DOCS**: Provide information in documentation that discloses information about what should or should not be
    expected from Wildcard Match in regards to security, and provide general information to allow users to make good
    decisions.
-   **FIX**: Fix an issue where in some cases dot handling was not correct within an extended glob pattern when
    `EXTGLOB`/`EXTMATCH` was enabled.

## 11.0

-   **NEW**: Reduce/combine nested `EXTGLOB`/`EXTMATCH` regular expression patterns when possible to reduce deeply
    nested patterns.
-   **NEW**: Added ZSH style numerical ranges (`<0-9>`) via new `NUMRANGE` flag.
-   **BREAK**: Previously, translation would have a capture group for every extended glob pattern when
    `EXTGLOB`/`EXTMATCH` was enabled. Due to the new feature added that reduces extended glob group nesting, groups no
    longer appear exactly as specified. Moving forward, capturing groups are not included by default. If you need the
    old behavior, it can be enabled in a `translate()` call via the `CAPTURE` flag. This flag will cause extended glob
    reduction to be turned off and for capturing groups to be enabled.
-   **FIX**: Avoid reparsing sequences that have already been deemed not valid.
-   **FIX**: Halt `EXTGLOB`/`EXTMATCH` parsing once an unclosed extended glob pattern is encountered.
-   **FIX**: Fix case where an empty string would not match a pattern targeting an empty string.
-   **FIX**: Ensure that consecutive stars are collapsed into a single regular expression pattern.
-   **FIX**: Fix parsing `SPLIT` not accounting for POSIX character class.

## 10.2.1

-   **FIX**: Properly update project requirements to ensure usage of `bracex` 3.0.

## 10.2

-   **NEW**: Require `bracex` 3.0 for bug fixes.
-   **NEW**: Drop support for Python 3.9 which is "end of life".

## 10.1

-   **NEW**: Drop support for Python 3.8 which is "end of life".
-   **NEW**: Add support for Python 3.14.
-   **NEW**: Add `wcmatch.glob.compile(pattern)` and `wcmatch.fnmatch.compile(pattern)` to allow for precompiled matcher
    objects that can be reused.

## 10.0

-   **NEW**: Added `GLOBSTARLONG` which adds support for the Zsh style `***` which acts like `**` with `GLOBSTAR` but
    traverses symlinks.
-   **NEW**: `pathlib.match` will respect symlink rules (when the `REALPATH` flag is given). Hidden file rules will
    be respected at all times. Enable `DOTALL` to match hidden files.
-   **NEW**: Symlinks should not be traversed when `GLOBSTAR` is enabled unless `FOLLOW` is also enabled, but they
    should still be matched. Prior to this change, symlinks were not traversed _and_ they were ignored from matching
    which contradicts how Bash works and could be confusing to users.
-   **FIX**: Fix some inconsistencies with `globmatch` and symlink handling when `REALPATH` is enabled.

## 9.0

-   **NEW**: Remove deprecated function `glob.raw_escape`.
-   **NEW**: Officially support Python 3.13.

## 8.5.2

-   **FIX**: Fix `pathlib` issue with inheritance on Python versions greater than 3.12.
-   **FIX**: Fix `EXTMATCH` case with `!(...)` patterns.

## 8.5.1

-   **FIX**: Fix issue with type check failure in `wcmatch.glob`.

## 8.5

-   **NEW**: Formally support Python 3.11 (no change).
-   **NEW**: Add support for Python 3.12 (`pathlib` changes).
-   **NEW**: Drop Python 3.7 support.
-   **FIX**: Fix handling of current directory when magic and non-magic patterns are mixed in `glob` pattern list.

## 8.4.1

-   **FIX**: Windows drive path separators should normalize like other path separators.
-   **FIX**: Fix a Windows pattern parsing issue that caused absolute paths with ambiguous drives to not parse
    correctly.

## 8.4

-   **NEW**: Drop support for Python 3.6.
-   **NEW**: Switch to Hatch backend instead of Setuptools.
-   **NEW**: Add new `exclude` option to `fnmatch`, `pathlib`, and `glob` methods that allows exclusion patterns to be
    specified directly without needing to enable `NEGATE` and prepend patterns with `!`. `exclude` accepts a separate
    pattern or pattern list. `exclude` should not be used in conjunction with `NEGATE`. One or the other should be used.

## 8.3

-   **NEW**: Officially support Python 3.10.
-   **NEW**: Provide type hints for API.
-   **FIX**: Gracefully handle calls with an empty pattern list.

## 8.2

-   **NEW**: Add support for `dir_fd` in glob patterns.
-   **FIX**: Small fix for Python 3.10 Beta 1 and `pathlib`.

## 8.1.2

-   **FIX**: `fnmatch.translate` no longer requires user to normalize their Windows paths for comparison. Previously,
    portions of the `translate` regex handled both `/` and `\\`, while other portions did not. This inconsistent
    handling forced users to normalize paths for reliable matching. Now all of the generated regex should handle both
    `/` and `\\`.
-   **FIX**: On Linux/Unix systems, a backslash should not be assumed literal if it is followed by a forward slash.
    Backslash is magic on all systems, and an escaped forward slash is still counted as a forward slash, not a backslash
    and forward slash.
-   **FIX**: A trailing backslash that is not escaped via another backslash should not be assumed as a backslash. Since
    it is escaping nothing, it will be ignored. Literal backslashes on any system must be escaped.

## 8.1.1

-   **FIX**: When tracking unique glob paths, the unique cache had inverted logic for case sensitive vs case insensitive
    comparison. (#164)

## 8.1

-   **NEW**: Add `is_magic` function to the `glob` and `fnmatch` library.
-   **NEW**: `fnmatch` now has `escape` available via its API. The `fnmatch` variant uses filename logic instead of path
    logic.
-   **NEW**: Deprecate `raw_escape` in `glob` as it is very niche and the same can be accomplished simply by using
    `codecs.decode(string, 'unicode_escape')` and then using `escape`.
-   **FIX**: Use `os.fspath` to convert path-like objects to string/bytes, whatever the return from `__fspath__` is what
    Wildcard Match will accept. Don't try to convert paths via `__str__` or `__bytes__` as not all path-like objects may
    implement both.
-   **FIX**: Better checking of types to ensure consistent failure if the path, pattern, or root directory of are not
    all of type `str` or `bytes`.
-   **FIX**: Some internal fixes and refactoring.
-   **FIX**: Refactor code to take advantage of `bracex`'s ability to abort parsing on extremely large pattern
    expansions. Patterns like `{1..10000000}` will now abort dramatically quicker. Require `bracex` 2.1.1 which aborts
    much quicker.
-   **FIX**: Fix some corner cases where limit would not abort correctly.

## 8.0.1

-   **FIX**: Small bug in `[:alpha:]` range.

## 8.0

-   **NEW**: `WcMatch`'s `on_init` hook now only accepts `kwargs` and not `args`.
-   **NEW**: Cosmetic change of referring to the first `__init__` parameter as `root_dir` instead of `base`. This is to
    make it more clear when we are talking about the overall root directory that all paths are relative to vs the base
    path of a file which is relative to the root directory and the actual file name.
-   **NEW**: Internal attribute of `WcMatch` changed from `base` to `_root_dir`. This attribute is not really meant to
    be referenced by users and as been marked as private.
-   **NEW**: Drop requirement for `backrefs` and update documentation to note that POSIX properties never actually
    enabled the use of Unicode properties. While the documentation stated this and it was probably intended, it was
    never actually enabled. Currently, Wildcard match has chosen to keep with the ASCII definition for now as it has
    been since the feature was introduced. This may change in the future if there is demand for it.
-   **NEW**: Add `[:word:]` POSIX character class.

## 7.2

-   **NEW**: Drop Python 3.5 support.
-   **NEW**: Formally support Python 3.9 support.
-   **FIX**: Small fix for regular expression output to ensure `NODIR` pattern looks at both `/` and `\\` on Windows.

## 7.1

-   **NEW**: Translate functions will now use capturing groups for `EXTGLOB`/`EXTMATCH` groups in the returned regular
    expression patterns.

## 7.0.1

-   **FIX**: Ensure that when using `REALPATH` that all symlinks are evaluated.
-   **FIX**: Fix issue where an extended pattern can't follow right behind an inverse extended pattern.
-   **FIX**: Fix issues related to nested inverse glob patterns.

## 7.0

Check out [Release Notes](./release.md#upgrade-to-7.0) to learn more about upgrading to 7.0.

-   **NEW**: Recognize extended UNC paths.
-   **NEW**: Allow escaping any character in Windows drives for better compatibility with `SPLIT` and `BRACE` which
    requires a user to escape `{`, `}` and `|` to avoid expanding a pattern.
-   **NEW**: `raw_escape` now accepts the `raw_chars` parameter so that translation of Python character back references
    can be disabled.
-   **NEW**: Search functions that use `scandir` will not return `.` and `..` for wildcard patterns that require
    iterating over a directory to match the files against a pattern. This matches Python's glob and is most likely what
    most users expect. Pattern matching logic is unaffected.
-   **NEW**: Add `SCANDOTDIR` flag to enable previous behavior of injecting `.` and `..` in `scandir` results.
    `SCANDOTDIR` has no affect on match functions such as `globmatch` which don't use directory scanning.
-   **NEW**: Flag `NODOTDIR` has been added to disable patterns such as `.*` from matching `.` and `..`. When enabled,
    matching logic is changed to require a literal pattern of `.` and `..` to match the special directories `.` and `..`.
    This is more Zsh like.
-   **FIX**: Negative extended glob patterns (`!(...)`) incorrectly allowed for hidden files to be returned when one of
    the subpatterns started with `.`, even when `DOTMATCH`/`DOTGLOB` was not enabled.
-   **FIX**: When `NOUNIQUE` is enabled and `pathlib` is being used, you could still get non-unique results across
    patterns expanded with `BRACE` or `SPLIT` (or even by simply providing a list of patterns). Ensure that unique
    results are only returned when `NOUNIQUE` is not enabled.
-   **FIX**: Fix corner cases with `escape` and `raw_escape` with back slashes.
-   **FIX**: Ensure that `globmatch` does not match `test//` with pattern `test/*`.
-   **FIX**: `pathlib.match` should not evaluate symlinks that are on the left hand side of what was matched.

## 6.1

-   **NEW**: `EXTMATCH`/`EXTGLOB` can now be used with `NEGATE` without needing `MINUSNEGATE`. If a pattern starts with
    `!(`, and `NEGATE` and `EXTMATCH`/`EXTGLOB` are both enabled, the pattern will not be treated as a `NEGATE` pattern
    (even if `!(` doesn't yield a valid `EXTGLOB` pattern). To negate a pattern that starts with a literal `(`, you must
    escape the bracket: `!\(`.
-   **FIX**: Support Python 3.9.
-   **FIX**: Adjust pattern limit logic of `glob` to be consistent with other functions.

## 6.0.3

-   **FIX**: Fix issue where when `FOLLOW` and `GLOBSTAR` were used, a pattern like `**/*` would not properly match
    a directory which was a symlink. While Bash does not return a symlinked folder with `**`, `*` (and other patterns),
    should properly find the symlinked directory.
-   **FIX**: `pathlib` clearly states that the `match` method, if the pattern is relative, matches from the right.
    Wildcard Match used the same implementation that `rglob` used, which prepends `**/` to a relative pattern. This is
    essentially like `MATCHBASE`, but allows for multiple directory levels. This means that dot files (and special
    folders such as `.` and `..`) on the left side could prevent the path from matching depending on flags that were
    set. `match` will now be evaluated in such a way as to give the same right to left matching feel that Python's
    `pathlib` uses.

## 6.0.2

-   **FIX**: Fix logic related to dot files and `GLOBSTAR`. Recursive directory search should return all dot files,
    which should then be filtered by the patterns. They should not be excluded before being filtered by the pattern.

## 6.0.1

-   **FIX**: If we only have one pattern (exclusion patterns not included) we can disable unique path filtering on
    returns as you cannot have a duplicate path with only one inclusion pattern.

## 6.0

-   **NEW**: Tilde user expansion support via the new `GLOBTILDE` flag.
-   **NEW**: `glob` by default now returns only unique results, regardless of whether multiple patterns that match the
    same file were provided, or even when `BRACE` or `SPLIT` expansion produces new patterns that match the same file.
-   **NEW**: A new flag called `NOUNIQUE` has been added that makes `glob` act like Bash, which will return the same
    file multiple times if multiple patterns match it, whether provided directly or due to the result of `BRACE` or
    `SPLIT` expansion.
-   **NEW**: Limit number of patterns that can be processed (expanded and otherwise) to 1000. Allow user to change this
    value via an optional `limit` parameter in related API functions.
-   **FIX**: Matching functions that receive multiple patterns, or that receive a single pattern that expands to
    multiple, will filter out duplicate patterns in order avoid redundant matching. While the `WcMatch` class crawls the
    file system, it utilizes the aforementioned matching functions in it's operation, and indirectly takes advantage of
    this. `glob` (and related functions: `rglob`, `iglob`, etc.) will also filter redundant patterns except when
    `NOUNIQUE` is enabled, this is so they can better act like Bash when `NOUNIQUE` is enabled.
-   **FIX**: `BRACE` is now processed before `SPLIT` in order to fix a number of edge cases.
-   **FIX**: `RAWCHARS` was inconsistently applied at different times depending on what was calling it. It is now
    applied first followed by `BRACE`, `SPLIT`, and finally `GLOBTILDE`.

## 5.1.0

-   **NEW**: Add new parameter to `glob` related functions (except in `pathlib`) called `root_dir` that allows a user to
    specify a different working directory with either a string or path-like object. Path-like inputs are only supported
    on Python 3.6+.
-   **NEW**: Support path-like objects for `globmatch` and `globfilter` path inputs. Path-like inputs are only supported
    on Python 3.6+.
-   **FIX**: Filter functions should not alter the slashes of files it filters. Filtered strings and paths should be
    returned unaltered.

## 5.0.3

-   **FIX**: Rework `glob` relative path handling so internally it is indistinguishable from when it is given no
    relative path and uses the current working directory. This fixes an issue where `pathlib` couldn't handle negate
    patterns properly (`!negate`).

## 5.0.2

-   **FIX**: Fix case where a `GLOBSTAR` pattern, followed by a slash, was not disabling `MATCHBASE`.
-   **FIX**: Fix `pathlib` relative path resolution in glob implementations.

## 5.0.1

-   **FIX**: In `glob`, avoid using up too many file descriptors by acquiring all file/folder names under a directory in
    one batch before recursing into other folders.

## 5.0

-   **NEW**: Add `wcmatch.pathlib` which contains `pathlib` variants that uses `wcmatch.glob` instead of the default
    Python glob.
-   **NEW**: `escape` and `raw_escape` can manually be forced to use Windows or Linux/Unix logic via the keyword only
    argument by setting to `False` or `True` respectively. The default is `None` which will auto detect the system.
-   **NEW**: The deprecated flag `FORCECASE` has now been removed.
-   **NEW**: The deprecated functions `globsplit` and `fnsplit` have been removed.
-   **NEW**: The deprecated variables `version` and `version_info` have been removed.

## 4.3.1

-   **FIX**: Regression for root level literal matches in `glob`.
-   **FIX**: Bug where `glob` would mistakenly abort if a pattern started with a literal file or directory and could not
    match a file or directory. This caused subsequent patterns in the chain to not get evaluated.

## 4.3.0

-   **NEW**: Add `CASE` flag which allows for case sensitive paths on Linux, macOS, and Windows. Windows drive letters
    and UNC `//host-name/share-name/` portion are still treated insensitively, but all directories will be treated with
    case sensitivity.
-   **NEW**: With the recent addition of `CASE` and `FORCEUNIX`, `FORCECASE` is no longer needed. Deprecate `FORCECASE`
    which will be removed at some future point.

## 4.2.0

-   **NEW**: Drop Python 3.4 support.
-   **NEW**: Add flags `FORCEWIN` and `FORCEUNIX` to force Windows or Linux/Unix path logic on commands that do not
    access the file system: `translate`, `fnmatch`, `filter`, `globmatch`, `globfilter`, etc. These flags will not work
    with `glob`, `iglob` or with the `WcMatch` class. It also will not work when using the `REALPATH` flag with things
    like `fnmatch`, `filter`, `globmatch`, `globfilter`.
-   **FIX**: `glob` corner case where the first folder, if defined as a literal name (not a magic pattern), would not be
    treated properly if `IGNORECASE` was enabled in Linux.

## 4.1.0

-   **NEW**: Add `WcMatch.is_aborted`.
-   **FIX**: Remove deprecation of `kill` and `reset` in `WcMatch`. There are legitimate reasons to not deprecate
    killing via `kill` instead of simply breaking.
-   **FIX**: If for any reason, a file exists, but fails "is directory" check, consider it as a file.

## 4.0.1

-   **FIX**: Fix regression with exclusion patterns that use braces in `glob`.
-   **FIX**: Translate functions should have `NODIR` patterns exclude if matched not exclude if not matched.

## 4.0

-   **NEW**: Deprecated `WcMatch` class methods `kill` and `reset`. `WcMatch` should be broken with a simple `break`
    statement instead.
-   **NEW**: Add a new flag `MARK` to force `glob` to return directories with a trailing slash.
-   **NEW**: Add `MATCHBASE` that causes glob related functions and `WcMatch`, when the pattern has no slashes in it, to
    seek for any file anywhere in the tree with a matching basename.
-   **NEW**: Add `NODIR` that causes `glob` matchers and crawlers to only match and return files.
-   **NEW**: Exclusion patterns (enabled with `NEGATE`) now always enable `DOTALL` in the exclusion patterns. They also
    will match symlinks in `**` patterns. Only non `NEGATE` patterns that are paired with a `NEGATE` pattern are subject
    to symlinks and dot rules. Exclusion patterns themselves allow dots and symlinks to make filtering easier.
-   **NEW**: Exclusion patterns no longer provide a default inclusion pattern if one is not specified. Exclusion
    patterns are meant to filter the results of inclusion patterns. You can either use the `SPLIT` flag and provide an
    inclusion pattern with your default ('default_pattern|!exclusion'), or feed in a list of multiple patterns instead
    of a single string (`['inclusion', '!exclusion']`). If you really need the old behavior, you can use the `NEGATEALL`
    flag which will provide a default inclusion pattern that matches all files.
-   **NEW**: Translate now outputs exclusion patterns so that if they match, the file is excluded. This is opposite
    logic to how it used to be, but is more efficient.
-   **FIX**: An empty pattern in `glob` should not match slashes.

## 3.0.2

-   **FIX**: Fix an offset issue when processing an absolute path pattern in `glob` on Linux or macOS.
-   **FIX**: Fix an issue where the `glob` command would use `GLOBSTAR` logic on `**` even when `GLOBSTAR` was disabled.

## 3.0.1

-   **FIX**: In the `WcMatch` class, defer hidden file check until after the file or directory is compared against
    patterns to potentially avoid calling hidden if the pattern doesn't match. The reduced `lstat` calls improve
    performance.

## 3.0

-   **NEW**: `globsplit` and `fnsplit` have been deprecated. Users are encouraged to use the new `SPLIT` flag to allow
    functions to use multiple wildcard paths delimited by `|`.
-   **NEW**: `globmatch` and `globfilter` will now parse provided paths as real paths if the new `REALPATH` flag is set.
    This has the advantage of allowing the commands to be aware of symlinks and properly apply related logic (whether to
    follow the links or not). It also helps to clarify ambiguous cases where it isn't clear if a file path references a
    directory because the trailing slash was omitted. It also allows the command to be aware of Windows drives evaluate
    the path in proper context compared to the current working directory.
-   **NEW**: `WcMatch` class no longer accepts the `recursive` or `show_hidden` parameter, instead the `RECURSIVE` or
    `HIDDEN` flag must be used.
-   **NEW**: `WcMatch` class now can search symlink directories with the new `SYMLINK` flag.
-   **NEW**: `glob` and `iglob` functions now behave like Bash 5.0 in regards to symlinks in `GLOBSTAR` (`**`).
    `GLOBSTAR` will ignore symlink directories. This affects other functions such as `globmatch` and `globfilter` when
    the `REALPATH` flag is enabled.
-   **NEW**: New flag called `FOLLOW` was added to force related `glob` commands to recognize and follow symlink
    directories.
-   **FIX**: Fix `glob` regression where inverse patterns such as `!**/test/**` would allow a directory `base/test` to
    match when it should have excluded it.
-   **FIX**: `glob` should handle root paths (`/`) properly, and on Windows, it should assume the drive of the current
    working directory.

## 2.2.1

-   **FIX**: `EXTMATCH`/`EXTGLOB` should allow literal dots and should not treat dots like sequences do.
-   **FIX**: Fix `!(...)` extended match patterns in `glob` and `globmatch` so that they properly match `.` and `..` if
    their pattern starts with `.`.
-   **FIX**: Fix `!(...)` extended match patterns so that they handle path separators correctly.
-   **FIX**: Patterns such as `?` or `[.]` should not trigger matching directories `.` and `..` in `glob` and
    `globmatch`.

## 2.2.0

-   **NEW**: Officially support Python 3.8.

## 2.1.0

-   **NEW**: Deprecate `version` and `version_info` in favor of the more standard `__version__` and `__version_info__`.
-   **FIX**: Fix issue where exclusion patterns would trigger before end of path.
-   **FIX**: Fix `GLOBSTAR` regular expression pattern issues.

## 2.0.3

-   **FIX**: In `glob`, properly handle files in the current working directory when give a literal pattern that matches
    it.

## 2.0.2

-   **FIX**: `wcmatch` override events (`on_error` and `on_skip`) should verify the return  is **not None** and not
    **not falsy**.

## 2.0.1

-   **FIX**: Can't install due to requirements being assigned to setup opposed to install.

## 2.0

> [!danger] Breaking Changes
> Version 2.0 introduces breaking changes in regards to flags.  This is meant to bring about consistency amongst the
> provided libraries. Flag names have been changed in some cases, and logic has been inverted in some cases.

-   **NEW**: Glob's `NOBRACE`, `NOGLOBSTAR`, and `NOEXTGLOB` flags are now `BRACE`, `GLOBSTAR`, and `EXTGLOB` and now
    enable the features instead of disabling the features. This logic matches the provided `fnmatch` and `wcmatch`.
-   **NEW**: Glob's `DOTGLOB` and `EXTGLOB` also have the respective aliases `DOTMATCH` and `EXTMATCH` to provide
    consistent flags across provided libraries, but the `GLOB` variants that match Bash's feature names can still be
    used.
-   **NEW**: `fnmatch`'s `PERIOD` flag has been replaced with `DOTMATCH` with inverted logic from what was originally
    provided.
-   **NEW**: Documentation exposes the shorthand form of flags: `FORCECASE` --> `F`, etc.
-   **FIX**: Wcmatch always documented that it had the flag named `EXTMATCH`, but internally it was actually `EXTGLOB`,
    this was a bug though. `EXTMATCH` is now the documented and the actual flag to use.

## 1.0.2

-   **FIX**: Officially support Python 3.7.

## 1.0.1

-   **FIX**: Ensure that all patterns in `glob` that have a directory preceding `**` but also end with `**` returns the
    preceding directory.
-   **FIX**: Fix byte conversion in path normalization.
-   **FIX**: Ensure POSIX character classes, when at the start of a sequence, properly have hyphens escaped following
    it. `[[:ascii:]-z]` should convert to `[\x00-\x7f\\-b]` not `[\x00-\x7f-b]`.
-   **FIX**: Fix an issue where we would fail because we couldn't covert raw characters even though raw character
    parsing was disabled.
-   **FIX**: Better default for file patterns.  Before if no pattern was provided for files, `'*'` was assumed, now it
    is `''`, and if `''` is used, all files will be matched. This works better for when full path is enabled as you get
    the same file matching logic.

## 1.0

-   **NEW**: Initial release
