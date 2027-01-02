# Files search ranking

The Files worker ranks each distinct filename and parent folder once so
the window can sort by either column without another scan. At 4,096 or
more distinct labels in a column it loads `libmonet_find.so` from beside
`find.py`. Smaller columns, including the first 200 results, stay in
Python. Loading the library cost as much time as it saved around 2,000
names in the initial worker trials.

Python sorts the original spellings to break ties and applies its own
Unicode case folding and decimal digit conversion. Rust receives one
NUL-separated byte buffer for the column and writes a rank per label
into a separate array. It has no filesystem or UI responsibilities.
The existing Python implementation handles missing or incompatible
libraries. For a single folder with unique names, Files can use the
ranks directly and keep directories first with a stable pass.

## Building and testing

The Linux packager builds the shared library for the system Python
runtime and includes it in both the portable package and image input.
An unpackaged source checkout still runs with Python alone.

```sh
cargo test --locked -p monet-find
cargo build --locked --release -p monet-find
python3 tools/test.py tests.test_find_files
python3 tools/bench-files-search.py
```

By default the benchmark compares the same worker with and without
the library. To compare all changes against the original beta, use
the following commands from the repository root.

```sh
git show cd92f4c0:linux/share/monet/monet_files/find.py > target/beta-find.py
python3 tools/bench-files-search.py --baseline-worker target/beta-find.py --repeats 9
```

The benchmark creates temporary files, warms both paths, alternates
fresh isolated workers and checks every final row. Timing includes
process startup, scanning, ranking and output through process exit.
It excludes the verification step and Qt rendering. The samples
represent a warm local filesystem on a shared host. Cold drives,
network folders and installed desktop sessions need separate measurements.

## Beta comparison

The [paired trials](../../docs/benchmarks/0.9.9-6-files-search.json) used
numbered filenames in a single directory. All final rows matched.

| Files | Beta median | Updated median | Faster pairs |
| ---: | ---: | ---: | ---: |
| 4,096 | 83.73 ms | 69.89 ms | 9/9 |
| 10,000 | 151.46 ms | 124.15 ms | 8/9 |
| 60,000 | 1,308.13 ms | 864.39 ms | 9/9 |

With the same single-folder shortcut on both sides, adding the Rust
library reduced the 60,000-file median from 1,494 to 1,024 ms in a
separate seven-pair run. Small searches showed no consistent gain.
At 2,000 files the first nine pairs went from 58.52 to 62.79 ms.
In 31 repeat pairs the medians were 59.72 and 60.47 ms.
