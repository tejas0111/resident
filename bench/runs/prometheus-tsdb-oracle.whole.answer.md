**Answering from the attached working set only. Tool use was disallowed, so I could not re-open the files.** One important caveat up front: the working set arrived as plain text with no line numbers. I counted lines exactly for `tsdb/wlog/checkpoint.go` (my count ends at its known 581 lines), so those citations are exact; every other line range below is an inference from the text's structure and is deliberately wide. Quotes are verbatim.

## 1. Hop trace: scrape appender → WAL write

1. The scrape loop hands the scrape to the reporting/appending path:
   - `scrape/scrape.go:2130-2280`: `last = sl.scrapeAndReport(last, scrapeTime, errc)`

2. The HTTP body is read into a recycled buffer before any appender is taken:
   - `scrape/scrape.go:2130-2380`: `contentType, scrapeErr = sl.scraper.readResponse(scrapeCtx, resp, buf)`
   - `scrape/scrape.go:2130-2380`: `// Acquire the storage appender only after the HTTP scrape and body read finish`

3. The appender is obtained from the configured `storage.Appendable`:
   - `scrape/scrape.go:2100-2260`: `return &scrapeLoopAppender{scrapeLoop: sl, Appender: sl.appendable.Appender(sl.appenderCtx)}`
   (The `AppenderV2` branch returns a `scrapeLoopAppenderV2`, whose type definition is not in this working set.)

4. Inside the append adapter, the raw appender is wrapped with time/sample/bucket/schema limit decorators:
   - `scrape/scrape.go:800-920`: `app := appenderWithLimits(sl.Appender, sl.sampleLimit, sl.bucketLimit, sl.maxSchema)`

5. The parser loop appends each parsed sample (or histogram) by series:
   - `scrape/scrape.go:2420-2820`: `ref, err = app.Append(ref, lset, t, val)`

6. The appendable in this deployment is the TSDB, whose appender wraps the Head appender:
   - `tsdb/db.go:1330-1400`: `return dbAppender{db: db, Appender: db.head.Appender(ctx)}`

7. `Head.Appender` returns either the lazy init appender (first append initializes head time) or the normal head appender:
   - `tsdb/head_append.go:195-235`: `return h.appender()`

8. The head appender is constructed with the current appendable min time and OOO window:
   - `tsdb/head_append.go:225-265`: `minValidTime := h.appendableMinValidTime()`

9. `headAppender.Append` resolves/creates the series, validates the sample (in-order vs OOO), takes a pending-commit reservation, records that the series record may be needed, and buffers the sample in memory. Nothing is on disk yet:
   - `tsdb/head_append.go:530-650`: `isOOO, delta, err := s.appendable(t, v, a.headMaxt, a.minValidTime, a.oooTimeWindow, a.head)`
   - `tsdb/head_append.go:530-650`: `b.floats = append(b.floats, record.RefSample{`

10. The scrape loop (or its defer) calls `Commit` on the same appender:
    - `scrape/scrape.go:2130-2380`: `err = app.Commit()`

11. Head commit writes the WAL **before** mutating chunks:
    - `tsdb/head_append.go:2200-2340`: `if err := a.log(); err != nil {`

12. `log()` encodes each batch into WAL record bytes:
    - `tsdb/head_append.go:1460-1560`: `rec = enc.Samples(b.floats, buf)`

13. If series records are still needed, they are written in the same WAL call, before the sample record:
    - `tsdb/head_append.go:1400-1480`: `err := h.wal.Log(buf[len(rec):], rec)`

14. The WAL entry point:
    - `tsdb/wlog/wlog.go:690-730`: `func (w *WL) Log(recs ...[]byte) error {`

15. The record is copied into the 32 KiB page buffer:
    - `tsdb/wlog/wlog.go:720-810`: `copy(buf[recordHeaderSize:], part)`

16. Pages are flushed to the segment file handle:
    - `tsdb/wlog/wlog.go:610-670`: `n, err := w.segment.Write(p.buf[p.flushed:p.alloc])`

