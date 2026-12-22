# Performance and footprint

Measured in December 2026 on an Apple silicon Mac with 4,225 films and 1,979 series.

| | Before | After |
| --- | --- | --- |
| Memory, app (without the database) | about 900 MB in 3 processes | 130 to 170 MB in 1 process |
| Pages served by | Node in development mode, 619 MB | the backend, from 1.3 MB of files |
| Recommendations | 9 to 16 ms, 16 to 19 KB | 5 to 6 ms, 5 to 6 KB |
| Film page data | 15 ms, 7.8 KB | 11 ms, 2.5 KB |
| Search, first results | 796 ms | 3 ms from the catalogue |
| Search, extra results from TMDB | same 796 ms | about 220 ms, shown when they arrive |
| Loading the catalogue at startup | 0.6 s | 0.2 s |
| Titles table | 47 MB | 40 MB |

The rankings were unchanged by this work: six different queries of 30 titles gave identical results before and
after. The later move to audience data did change them, at a cost of about 1 ms a request.

## What was done

1. **No Node server.** The pages hold no server logic, so they are built once to plain files (`output: 'export'`)
   and served by the backend. One process, one address, and no cross-origin requests.
2. **The language model runs only when needed.** Titles are embedded when added, in a helper process that then
   exits. Unloading the model inside the server was tried first and freed nothing: 310 MB before and after.
   The vectors for moods and tastes never change, so they are kept on disk.
3. **One copy of the catalogue.** Films, series and everything together are slices of one matrix. It is read from
   Postgres in binary instead of text.
4. **Work done once.** How well each title fits a mood is computed on first use, not on every request.
5. **Lists read only what they show.** Cast, keywords and streaming offers are loaded on the title page alone.
6. **Two-step search.** Catalogue results appear at once. TMDB is asked separately, for films and series at the
   same time, over a connection that stays open.
7. **Smaller answers.** Responses are compressed, and built files are cached by the browser for good.
8. **A smaller Postgres.** Settings suit one person instead of a server (`backend/scripts/db.sh`).
9. **Nothing runs when unused.** Started with `movietime`, the app and its database quit half an hour after the last
   tab is closed. Open pages check in once a minute. Starting again takes about a second.
10. **Only the needed fonts.** Letters for other alphabets are downloaded when a title needs them, not on every visit.
    The first page is about 250 KB in all, without posters.

## Not worth doing yet

- **Replacing the embedding library** would save about 30 MB of disk and no memory while running.
- **A vector index in Postgres.** Comparing a few thousand titles directly takes milliseconds. Reconsider at
  around 100,000.
- **Lower-precision vectors** would save about 5 MB, with a small risk to ranking.

## Measuring again

Use `./start.sh`, not `./dev.sh`: development mode needs several times the memory.

```bash
ps -axo rss=,command= | grep 'uvicorn app.main' | awk '{print int($1/1024) " MB"}'
curl -s -o /dev/null -w '%{time_total}s\n' 'localhost:3000/api/recommendations?mood=dark'
```
