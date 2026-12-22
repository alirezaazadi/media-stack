# Indexers

`configure.py` adds these public indexers to Prowlarr from [prowlarr/indexers.json](../prowlarr/indexers.json). All of them are built into Prowlarr; nothing custom is installed. Prowlarr tests each one through the VPN before saving it, so an indexer that is down or blocked is skipped and listed in the output.

| Indexer | Prowlarr definition | Priority | Needs FlareSolverr | Good for |
| --- | --- | --- | --- | --- |
| EZTV | `eztv` | 15 | yes | TV episodes |
| 1337x | `1337x` | 20 | yes | TV and movies |
| The Pirate Bay | `thepiratebay` | 20 | no | TV and movies |
| YTS | `yts` | 20 | no | Movies (small encodes) |
| Knaben | `knaben` | 25 | no | Meta search over many sites |
| Uindex | `uindex` | 25 | yes | TV and movies |
| showRSS | `showrss` | 25 | no | TV episodes |
| LimeTorrents | `limetorrents` | 30 | no | TV and movies |

- **Priority:** a lower number is tried first. When two releases are equally good, Sonarr and Radarr prefer the indexer with the lower priority.
- **FlareSolverr:** "Needs FlareSolverr" means the indexer gets the `cloudflare` tag, so Prowlarr sends its requests through FlareSolverr.
- **Changing the list:** edit `prowlarr/indexers.json` before running `configure.py`, or add and remove indexers in Prowlarr's UI later. The `definition` value is the name Prowlarr uses; see Indexers, Add Indexer in Prowlarr for the full list.
- **Better quality:** private trackers give better releases and more seeds than public ones. Add your private tracker accounts in Prowlarr; they sync to Sonarr and Radarr like the rest.
- **Legal:** many public indexers link to copyrighted material. Use them only for content you are allowed to download where you live.