17. fsync is **not** done per record; it happens on segment rollover and close:
    - `tsdb/wlog/wlog.go:830-860`: `err := f.Sync()`
    - `tsdb/wlog/wlog.go:550-620`: `w.logger.Error("sync previous segment", "err", err)`

18. Only after the WAL write succeeds does the appender apply samples to in-memory head chunks:
    - `tsdb/head_append.go:1700-1890`: `ok, chunkCreated = series.append(s.ST, s.T, s.V, a.appendID, acc.appendChunkOpts)`

19. Completed head chunks are later memory-mapped to `chunks_head`, and the Head is compacted into blocks:
    - `tsdb/db.go:1350-1460`: `db.head.mmapHeadChunks()`
    - `tsdb/db.go:1950-2030`: `uids, err := db.compactor.Write(db.dir, head, head.MinTime(), head.BlockMaxTime(), nil)`

So the durability boundary is the WAL page write, not the append and not the head-chunk write; and even the WAL write is only fsynced at segment rotation/close.

## 2. Head compaction and checkpointing

**When the head compacts.** The head is compactable once its time span exceeds 1.5 chunk ranges:

- `tsdb/head.go:2440-2520`: `return h.MaxTime()-h.MinTime() > h.chunkRange.Load()/2*3`

`DB.Compact` writes the head range as a block, reloads blocks, truncates head memory, then truncates the WAL:

- `tsdb/db.go:1600-1750`: `if err := db.head.truncateWAL(lastBlockMaxt); err != nil {`
- `tsdb/db.go:1950-2030`: `uids, err := db.compactor.Write(db.dir, head, head.MinTime(), head.BlockMaxTime(), nil)`
- `tsdb/head.go:1360-1430`: `return h.truncateSeriesAndChunkDiskMapper("truncateMemory")`

**When a checkpoint is written.** `truncateWAL` is a no-op if there is no WAL or the truncation time did not advance. It starts a new segment, refuses to checkpoint the newest segment, and checkpoints only the older two thirds:

- `tsdb/head.go:1820-1930`: `if h.wal == nil || mint <= h.lastWALTruncationTime.Load() {`
- `tsdb/head.go:1820-1930`: `if _, err := h.wal.NextSegment(); err != nil {`
- `tsdb/head.go:1820-1930`: `last = first + (last-first)*2/3`

The checkpoint is created by `wlog.Checkpoint` over segments `[first,last]`, with the series-retention predicate and the truncation mint:

- `tsdb/head.go:1820-1930`: `if _, err = wlog.Checkpoint(h.logger, h.wal, first, last, h.keepSeriesInWALCheckpointFn(mint), mint, h.opts.EnableSTStorage.Load()); err != nil {`

**What a checkpoint contains.** It starts with the persisted minimum valid time (the max of this truncation's mint and the previous checkpoint's value):

- `tsdb/wlog/checkpoint.go:234`: `if err := cp.Log(minValidTimeEnc.MinValidTime(persistedMinValidTime, nil)); err != nil {`

It then includes earlier checkpoints plus the requested segments:

- `tsdb/wlog/checkpoint.go:180`: `sgmRange = append(sgmRange, SegmentRange{Dir: dir, Last: math.MaxInt32})`

and filters records:
- series kept only if the predicate holds: `tsdb/wlog/checkpoint.go:274`: `if keep(s.Ref) {`
- samples/histograms/exemplars at or above mint: `tsdb/wlog/checkpoint.go:292`: `if s.T >= mint {`
- tombstones only for kept series and with an interval at/after mint: `tsdb/wlog/checkpoint.go:405`: `if iv.Maxt >= mint {`
- only the latest metadata per series ref: `tsdb/wlog/checkpoint.go:446`: `latestMetadataMap[m.Ref] = m`
- the previous checkpoint's own MinValidTime record is dropped because its value was already folded in: `tsdb/wlog/checkpoint.go:451`: `case record.MinValidTime:`
- unknown record types are skipped: `tsdb/wlog/checkpoint.go:457-458`: `// Unknown record type, probably from a future Prometheus version.`

