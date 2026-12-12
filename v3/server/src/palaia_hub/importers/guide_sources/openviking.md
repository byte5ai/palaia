## OpenViking

With the `ov` CLI pointed at the OpenViking server (for Hermes, the one its
OpenViking provider uses), the user exports each user's memories as one
package:

```bash
ov export viking://user/alice/memories ./alice-memories.ovpack
```

The `.ovpack` is a zip. On the shell, import the file as it is; in the
dashboard, upload it renamed to `.zip`; with the import tools, unzip it and
send every file under its path inside the zip (one top folder, with
`_ovpack/manifest.json`), all in the same call.
