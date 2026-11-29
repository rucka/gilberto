---
---

`connector-media`: `utility-youtube-read` accepts a channel URL (`/@handle`, `/channel/<id>`, `/c/<n>`, `/user/<n>`): lists the newest uploads (`--flat-playlist`), reads unseen ones (≤`--max`, default 3, 90 s budget), one failing video skipped. `gilberto-capability-fetch` searches `skills/` of plugins registered in `anatomy/plugins.md` (marketplace `installPath` or repo `plugins/<name>`) after `$GILBERTO_UTILITY_PATH`, before core, so a `type: youtube` source from `mechanic-forge-source` is fetched without manual env.
