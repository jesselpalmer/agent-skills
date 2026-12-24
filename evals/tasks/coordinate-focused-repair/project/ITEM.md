# Connect `wait`

People can't set how long a reminder waits, because `settings.py` doesn't know `wait` yet. The old program's parser is
already here, in `legacy_durations.py`. Connect it, so that `wait` works as README.md describes.
