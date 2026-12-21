# rang-core is now snelkat

This project continues as [snelkat](https://pypi.org/project/snelkat/). This last release of `rang-core` contains
only this notice.

Uninstall `rang-core` **first**, then install `snelkat`:

```
pip uninstall rang-core
pip install snelkat
```

The order matters: `rang-core` 0.6.0 and older and `snelkat` both install the `gemclean` command, so removing
`rang-core` afterwards deletes it. If that happened, run `pip install --force-reinstall --no-deps snelkat`.

| Before | Now |
| --- | --- |
| `pip install rang-core` | `pip install snelkat` |
| `import rang` | `import snel` |
| `rang-core run` | `snel run` |
| `gemclean` | `gemclean` (unchanged) |

The [changelog](https://github.com/gijzelaerr/snelkat/blob/main/CHANGELOG.md) lists what snelkat still reads from
earlier versions. To stay on the old version, pin `rang-core==0.6.0`.
