# `wcmatch.fnmatch`

```py
from wcmatch import fnmatch
```

## Syntax

The `fnmatch` library is similar to the builtin [`fnmatch`][fnmatch], but with some enhancements and some differences.
It is mainly used for matching filenames with glob patterns. For path names, Wildcard Match's
[`globmatch`](./glob.md#globmatch) is a more appropriate choice. Not all of the features listed below are enabled by
default. See [flags](#flags) for more information.

> [!tip] Backslashes
> When using backslashes, it is helpful to use raw strings. In a raw string, a single backslash is used to escape a
> character `#!py r'\?'`.  If you want to represent a literal backslash, you must use two: `#!py r'some\\path'`.

Pattern           | Meaning
----------------- | -------
`*`               | Matches everything.
`?`               | Matches any single character.
`[seq]`           | Matches any character in seq.
`[!seq]`          | Matches any character not in seq. Will also accept character exclusions in the form of `[^seq]`.
`[[:alnum:]]`     | POSIX style character classes inside sequences. See [POSIX Character Classes](#posix-character-classes) for more info.
`\`               | Escapes characters. If applied to a meta character or non-meta characters, the character will be treated as a literal character. If applied to another escape, the backslash will be a literal backslash.
`!`               | When used at the start of a pattern, the pattern will be an exclusion pattern. Requires the [`NEGATE`](#negate) flag. If also using the [`MINUSNEGATE`](#minusnegate) flag, `-` will be used instead of `!`.
`?(pattern_list)` | The pattern matches if zero or one occurrences of any of the patterns in the `pattern_list` match the input string. Requires the [`EXTMATCH`](#extmatch) flag.
`*(pattern_list)` | The pattern matches if zero or more occurrences of any of the patterns in the `pattern_list` match the input string. Requires the [`EXTMATCH`](#extmatch) flag.
`+(pattern_list)` | The pattern matches if one or more occurrences of any of the patterns in the `pattern_list` match the input string. Requires the [`EXTMATCH`](#extmatch) flag.
`@(pattern_list)` | The pattern matches if exactly one occurrence of any of the patterns in the `pattern_list` match the input string. Requires the [`EXTMATCH`](#extmatch) flag.
`!(pattern_list)` | The pattern matches if the input string cannot be matched with any of the patterns in the `pattern_list`. Requires the [`EXTMATCH`](#extmatch) flag.
`{}`              | Bash style brace expansions.  This is applied to patterns before anything else. Requires the [`BRACE`](#brace) flag.
`<number-number>` | ZSH style number ranges. Requires [`NUMRANGE`](#numrange) flag.

-   Slashes are generally treated as normal characters, but on windows they are normalized. On Windows, `/` will match
    both `/` and `\\`. There is no need to explicitly use `\\` in patterns on Windows, but if you do, they must be escaped
    to specify a literal `\\`. If a backslash is escaped, it will match all valid windows separators, just like `/` does.
-   By default, `.` is *not* matched by `*`, `?`, and `[]`. See the [`DOTMATCH`](#dotmatch) flag to match `.` at
    the start of a filename without a literal `.`.

--8<-- "posix.md"

## Multi-Pattern Limits

Many of the API functions allow passing in multiple patterns or using either [`BRACE`](#brace) or
[`SPLIT`](#split) to expand a pattern in to more patterns. The number of allowed patterns is limited `1000`, but
you can raise or lower this limit via the keyword option `limit`. If you set `limit` to `0`, there will
be no limit.

> [!new] New 6.0
> The imposed pattern limit and corresponding `limit` option was introduced in 6.0.

## Precompiling

> [!new] New 10.1

While patterns are often cached, auto expanding patterns, such as `'file{a, b, c}'` will have each individual
permutation cached (up to the cache limit), but not the entire pattern. This is to prevent the cache from exploding with
really large patterns such as `{1..100}`. Essentially, individual patterns are cached, but not the expansion of a
pattern into many patterns.

If it is planned to reuse a pattern and the performance hit of recompiling is not desired, you can precompile a matcher
object via [`fnmatch.compile`](#compile) which returns a [`WcMatcher`](#wcmatcher) object.

```py play
import wcmatch.fnmatch as fnmatch
m = fnmatch.compile('*.md')
m.match('README.md')
m.filter(['test.txt', 'file.md', 'README.md'])
```

## API

#### `fnmatch.fnmatch` {: #fnmatch}

```py
def fnmatch(filename, patterns, *, flags=0, limit=1000, exclude=None)
```

`fnmatch` takes a file name, a pattern (or list of patterns), and flags.  It also allows configuring the [max pattern
limit](#multi-pattern-limits). Exclusion patterns can be specified via the `exclude` parameter which takes a pattern or
a list of patterns. It will return a boolean indicating whether the file name was matched by the pattern(s).

```py play
from wcmatch import fnmatch
fnmatch.fnmatch('test.txt', '@(*.txt|*.py)', flags=fnmatch.EXTMATCH)
```

When applying multiple patterns, a file matches if it matches any of the patterns:

```py play
from wcmatch import fnmatch
fnmatch.fnmatch('test.txt', ['*.txt', '*.py'])
```

Exclusions can be used by taking advantage of the `exclude` parameter. It takes a single exclude pattern or a list of
patterns. Files that match the exclude pattern will not be matched.

```py play
from wcmatch import fnmatch
fnmatch.fnmatch('test.py', '*', exclude='*.py')
fnmatch.fnmatch('test.txt', '*', exclude='*.py')
```

Inline exclusion patterns are allowed as well. When exclusion patterns are used in conjunction with inclusion patterns,
a file will be considered matched if one of the inclusion patterns match **and** none of the exclusion patterns match.
If an exclusion pattern is given without any inclusion patterns, the pattern will match nothing. Exclusion patterns are
meant to filter other patterns, not match anything by themselves.

```py play
from wcmatch import fnmatch
fnmatch.fnmatch('test.py', '*|!*.py', flags=fnmatch.NEGATE | fnmatch.SPLIT)
fnmatch.fnmatch('test.txt', '*|!*.py', flags=fnmatch.NEGATE | fnmatch.SPLIT)
fnmatch.fnmatch('test.txt', ['*.txt', '!avoid.txt'], flags=fnmatch.NEGATE)
fnmatch.fnmatch('avoid.txt', ['*.txt', '!avoid.txt'], flags=fnmatch.NEGATE)
```

As mentioned, exclusion patterns need to be applied to a inclusion pattern to work, but if it is desired, you can force
exclusion patterns to assume all files should be filtered with the exclusion pattern(s) with the
[`NEGATEALL`](#negateall) flag. Essentially, it means if you use a pattern such as `!*.md`, it will assume two
pattern were given: `*` and `!*.md`.

```py play
from wcmatch import fnmatch
fnmatch.fnmatch('test.py', '!*.py', flags=fnmatch.NEGATE | fnmatch.NEGATEALL)
fnmatch.fnmatch('test.txt', '!*.py', flags=fnmatch.NEGATE | fnmatch.NEGATEALL)
```

> [!new] New 6.0
> `limit` was added in 6.0.

> [!new] New 8.4
>`exclude` parameter was added.

#### `fnmatch.filter` {: #filter}

```py
def filter(filenames, patterns, *, flags=0, limit=1000, exclude=None):
```

`filter` takes a list of filenames, a pattern (or list of patterns), and flags. It also allows configuring the [max
pattern limit](#multi-pattern-limits). Exclusion patterns can be specified via the `exclude` parameter which takes a
pattern or a list of patterns.It returns a list of all files that matched the pattern(s). The same logic used for
[`fnmatch`](#fnmatch) is used for `filter`, albeit more efficient for processing multiple files.

```py play
from wcmatch import fnmatch
fnmatch.filter(['a.txt', 'b.txt', 'c.py'], '*.txt')
```

> [!new] New 6.0
> `limit` was added in 6.0.

> [!new] New 8.4
> `exclude` parameter was added.

#### `fnmatch.compile` {: #compile}

> [!new] New 10.1

```py
def compile(patterns, *, flags=0, limit=1000, exclude=None):
```

The `compile` function takes a file pattern (or list of patterns) and flags. It also allows configuring the [max pattern
limit](#multi-pattern-limits). Exclusion patterns can be specified via the `exclude` parameter which takes a pattern or
a list of patterns. It returns a [`WcMatcher`](#wcmatcher) object which can match or filter file paths depending on
which method is called.

```py play
import wcmatch.fnmatch as fnmatch
m = fnmatch.compile('*.md')
m.match('README.md')
m.filter(['test.txt', 'file.md', 'README.md'])
```

#### `fnmatch.WcMatcher` {: #wcmatcher}

The `WcMatcher` class is returned when a pattern is precompiled with [`compile`](#compile). It has two methods: `match`
and `filter`.

```py
def match(self, filename):
```

This `match` method allows for matching against a precompiled pattern.

```py play
import wcmatch.fnmatch as fnmatch
m = fnmatch.compile('*.md')
m.match('README.md')
```

```py
def filter(self, filenames):
```

The `filter` method allows for filtering paths against a precompiled pattern.

```py play
import wcmatch.fnmatch as fnmatch
m = fnmatch.compile('*.md')
m.filter(['test.txt', 'file.md', 'README.md'])
```

#### `fnmatch.translate` {: #translate}

```py
def translate(patterns, *, flags=0, limit=1000, exclude=None):
```

`translate` takes a file pattern (or list of patterns) and flags. It also allows configuring the [max pattern
limit](#multi-pattern-limits). Exclusion patterns can be specified via the `exclude` parameter which takes a pattern or
a list of patterns. It returns two lists: one for inclusion patterns and one for exclusion patterns. The lists contain
the regular expressions used for matching the given patterns. It should be noted that a file is considered matched if it
matches at least one inclusion pattern and matches **none** of the exclusion patterns.

```py play
from wcmatch import fnmatch
fnmatch.translate('*.{a,{b,c}}', flags=fnmatch.BRACE)
fnmatch.translate('**|!*.{a,{b,c}}', flags=fnmatch.BRACE | fnmatch.NEGATE | fnmatch.SPLIT)
```

The main goal of `translate` is to return a regex that matches a file path. Advanced regex features, such as extracting
specific groups, are not really the goal. When using [`EXTMATCH`](#extmatch) patterns, extend groups will be
returned as a capturing groups, but only when the [`CAPTURE`](#capture) flag is enabled. [`CAPTURE`](#capture) only
works with `translate` and will also disable regex pattern optimizations to ensure the regex groups align with the user
input groups. Advanced regex features such as naming groups does not currently fit into the pattern matching syntax is
not currently planned.

```py play
from wcmatch import fnmatch
import re
gpat = fnmatch.translate("@(file)+([[:digit:]])@(.*)", flags=fnmatch.EXTMATCH | fnmatch.CAPTURE)
pat = re.compile(gpat[0][0])
pat.match('file33.test.txt').groups()
```

> [!note] Behavior Change in 11.0
> Capturing groups used to be created for each extended group by default, but now requires the [`CAPTURE`](#capture)
> flag.

> [!new] New 6.0
> `limit` was added in 6.0.

> [!new] New 7.1
> Translate patterns now provide capturing groups for [`EXTMATCH`](#extmatch) groups.

> [!new] New 8.4
> `exclude` parameter was added.

#### `fnmatch.escape` {: #escape}

```py
def escape(pattern):
```

The `escape` function will conservatively escape `-`, `!`, `~`, `*`, `?`, `(`, `)`, `[`, `]`, `|`, `{`, `}`, and `\`
with backslashes, regardless of what feature is or is not enabled. It is meant to escape filenames.

```py play
from wcmatch import fnmatch
fnmatch.escape('**file**{}.txt')
fnmatch.fnmatch('**file**{}.txt', fnmatch.escape('**file**{}.txt'))
```

> [!new] New 8.1
> An `escape` variant for `fnmatch` was made available in 8.1.

### `fnmatch.is_magic` {: #is_magic}

```py
def is_magic(pattern, *, flags=0):
    """Check if the pattern is likely to be magic."""
```

This checks a given filename or `pattern` to see if it is "magic" or not. The check is based on the enabled features via
`flags`. Filenames or patterns are expected to be/target full names. This variant of `is_magic` is meant to be run on
filenames or patterns for file names only. If you need to check patterns with full paths, particularly Windows paths
that include drive names or UNC sharepoints (which require special logic), it is recommended to use the
[`glob.is_magic`](./glob.md#is_magic) function.

```py play
fnmatch.is_magic('test')
fnmatch.is_magic('[test]ing?')
```

The table below illustrates which symbols are searched for based on the given feature. Each feature adds to the
"default". In the case of [`NEGATE`](#negate), if [`MINUSNEGATE`](#minusnegate) is also enabled,
[`MINUSNEGATE`](#minusnegate)'s symbols will be searched instead of [`NEGATE`](#negate)'s symbols.

Features                      | Symbols
----------------------------- | -------
Default                       | `?*[]\`
[`EXTMATCH`](#extmatch)       | `()`
[`BRACE`](#brace)             | `{}`
[`NUMRANGE`](#numrange)       | `<>`
[`NEGATE`](#negate)           | `!`
[`MINUSNEGATE`](#minusnegate) | `-`
[`SPLIT`](#split)             | `|`

> [!new] New 8.1
> Added `is_magic` in 8.1.

## Flags

#### `fnmatch.CASE, fnmatch.C` {: #case}

`CASE` forces case sensitivity. `CASE` has higher priority than [`IGNORECASE`](#ignorecase).

#### `fnmatch.IGNORECASE, fnmatch.I` {: #ignorecase}

`IGNORECASE` forces case insensitivity. [`CASE`](#case) has higher priority than `IGNORECASE`.

#### `fnmatch.RAWCHARS, fnmatch.R` {: #rawchars}

`RAWCHARS` causes string character syntax to be parsed in raw strings: `#!py r'\u0040'` --> `#!py r'@'`. This will
handle standard string escapes and Unicode including `#!py r'\N{CHAR NAME}'`.

#### `fnmatch.NEGATE, fnmatch.N` {: #negate}

`NEGATE` causes patterns that start with `!` to be treated as exclusion patterns. A pattern of `!*.py` would match any
file but Python files. Exclusion patterns cannot be used by themselves though, and must be paired with a normal,
inclusion pattern, either by utilizing the [`SPLIT`](#split) flag, or providing multiple patterns in a list.
Assuming the `SPLIT` flag, this means using it in a pattern such as `inclusion|!exclusion`.

If it is desired, you can force exclusion patterns, when no inclusion pattern is provided, to assume all files match
unless the file matches the excluded pattern. This is done with the [`NEGATEALL`](#negateall) flag.

`NEGATE` enables [`DOTMATCH`](#dotmatch) in all exclude patterns, this cannot be disabled. This will not affect the
inclusion patterns.

If `NEGATE` is set and exclusion patterns are passed via a matching function's `exclude` parameter, `NEGATE` will be
ignored and the `exclude` patterns will be used instead. Either `exclude` or `NEGATE` should be used, not both.

#### `fnmatch.NEGATEALL, fnmatch.A` {: #negateall}

`NEGATEALL` can force exclusion patterns, when no inclusion pattern is provided, to assume all files match unless the
file matches the excluded pattern. Essentially, it means if you use a pattern such as `!*.md`, it will assume two
patterns were given: `*` and `!*.md`, where `!*.md` is applied to the results of `*`.

Dot files will not be returned unless [`DOTMATCH`](#dotmatch).

#### `fnmatch.MINUSNEGATE, fnmatch.M` {: #minusnegate}

When `MINUSNEGATE` is used with [`NEGATE`](#negate), exclusion patterns are recognized by a pattern starting with
`-` instead of `!`. This plays nice with the [`EXTMATCH`](#extmatch) option.

#### `fnmatch.DOTMATCH, fnmatch.D` {: #dotmatch}

By default, [`fnmatch`](#fnmatch) and related functions will not match file or directory names that start with `.`
unless matched with a literal dot. `DOTMATCH` allows the meta characters (such as  `[]`, `*`, or `?`) to match dots like
any other character.

Since [`fnmatch`](#fnmatch) does not deal with paths, the names `.` and `..` are not special. With `DOTMATCH`, meta
characters and extended groups can match them like any other text, which is how Bash's `[[ name == pattern ]]` behaves.
This differs from [`glob`](./glob.md), where they are directories that are not matched unless a literal `.` is used.

> [!new] New 13.0.1
> With `DOTMATCH`, patterns that start with an extended group, e.g. `!(test)`, can match `.` and `..`.

#### `fnmatch.NUMRANGE, fnmatch.ZN` {: #numrange}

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
> `NUMRANGE` was added in 11.0.

#### `fnmatch.EXTMATCH, fnmatch.E` {: #extmatch}

`EXTMATCH` enables extended pattern matching. This includes special pattern lists such as `+(...)`, `*(...)`, `?(...)`,
etc. See the [syntax overview](#syntax) for more information.

> [!tip] EXTMATCH and NEGATE
> When using `EXTMATCH` and [`NEGATE`](#negate) together, if a pattern starts with `!(`, the pattern will not
> be treated as a [`NEGATE`](#negate) pattern (even if `!(` doesn't yield a valid `EXTMATCH` pattern). To
> negate a pattern that starts with a literal `(`, you must escape the bracket: `!\(`.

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

#### `fnmatch.CAPTURE, fnmatch.TC` {: #capture}

> [!new] New 11.0
> Added in 11.0 and only applies when passed to [`translate()`](#translate).

Wildcard Match employs some optimizations to produce less deeply nested regular expressions. The idea is simply that
certain patterns are equivalent to more deeply nested patterns: e.g. `+(a|@(b|c)|d)` -> `+(a|b|c|d)`, `+(a|*(b|c))` ->
`+(a|b|c|)`, or `!(!(a|b))` -> `@(a|b)`.

The [`translate()`](#translate) function will return the regular expression with capturing groups for each extended glob
group, when [`EXTMATCH`](#extmatch) and `CAPTURE`. This has the side effect of disabling some regex optimizations related
to extended glob patterns, but this is to ensure that the input groups match the output groups.

> [!warning] Under consideration for removal
> `CAPTURE` purposely does not implement some performance optimizations, as they would change what is captured, so some
> patterns can take much longer to match with it than without it. Read more about this in
> [Security Considerations](./index.md#security-considerations). We are considering dropping `CAPTURE` in a future
> release.

#### `fnmatch.BRACE, fnmatch.B` {: #brace}

`BRACE` enables Bash style brace expansion: `a{b,{c,d}}` --> `ab ac ad`. Brace expansion is applied before anything
else. When applied, a pattern will be expanded into multiple patterns. Each pattern will then be parsed separately.
Redundant, identical patterns are discarded[^1] by default.

Brace also allows generating ranges of numbers (`{0..100}`). Number ranges can also be specified at specific increments
(`{0..6..2}`). If needed, padding with leading zeros can be used for files that pad their values (`{000..006}`). Numbers
can be positive or negative.

Character ranges can also be specified, with or without numerical increments (`{a..z}`).

For simple patterns, it may make more sense to use [`EXTMATCH`](#extmatch) which will only generate a single
pattern which will perform much better: `@(ab|ac|ad)`. Additionally, [`NUMRANGE`](#numrange) can be used for simple
number ranges.

> [!warning] Massive Expansion Risk
> 1.  It is important to note that each pattern is matched separately, so patterns such as `{1..100}` would generate
>     **one hundred** patterns. Sometimes patterns like this are needed, so construct patterns thoughtfully and carefully.
>
> 2.  `BRACE` and [`SPLIT`](#split) both expand patterns into multiple patterns. Using these two syntaxes
>     simultaneously can exponential increase in duplicate patterns:
>
>     ```py play
>     from wcmatch import _wcparse
>     list(_wcparse.expand('test@(this{|that,|other})|*.py', fnmatch.BRACE | fnmatch.SPLIT | fnmatch.EXTMATCH, 1000))
>     ```
>
>     This effect is reduced as redundant, identical patterns are optimized away[^1]. But it is useful to know if
>     trying to construct efficient patterns.

[^1]: Identical patterns are only reduced by comparing case sensitively as POSIX character classes are case sensitive:
`[[:alnum:]]` =/= `[[:ALNUM:]]`.

#### `fnmatch.SPLIT, fnmatch.S` {: #split}

`SPLIT` is used to take a string of multiple patterns that are delimited by `|` and split them into separate patterns.
This is provided to help with some interfaces that might need a way to define multiple patterns in one input. It pairs
really well with [`EXTMATCH`](#extmatch) and takes into account sequences (`[]`) and extended patterns (`*(...)`)
and will not parse `|` within them.  You can also escape the delimiters if needed: `\|`.

While `SPLIT` is not as powerful as [`BRACE`](#brace), it's syntax is very easy to use, and when paired with
[`EXTMATCH`](#extmatch), it feels natural and comes a bit closer. It also much harder to create massive
expansions of patterns with it, except when paired *with* [`BRACE`](#brace). See [`BRACE`](#brace) and
it's warnings related to pairing it with `SPLIT`.

```py play
from wcmatch import fnmatch
fnmatch.fnmatch('test.txt', '*.txt|*.py', flags=fnmatch.SPLIT)
fnmatch.fnmatch('test.py', '*.txt|*.py', flags=fnmatch.SPLIT)
```

#### `fnmatch.FORCEWIN, fnmatch.W` {: #forcewin}

`FORCEWIN` will force Windows name and case logic to be used on Linux/Unix systems. It will also cause slashes to be
normalized. This is great if you need to match Windows specific names on a Linux/Unix system.

If `FORCEWIN` is used along side [`FORCEUNIX`](#forceunix), both will be ignored.

#### `fnmatch.FORCEUNIX, fnmatch.U` {: #forceunix}

`FORCEUNIX` will force Linux/Unix name and case logic to be used on Windows systems. This is great if you need to match
Linux/Unix specific names on a Windows system.

When using `FORCEUNIX`, the names are assumed to be case sensitive, but you can use [`IGNORECASE`](#ignorecase)
to use case insensitivity.

If `FORCEUNIX` is used along side [`FORCEWIN`](#forcewin), both will be ignored.
