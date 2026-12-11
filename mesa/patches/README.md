# Mesa patch queue

Every patch here is applied by `make -C mesa check` and by the `PKGBUILD`
`prepare()` step, in the order listed in `series`, with `-p1 --fuzz=0`.

Rules:

- One logical change per patch.
- Paths must be `a/...` and `b/...` (the default from `git format-patch` or
  `git diff --no-prefix` adjusted to `-p1`).
- Naming: `NNNN-subsystem-short-description.patch`, four digits, no gaps
  required between releases but unique.
- Do not patch generated files.
- Keep patches upstreamable; Mesa review happens on GitLab.
- Add the file name to `series`; comments and blank lines are ignored.
- `make -C mesa check` must pass before committing.

Dropping a patch: remove it from `series` and delete the file.
Refreshing for a new Mesa release: `make -C mesa src-prep`, edit the tree,
regenerate the diff, and verify with `make -C mesa check`.
