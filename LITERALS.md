# Keep prices intact when a skill receives arguments

[Download the pack](https://github.com/abdallah-mosulhy/marketingskills-literals/releases/download/literals-v1.0.0/marketing-skills-claude-code.zip) · [One example skill](https://github.com/abdallah-mosulhy/marketingskills-literals/releases/download/literals-v1.0.0/reverse-engineer-marketing-claude-code.zip) · [Review policy](https://github.com/abdallah-mosulhy/marketingskills-literals/blob/main/scripts/claude-code-literals.json)

Abdallah Mosulhy added a Claude Code packaging target and local inspection command to an independent fork of [Corey Haines's Marketing Skills](https://github.com/coreyhaines31/marketingskills). The skills and their MIT license come from the upstream project. The new target changes only reviewed dollar signs in the packaged copies.

## Why a price can change

Claude Code uses a dollar sign followed by digits for a zero-based positional argument. In a skill discussing a free option, `$0` can become the first word the user supplied. In a longer invocation, a cap of `$5` can become the sixth argument. See [upstream issue 1316](https://github.com/coreyhaines31/marketingskills/issues/1316), [a separate report in Knowledge Work Plugins](https://github.com/anthropics/knowledge-work-plugins/issues/1286) and the [documented substitution rules](https://code.claude.com/docs/en/skills#available-string-substitutions).

For example, a synthetic skill author might write the following line.

```text
Compare $0 with $5.00 plans for $0.
```

After the author marks the first two uses as literal prices and the third as an intentional argument, the Claude Code copy contains

```text
Compare \$0 with \$5.00 plans for $0.
```

The two identical `$0` tokens can serve different purposes. A global search and replace would change both.

## Install a reviewed copy

1. Download the [complete archive](https://github.com/abdallah-mosulhy/marketingskills-literals/releases/download/literals-v1.0.0/marketing-skills-claude-code.zip) and extract it to a temporary folder. It contains 53 individual ZIPs, a manifest, the policy, this guide and the MIT license.
2. Pick the skill you need. Inspect its instructions and any scripts before installing it. For example, open `reverse-engineer-marketing-claude-code.zip` and review lines 26 and 28 of its SKILL.md.
3. Extract the chosen ZIP into the project's `.claude/skills/` directory. The expected layout is `.claude/skills/reverse-engineer-marketing/SKILL.md`. Avoid duplicate installations or overwriting local edits.

Use these files with Claude Code versions that support single-backslash escaping. Other hosts may display the added slash. The original source tree, web packages and other distribution targets retain the upstream text. Installing the unchanged source skills directly will skip this transformation. The packaging tool does not install skills, call a model or run any bundled script. Individual upstream skills can refer to third-party services and may require separate setup.

## Check one file locally

Download [package_skills.py](https://github.com/abdallah-mosulhy/marketingskills-literals/releases/download/literals-v1.0.0/package_skills.py) or use the copy in `scripts/` in this fork. With Python 3.10+ run the following from the repository root.

```sh
python -I scripts/package_skills.py --inspect-literals skills/reverse-engineer-marketing/SKILL.md --arity 6
```

The report lists line and column, token, preceding backslash count and which argument could reach it. Arity means the number of arguments after splitting, so 6 includes positions 0 through 5. No real argument values are needed. Columns count Unicode code points, starting at one.

Run with `--arity 1` and compare. The first argument can replace the free price. The two caps are out of range. At arity 6 all three positions are in range. Inspecting the packaged copy should label all three as escaped.

## Build the ZIPs from a checkout

```sh
python -I scripts/package_skills.py --target claude-code --skill reverse-engineer-marketing --output dist/example
python -I scripts/package_skills.py --target claude-code --output dist/all
python -B -m unittest discover -s tests -p "test_*packaging.py"
```

Use a new output directory. Packaging reads committed files at HEAD unless `--ref` selects another commit. The policy is read from that revision too. Supply an explicit `--literal-map` when rebuilding an older source revision without the policy. For the first release the skills come from `47035bbd89c1b472dc54c011189d234d68e9c234`. To reproduce the same selection in a checkout containing that commit, run

```sh
python -I scripts/package_skills.py --target claude-code --ref 47035bbd89c1b472dc54c011189d234d68e9c234 --literal-map scripts/claude-code-literals.json --output dist/replay
```

The manifest records the source commit, policy digest, each numeric decision, original and packaged file digests, and individual archive digests. The release includes all 53 skills. Of these, 22 contain 123 reviewed numeric dollar signs across 70 lines. The other 31 skill bodies are unchanged. These are source counts, not measured failures in a live agent. No claim is made about model quality or the accuracy of the marketing content.

## Review new occurrences

The inspector emits a `draft` object with a file digest and one undecided entry per active position. Review the actual source in context. Copy the skill's entry into your policy and change each `review` to either `literal` or `argument`. Preserve intentional positional placeholders. Commit the source and policy together or pass an explicit local policy for the committed revision.

- A digest covers the whole file with LF line endings. A change of wording or position requires review again. A single preceding backslash already protects a token. Multiple preceding backslashes require manual source correction if the token should be literal.
- The inspector considers every ASCII dollar-plus-digit sequence in the body, including examples, code fences and numeric prefixes of amounts. It ignores frontmatter and leaves named placeholders and `$ARGUMENTS[N]` unchanged. It never runs dynamic content. It approximates numeric substitution and cannot reproduce a particular installed runtime.
- The input needs the pack's single-line `name` and `description` fields. Limits are 4 MB of UTF-8 per skill, 10,000 numeric tokens, 32 digits per token and arity up to one million. LF and CRLF are supported.
- Missing reviews, stale source digests, extra decisions, duplicate policy keys and undecided positions stop the build before new files are written. Existing outputs in a reused folder are never removed.

The new tests cover individual choices, Unicode and CRLF offsets, changed context at identical offsets, invalid policies, deterministic ZIP contents, source parity and all reviewed skills. The fork preserves the upstream skill versions because the source skills are unchanged. Its releases have their own `literals-v*` tags.
