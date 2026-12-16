# build-ci

Build jobs for [TyControls](https://github.com/TyControls/TyControls). The library's own
repository carries no workflows; they live here.

## Example archives

`.github/workflows/examples.yml` builds the examples and the theme builder of a TyControls
branch, tag or commit for the platforms the release machine cannot build, starts every program
once from the unpacked archive, and uploads one archive per platform as a workflow artifact.
It publishes nothing: the archives are attached to a release by hand.

Run it from the Actions tab (*Example archives* → *Run workflow*) or with

    gh workflow run examples.yml -R TyControls/build-ci -f ref=v4.0.0-alpha1

| input | meaning |
|---|---|
| `ref` | what to build from TyControls/TyControls (default `main`) |
| `only` | a few examples instead of all, comma-separated: `demo,richedit` |
| `targets` | `linux`, `macos` or `all` |

`scripts/` holds what the jobs run. `build-examples.py` and `pack-examples.py` take the
TyControls checkout with `--tree`.
