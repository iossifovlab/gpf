## web_ui npm dependencies

- An `overrides` entry in `web_ui/package.json` can hold a
  transitive package below its patched version. Grep
  `overrides` for the flagged package first, and raise the
  override rather than delete it.
- The `@angular/*` framework packages peer-pin each other to
  one exact version, so they move as a unit. When
  `npm install --package-lock-only` fails with ERESOLVE on the
  old locked nodes, delete the `node_modules/@angular/*` and
  `node_modules/@angular-devkit/*` entries (nested ones too)
  from `package-lock.json` and run it again; do not use
  `--force` or `--legacy-peer-deps`. Target the newest patch
  of the minor line: optional peers resolve to it, so an
  older patch fails with ERESOLVE. `@angular/cdk` and
  `@angular/material` have their own release line.
- Dependabot locks with npm 11.5 or later, which leaves an
  unmet optional peer out of the lock. The npm of the Node
  image in `web_ui/Dockerfile` (`ARG NODE_VERSION`) can be
  older and then rejects the lock at `npm ci` with
  `Missing: <pkg> from lock file`. Check a lock with that npm,
  for example `npx -y npm@<ci version> ci --dry-run
  --ignore-scripts` in a copy of `web_ui/package.json` and
  `web_ui/package-lock.json`, and relock with it.
- An exact pin in `overrides` makes `npm update <pkg>` a
  no-op: npm says "up to date" and the lock does not move. Raise
  the pin, then run `npm install --package-lock-only
  --include=optional`. `npm update` also skips an optional
  transitive package, for example `mermaid` under `ngx-markdown`,
  unless you pass `--include=optional`.
- Never move every consumer to `brace-expansion` 5.x with one
  override. Either override `minimatch` and `brace-expansion` as
  a matched pair (`web_e2e`), or split the `brace-expansion`
  selector by major, so each consumer keeps a compatible version
  (`web_ui`). `brace-expansion` 5.x exports an
  object, not a function, so minimatch 3.x to 9.x fail only on a
  brace pattern (`expand is not a function`). Pairs: minimatch
  3.x with `brace-expansion` ^1 or ^2, 5.x and 9.x with ^2,
  10.2.6 or later with ^5. `web_ui` has minimatch 10 at the top
  level, but cannot override `minimatch` to 10 for every consumer.
  eslint 9 keeps a nested minimatch 3.x, because it imports a
  default export that minimatch 9 and later do not have. So
  `web_ui` keeps the split overrides
  `brace-expansion@<5` and `brace-expansion@>=5`, and `web_e2e`
  (eslint 8) can use 5.x everywhere. Smoke-test a brace pattern
  such as `{a,b}.spec.ts`, not only a plain glob.
- Prefer an open selector such as `pkg@<5` to an exact one such
  as `pkg@^1.1.7`. An exact selector stops matching when a parent
  raises its range, and the old version comes back with no
  warning.
- `ng lint` does not type-check the templates. `ng build` does
  (`strictTemplates: true`), so a change to the type of an
  `@Input()` needs `npx ng build`. Jest and `tsc --noEmit` miss
  template errors too.
- `npm view <pkg> version` gives the latest release, not the
  patch on your major: read `first_patched_version` from the
  alert. `web_ui/package-lock.json`,
  `web_e2e/package-lock.json` and `uv.lock` get alerts
  separately.

