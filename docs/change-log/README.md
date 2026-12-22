# Change log

Every non-trivial change (a bug fixed, a behaviour changed, a decision taken) gets a short entry at the top of `docs/change-log/<YYYY-MM>.md`, newest first, written once the change is done and verified.

Entry format, one bullet:

```
- **YYYY-MM-DD, <one-line what>.** <Why it was wrong, or why this way.> Files: `path/one.py`. Trap: <if there is one>
```

Search history before changing code: `grep -rn "<symbol>" docs/change-log/`