The series predicate keeps live series, WBL-pinned refs, and refs whose WAL expiry is at/after mint:

- `tsdb/head.go:1790-1850`: `if h.series.getByID(id) != nil {`
- `tsdb/head.go:1790-1850`: `if h.isWBLPinnedSeriesRef(id) {`
- `tsdb/head.go:1790-1850`: `return ok && keepUntil >= mint`

The checkpoint is written to a `.tmp` directory, synced, then atomically renamed:

- `tsdb/wlog/checkpoint.go:531`: `if err := fileutil.Replace(cpdirtmp, cpdir); err != nil {`

**Which WAL segments become replayable.** After the checkpoint is durable, segments before `last+1` are truncated, so `checkpoint.N` (N = `last`) plus segments `>= N+1` are what replay reads. Old checkpoints are deleted:

- `tsdb/head.go:1820-1930`: `if err := h.wal.Truncate(last + 1); err != nil {`
- `tsdb/head.go:1820-1930`: `if err := wlog.DeleteCheckpoints(h.wal.Dir(), last); err != nil {`

On restart, replay re-reads the checkpoint first and then starts one segment after it:

- `tsdb/head.go:880-1080`: `dir, startFrom, err := wlog.LastCheckpoint(h.wal.Dir())`
- `tsdb/head.go:880-1080`: `startFrom++`

Even if WAL truncation failed after a successful checkpoint, old segments are not replayed, because replay starts at the checkpoint index + 1.

## 3. Restart: what is replayed, what is dropped, where duplicates can happen

**Replay order.** `DB.open` first computes `minValidTime`, then `Head.Init` loads an optional chunk snapshot, mmapped chunks, the checkpoint, WAL segments, and finally the WBL:

- `tsdb/db.go:1150-1260`: `if initErr := db.head.Init(minValidTime); initErr != nil {`
- `tsdb/head.go:880-1080`: `if err := h.loadWAL(wlog.NewReader(sr), syms, multiRef, mmappedChunks, oooMmappedChunks, lastMmapRef); err != nil {`
- `tsdb/head.go:880-1080`: `for i := startFrom; i <= endAt; i++ {`

`minValidTime` is the max of the last in-order block's max time and the mint persisted in the newest checkpoint:

- `tsdb/db.go:1150-1260`: `db.logger.Warn("Failed to read persisted min valid time, falling back to the value computed from blocks", "err", err)`

**Replayed.** WAL samples with timestamp at/above `minValidTime`, for known series, and newer than the series' mmapped chunks; OOO samples from the WBL:

