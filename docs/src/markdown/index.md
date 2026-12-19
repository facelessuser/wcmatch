# Wildcard Match

> [!warning] Important Security Considerations!
> Learn more [here](#security-considerations), and be thoughtful about what you provide to this library in production
> systems.

## Overview

Wildcard Match translates the more simple, path-centric syntax of glob patterns to regular expression for the purpose of
iterating and matching file systems

Wildcard Match provides an enhanced [`fnmatch`](./fnmatch.md), [`glob`](./glob.md), and [`pathlib`](./pathlib.md)
library in order to provide file matching and globbing that more closely follows the features found in Bash. In some
ways these libraries are similar to Python's builtin libraries as they provide a similar interface to match, filter, and
glob the file system. But they also include a number of features found in Bash's globbing such as backslash escaping,
brace expansion, extended glob pattern groups, etc. They also add a number of new useful functions as well, such as
[`globmatch`](./glob.md#globmatch) which functions like [`fnmatch`](./fnmatch.md#fnmatch), but for paths.

Wildcard Match also adds a file search utility called [`wcmatch`](./wcmatch.md) that is built on top of
[`fnmatch`](./fnmatch.md#fnmatch) and [`globmatch`](./glob.md#globmatch). It was originally written for
[Rummage](https://github.com/facelessuser/Rummage), but split out into this project to be used by other projects that
may find its approach useful.

Bash is used as a guide when making decisions on behavior for [`fnmatch`](./fnmatch.md) and [`glob`](./glob.md).
Behavior may differ from Bash version to Bash version, but an attempt is made to keep Wildcard Match up with the latest
relevant changes. With all of this said, there may be a few corner cases in which we've intentionally chosen to not
*exactly* mirror Bash. If an issue is found where Wildcard Match seems to deviate in an illogical way, we'd love to hear
about it in the [issue tracker][issues].

## Features

A quick overview of Wildcard Match's Features:

-   Provides an interface comparable to Python's builtin in [`fnmatch`][fnmatch], [`glob`][glob], and
    [`pathlib`][pathlib].
-   Allows for a much more configurable experience when matching or globbing with many more features.
-   Adds support for `**` in glob.
-   Adds support for Zsh style `***` recursive glob for symlinks.
-   Adds support for escaping characters with `\`.
-   Add support for POSIX style character classes inside sequences: `[[:alnum:]]`, etc. The `C` locale is used.
-   Adds support for brace expansion: `a{b,{c,d}}` --> `ab ac ad`.
-   Adds support for expanding `~` or `~username` to the appropriate user path.
-   Adds support for extended match patterns: `@(...)`, `+(...)`, `*(...)`, `?(...)`, and `!(...)`.
-   Adds ability to match path names via the path centric `globmatch`.
-   Provides a [`pathlib`][pathlib] variant that uses Wildcard Match's `glob` library instead of Python's default.
-   Provides an alternative file crawler called `wcmatch`.
-   And more...

## Installation

Installation is easy with pip:

```console
$ pip install wcmatch
```

## Libraries

-   [`fnmatch`](./fnmatch.md): A file name matching library.
-   [`glob`](./glob.md): A file system searching and file path matching library.
-   [`pathlib`](./pathlib.md): A implementation of Python's `pathlib` that uses our own `glob` implementation.
-   [`wcmatch`](./wcmatch.md): An alternative file search library built on `fnmatch` and `globmatch`.

## Security Considerations

Wildcard Match makes globbing with regular expressions easier and allows translation of the more simple, path-centric
syntax of glob patterns to regular expression for the purpose of iterating and matching file systems.

Regular expression engines like those in JavaScript, Python, Java, etc. choose compatibility and expressiveness over
guaranteed performance, accepting the risk of catastrophic backtracking when patterns contain nested quantifiers or
overlapping alternations.

ReDoS (Regular Expression Denial of Service) cases are those that specifically target the areas where a regular
expression engine does not guarantee optimal performance.

Because Wildcard Match builds its matching upon the Python regular expression engine, it can take advantage of the
engine's power, but is also susceptible to the engine's weaknesses.

We take security seriously, and have taken many measures to reduce cases with less efficient patterns and logic, but it
is important to note that it will always be susceptible to some ReDoS cases because it is built on an engine that is
susceptible to ReDoS cases.

In general, we try to be transparent about features that we know, or later discover to be, susceptible to performance
based issues. Often, the more powerful and expressive the feature, the more susceptible it may be to such cases.

-  `EXTGLOB`/`EXTMATCH` flags allow for powerful groups of patterns that align with regular expression groups (e.g.
    `(...)+`, `(...)*`, `(...)?`, etc.). Extended glob patterns allow for more complex combinations without expanding a
    pattern into multiple patterns, but with this expressiveness comes the increased possibility of creating patterns
    that could cause overlapping alternations and/or catastrophic backtracking. The same rules for crafting good regular
    expression groups should be applied to extended glob patterns in the form: `@(...)`, `+(...)`, `*(...)`, `?(...)`, and
    `!(...)`.

    Scanning for potential pattern overlaps within extended glob patterns would be very expensive and error prone to
    perform on our end. If running in an environment where the risk of sub-optimal performance is not tolerable, this
    behavior is optional and does not need to be enabled.

    **Extended groups add risks that plain wildcards do not.** We avoid most of the backtracking that several `*` in a
    name can cause, but we often cannot once extended groups are involved. A `*` loses that protection if there is an
    extended group between it and the next `*`. The exceptions are an `@(...)` group in which every pattern matches the
    same number of characters, such as `@(a|b)`, and, without `CAPTURE`, such a `+(...)` group, or a `*(...)` or
    `?(...)` group, that is right next to a `*`. Short patterns that look harmless, such as `*+(a|aa)*+(a|aa)*c` or
    `*!(x)*!(x)*c`, can take many seconds to reject a name of a couple hundred characters, which is an ordinary length
    for a file name. Limiting the length of names reduces the risk, but may not remove it. If patterns or names come
    from untrusted sources, and slow matching cannot be tolerated, do not enable `EXTGLOB`/`EXTMATCH`.

    Additionally, `!(...)` is a pattern that _mostly_ follows Bash, and it requires complex processing and regular
    expressions to get as close as we do. In most practical cases, usage should be fine, but overly complex patterns,
    paired with other badly performing patterns, such as "greedy" ones, can be slow.

    Translating `!(...)` copies the text that follows an inverse group into the group, so the regular expression for
    patterns with many chained or nested inverse groups, such as `!(a*)!(a*)!(a*)`, grows exponentially with the number
    of groups. Before 13.0.1, a pattern under 100 bytes could use gigabytes of memory while it was being translated, no
    matter how small the input limits were. Translation is now refused with an exception, before the text is built,
    once the regular expression for inverse groups passes `100000` characters. Applications that accept patterns from
    untrusted sources should still be prepared to handle that exception, as with the multi-pattern limit.

-   The `NUMRANGE` flag allows number ranges, such as `<1-100>` or `<0->`, which can match different amounts of digits.
    When several ranges can match the same digits, the regular expression engine may try every way of splitting the
    digits between them before it gives up. Each additional range can multiply the work by the length of the digits.

    We avoid this in many cases when there is a `*` between the ranges, such as `<0->*<0->.log`, but not when ranges are
    right next to each other, such as `<0-><0-><0->.log`, or are only separated by something that can also match a
    digit, such as `<0->?<0->?<0->.log`. Ranges with an upper limit are affected as well, as they accept any number of
    leading zeros. These patterns can take seconds to reject a name with a thousand digits, and more ranges need fewer
    digits.

    Combining ranges with extended groups that can match digits, such as `+(1)<0->*<0->.log`, can be much slower, and
    can take around a second with a name of only a few hundred characters.

    Separating ranges with a character that is not a digit, such as `<0->-<0->-<0->.log`, avoids the issue. If patterns
    come from untrusted sources, and slow matching cannot be tolerated, do not enable `NUMRANGE`.

-   The `GLOBSTAR` flag allows `**` to match any number of directories. When a pattern has several `**` with text
    between them, such as `**/src/**/test/**/*.py`, and a long path does not match it, the regular expression engine
    may try every way of splitting the path between the `**` before it gives up. Each `**` can multiply the work by
    the length of the path, so the time to decide that a path does not match can grow very quickly.

    To avoid this, the text between two `**` is only searched for once when that is enough. This is the case when the
    text is made of literal characters, `?`, character classes, `*`, number ranges, and extended glob groups. With
    these, it does not matter how many `**` a pattern has, and the time grows linearly with the length of the path.

    This is not enough when the text can match a name that a `**` cannot match in its place, so the first place the
    text matches may not be the one that lets the rest of the pattern match:

    -   An extended group with an alternative that starts with a dot, such as `**/@(src|.cache)/**/test/**/*.py`, can
        match a hidden name. A `**` cannot match a hidden name unless `DOTMATCH` is enabled. A literal dot, such as
        `**/.cache/**/test/**/*.py`, is not affected, as it can only match a hidden name.
    -   A dot that follows only groups that can match nothing, such as `**/?(a).git/**/test/**/*.py`, is affected in the
        same way without `DOTMATCH`, as `?(a).git` matches both `a.git` and the hidden name `.git`.
    -   With `DOTMATCH`, a wildcard that starts with a dot, such as `.*` in `**/.*/**/test/**/*.py`, can match `.` and
        `..`, which a `**` never matches.
    -   With `REALPATH`, a path that exists and crosses a symlink inside a `**` is matched a second time without this
        shortcut, as a different way of splitting the path may avoid the symlink.

    The first three cases are avoided by enabling `NODOTDIR` along with `DOTMATCH`. A wildcard can then no longer match
    `.` and `..`, and a `**` can match every other name that the text can. Without `DOTMATCH`, a `**` still cannot match
    a hidden name, so the first two cases still apply.

    In the cases that remain, the time to reject a path grows as a power of the length of the path. Every `**` that is
    followed by text from the cases above adds one to the power, wherever it is in the pattern, and other `**` in the
    pattern do not change that. With one such `**`, the time grows with the square of the length of the path, which is
    cheap even for a path of a few kilobytes. With two or more, a path of a few kilobytes can take many seconds, and
    every one added makes it much worse. With `REALPATH`, every `**` counts. If untrusted paths are matched with
    patterns like these, limit the length of the paths, use at most one such `**` in a pattern, or both.

Not all potential performance issues are specifically related to ReDoS.

-   The `BRACE` flag is very powerful and functionally different than extended glob patterns. Instead of using regular
    expression branching logic via groups, `BRACE` allows a user to quickly transform a single pattern into multiple,
    separate pattern combinations. With this power, a single pattern may expand into 10, 100, or even 10000 patterns.
    Each pattern must be iterated separately. This explosion in patterns is extremely useful if used thoughtfully, but
    can also impact performance at undesirable times if used carelessly.

    By default, we provide limits to pattern expansions, but users are responsible for setting limits that they find
    appropriate. If the risk of pattern expansions outweighs the usefulness for the given user, the feature is optional
    and does not need to be enabled.

-   Traversing symlinks, whether with the `FOLLOW` flag, `***` with `GLOBSTARLONG`, or the `SYMLINKS` flag in
    [`wcmatch`](./wcmatch.md), carries its own risks. Loops are not detected, and just two symlinks that form loops, or
    a few dozen directories linked in a chain, can provide so many paths that a search never practically finishes.
    Symlinks can also lead outside of the directory being searched. On Windows, all of this applies to junctions too.

    Only traverse symlinks in directories that you trust. Traversal is optional, but without these flags, other parts of
    a pattern, such as `*` or a literal name, will still traverse symlinks. See
    [Symlink Traversal Risks](./glob.md#follow) for more information.

Below is our general guide for using Wildcard Match safely:

-   Wildcard Match usage should be treated similar to regular expression usage as input patterns into Wildcard Match
    become regular expression patterns.
-   The user should make themselves aware of the types of bad patterns that should be avoided when using regular
    expression groups and apply them to extended glob groups.
-   If this tool is being deployed in an environment where the risks of using a specific optional feature cannot be
    tolerated, it should not be enabled.
-   The user should be thoughtful about where Wildcard Match is deployed.
-   Limiting the size of user input is always a good practice if the intent is to allow processing untrusted user input.

Wildcard Match does not limit input string sizes ourselves and place that responsibility on the user. We do not restrict
which features a user can use, but try to be clear about the pros and cons of the feature and allow the user to
enable/disable them using their own judgement.

We will do our best to fix or reduce any issues brought to our attention, performance or otherwise, especially if the
cost is reasonable to address on our side, but we do not guarantee performance in all cases. For any issues that are not
practical to fix on our side, and are either explicitly caused by the regular expression engine or are a known risk of
an optional feature described here, we will redirect reports to this section within our documentation as our official
answer.

Lastly, and to make things abundantly clear, if you create a performance critical system where you take user input and
use that input as the source of regular expression patterns, **you will be subject to performance based
vulnerabilities**. Please use this tool in appropriate environments and thoughtfully consider which features to use in
order to reduce the risk of exposure.
