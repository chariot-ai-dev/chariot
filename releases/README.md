# releases

One note per release. Pins and manifest come from `scripts/release.py`:

```sh
scripts/release.py pin chariot-motion=<40 digits> chariot-vehicle=<40 digits>    # any sources of the lock
scripts/release.py manifest --result WORKDIR/results/vehicle-sitl.json           # prints JSON; attach it to the release
```

`pin` also writes the commit into the notes' tables; the other columns are yours to correct. The manifest refuses a test result
of other commits than the locked ones. It is not tracked: it names the commit it describes.