- `tsdb/head_wal.go:80-510`: `sam.Ref = r` (duplicate series refs are remapped to the head's series)
- `tsdb/head_wal.go:800-950`: `if s.T <= ms.mmMaxTime {` (followed by `continue`)
- `tsdb/head_wal.go:1150-1450`: `// We don't check for minValidTime for ooo samples.`

**Dropped.**
- WAL samples before `minValidTime`: `tsdb/head_wal.go:80-510`: `continue // Before minValidTime: discard.`
- Samples for unknown series refs: `tsdb/head_wal.go:80-510`: `unknownSampleRefs++`
- Samples already covered by mmapped chunks: `tsdb/head_wal.go:800-950`: `if s.T <= ms.mmMaxTime {`
- Fully tombstoned series are unlinked and deleted: `tsdb/head_wal.go:80-510`: `if len(s.Intervals) == 1 && s.Intervals[0].Mint == math.MinInt64 && s.Intervals[0].Maxt == math.MaxInt64 {`
- Anything older than the checkpoint mint, dead series, aged-out tombstones, and non-latest metadata never even enters replay because the checkpoint already dropped it (see section 2).
- On corruption, the tail is discarded by repair: `tsdb/db.go:1150-1260`: `if err := wal.Repair(initErr); err != nil {`
- Unknown refs are warned about and counted: `tsdb/head_wal.go:80-510`: `h.logger.Warn("Unknown series references",`

**Where the same sample can be appended twice.**
- Exact duplicates (same timestamp, same value) are explicitly accepted by the appendability check, so they reach the WAL; at commit the chunk append returns false and the in-memory copy is dropped: `tsdb/head_append.go:1700-1890`: `// The sample is an exact duplicate, and should be silently dropped.` The WAL therefore can contain duplicate records, though replay's ordering checks (`c.maxTime >= t`) normally reject the second copy.
- OOO duplicate detection only covers the live OOO head chunk, not already-mmapped OOO chunks: `tsdb/head_append.go:1700-1890`: `// NOTE: We can only detect updates if they clash with a sample in the OOOHeadChunk,`
- WBL replay can re-insert a sample that is already in an mmapped OOO chunk when chunk sizing changed: `tsdb/head_wal.go:1150-1450`: `// In case some samples slipped through and went into m-map chunks because of changed`
- Duplicate series records during replay are collapsed through `multiRef`, and mmapped chunks are merged with disk-ref/range deduplication: `tsdb/head_wal.go:80-510`: `// Deduplicate disk references. For different in-order chunks with`
- OOO samples are present in both the WAL and the WBL (the WAL path is not skipped for OOO samples: `tsdb/head_append.go:530-650`: `// TODO(codesome): If we definitely know at this point that the sample is ooo, then optimise`). On replay the WAL path rejects old timestamps while the WBL path inserts them, so the two logs carry the same sample but normally only one accepts it.

## 4. Errors swallowed, retried, or turned into metrics

**Scrape layer (`scrape/scrape.go`)**
- OOO, duplicate, and out-of-bounds appends become counters, not scrape failures: `scrape/scrape.go:2880-3010`: `case errors.Is(err, storage.ErrOutOfOrderSample):`
- Exemplar, metadata, and start-timestamp errors are only logged: `scrape/scrape.go:2420-2820`: `sl.l.Debug("Error while adding exemplar in AddExemplar", "exemplar", fmt.Sprintf("%+v", e), "err", exemplarErr)`
- Rollback errors are discarded: `scrape/scrape.go:2420-2820`: `_ = app.Rollback()`
- Commit errors are logged but do not reach the caller's return value: `scrape/scrape.go:2130-2380`: `sl.l.Error("Scrape commit failed", "err", err)`
- Report-append errors are warnings: `scrape/scrape.go:2130-2380`: `sl.l.Warn("Appending scrape report failed", "err", err)`
- Stale-marker OOO/duplicate errors are treated as success: `scrape/scrape.go:2420-2820`: `// Do not count these in logging, as this is expected if a target`

**DB layer (`tsdb/db.go`)**
- WAL corruption is repaired (tail discarded) rather than fatal if repair succeeds: `tsdb/db.go:1150-1260`: `db.logger.Warn("Encountered WAL read error, attempting repair", "err", initErr)`
- Compaction failures are retried with exponential backoff: `tsdb/db.go:1350-1460`: `backoff = exponential(backoff, 1*time.Second, 1*time.Minute)`
- Compaction wakeups are best-effort and dropped when the channel is full: `tsdb/db.go:1450-1540`: `case a.db.compactc <- struct{}{}:` (with a `default` branch).
- Block reload failures become a metric, not a returned error from the run loop: `tsdb/db.go:2200-2350`: `db.metrics.reloadsFailed.Inc()`

**Head layer (`tsdb/head.go`, `tsdb/head_append.go`)**
- Checkpoint creation failure is counted and returned; WAL truncation and checkpoint deletion failures are only logged: `tsdb/head.go:1820-1930`: `h.logger.Error("truncating segments failed", "err", err)`
- Head truncation failures are counted: `tsdb/head.go:1360-1430`: `h.metrics.headTruncateFail.Inc()`
- A WAL write failure aborts the commit and is returned: `tsdb/head_append.go:2200-2340`: `return fmt.Errorf("write to WAL: %w", err)`
- A WBL write failure after the in-memory commit is only logged, so OOO data is not durable: `tsdb/head_append.go:2200-2340`: `h.logger.Error("Failed to log out of order samples into the WAL", "err", err)`
- Commit-time rejected samples become counters and are dropped: `tsdb/head_append.go:2200-2340`: `h.metrics.duplicateSamples.WithLabelValues(sampleMetricTypeFloat).Add(float64(acc.floatDuplicatesDropped))`
- Chunk write errors panic (only a closed disk mapper is ignored): `tsdb/head_append.go:2380-2420`: `panic(err)`
- Reservation accounting errors become a metric plus an error log: `tsdb/head_append.go:2200-2340`: `a.head.metrics.pendingCommitUnderflow.Inc()`

**WAL layer (`tsdb/wlog/wlog.go`)**
- Failed writes are counted and returned: `tsdb/wlog/wlog.go:690-730`: `w.metrics.writesFailed.Inc()`
- fsync/close errors on segment rollover are only logged: `tsdb/wlog/wlog.go:550-620`: `w.logger.Error("sync previous segment", "err", err)`
- Close fsync errors are logged: `tsdb/wlog/wlog.go:830-900`: `if err = w.fsync(w.segment); err != nil {`
- Page writes go to the OS page cache; the design tolerates torn records via CRC and repairs by truncation.

**Checkpoint layer (`tsdb/wlog/checkpoint.go`)**
- Decode and flush errors are hard failures (returned), because a corrupted checkpoint cannot be repaired safely: `tsdb/wlog/checkpoint.go:472-476`: `if r.Err() != nil {`
- Unknown records are skipped: `tsdb/wlog/checkpoint.go:457-458`: `// Unknown record type, probably from a future Prometheus version.`

**Replay layer (`tsdb/head_wal.go`)**
- Unknown refs are dropped with a warning and metrics: `tsdb/head_wal.go:80-510`: `counterAddNonZero(h.metrics.walReplayUnknownRefsTotal, float64(unknownSampleRefs.Load()), "samples")`
- Old samples and samples covered by mmapped chunks are dropped silently: `tsdb/head_wal.go:80-510`: `continue // Before minValidTime: discard.`
- Exemplar replay errors: out-of-order is warned, other errors are effectively ignored: `tsdb/head_wal.go:80-510`: `h.logger.Warn("Unexpected error when replaying WAL on exemplar record", "err", err)`

**Durability meaning.** A scrape append is not durable: it is only validated and buffered. A commit writes the WAL record to the OS page cache (fsync only on segment rotation/close), then applies to memory. A process crash loses memory but keeps WAL pages; a machine crash can lose the unsynced tail. WAL tail corruption is repaired by discarding data after the corruption point. OOO data has an extra weak point: its WBL write failure is logged and ignored, so it can exist in memory and be lost on crash. Scrape-level sample rejections and exact-duplicate drops are intentionally non-fatal, which is why they surface as metrics rather than errors.

## Could not read / could not find

- `scrapeLoopAppenderV2` is referenced by `scrape/scrape.go:2100-2260` (`sl.appendableV2.AppenderV2`), but its type definition is not in this working set; I could not trace the V2 path.
- The `chunks.ChunkDiskMapper`, `record`, and `chunkenc` implementations are outside the working set, so the mmap-to-disk step and WAL record encoding are only cited where the working-set files call them.
- Exact line numbers for all files except `tsdb/wlog/checkpoint.go` could not be verified without line-numbered sources; all such ranges above are marked as inferences.

## Inferences

- All line ranges outside `tsdb/wlog/checkpoint.go` are inferred from the provided text's structure, not verified against a line-numbered file.
- The claim that WAL segments below a checkpoint are not replayed even if truncation failed follows from the `startFrom++` after `LastCheckpoint`; I did not find a counterexample in the working set.

## Patch plan

No patch plan: this mission asks for analysis of existing behavior, not a change.