# Sample lifecycle in Prometheus: scrape → WAL → checkpoint → replay

Line ranges below are best-effort positions in the attached snapshot (see the note at the end); the quoted text is verbatim from each file.

## 1. Hops from the scrape appender to the WAL write

1. **Scrape loop starts a scrape and obtains an appender.** The loop calls `scrapeAndReport`, which only takes a storage appender after the HTTP scrape and body read are done.
   - `scrape/scrape.go:2030-2180`: `app := sl.appender()`
   - `scrape/scrape.go:1900-2200`: `func (sl *scrapeLoop) appender() scrapeLoopAppendAdapter {`

2. **The appender adapter is chosen.** Since the TSDB implements `storage.AppendableV2`, the V2 adapter is used:
   - `scrape/scrape.go:1900-2200`: `return &scrapeLoopAppenderV2{scrapeLoop: sl, AppenderV2: sl.appendableV2.AppenderV2(sl.appenderCtx)}`

3. **The scrape loop parses the exposition and appends each sample through a chain of limit appenders.**
   - `scrape/scrape_append_v2.go:120-420`: `app := appenderV2WithLimits(sl.AppenderV2, sl.sampleLimit, sl.bucketLimit, sl.maxSchema)`
   - `scrape/scrape_append_v2.go:250-500`: `ref, err = app.Append(ref, lset, st, t, val, h, fh, appOpts)`
   - `scrape/scrape_append_v2.go:40-90`: `app = &timeLimitAppenderV2{` (then sample, bucket and schema limit wrappers)

4. **Fanout forwards the append to the primary storage first, then to secondaries (remote write).**
   - `storage/fanout.go:340-420`: `ref, err := f.primary.Append(ref, l, st, t, v, h, fh, opts)`
   - `storage/fanout.go:340-420`: `partialErr, serr = partialErr.Handle(serr)`

5. **The primary is the TSDB `DB`, which delegates to the head appender.**
   - `tsdb/db.go:1400-1700`: `func (db *DB) AppenderV2(ctx context.Context) storage.AppenderV2 {`
   - `tsdb/db.go:1400-1700`: `return dbAppenderV2{db: db, AppenderV2: db.head.AppenderV2(ctx)}`
   - `tsdb/db.go:1400-1700`: `func (a dbAppenderV2) Commit() error {`

6. **The head appender is created.**
   - `tsdb/head_append_v2.go:110-180`: `func (h *Head) AppenderV2(context.Context) storage.AppenderV2 {`
   - `tsdb/head_append_v2.go:110-180`: `return h.appenderV2()`
   - `tsdb/head_append_v2.go:110-180`: `return &headAppenderV2{`

7. **Each sample is validated, matched to a series, checked for order, and reserved in a batch.**
   - `tsdb/head_append_v2.go:180-330`: `s.markPendingCommit()`
   - `tsdb/head_append_v2.go:180-330`: `a.trackSeriesRecord(s)`
   - `tsdb/head_append_v2.go:330-430`: `b.floats = append(b.floats, record.RefSample{Ref: s.ref, ST: a.zeroOrST(st), T: t, V: v})`

8. **Commit writes the WAL records.** Series records that are still needed are written before the data record that references them, then the sample/histogram/exemplar records follow.
   - `tsdb/head_append.go:1400-1650`: `if err := a.log(); err != nil {`
   - `tsdb/head_append.go:1200-1400`: `enc := record.Encoder{EnableSTStorage: a.storeST}`
   - `tsdb/head_append.go:1200-1400`: `if err := log(rec); err != nil {`

9. **`wlog.WL.Log` writes the record into a page buffer and flushes it to the active segment.**
   - `tsdb/wlog/wlog.go:560-800`: `func (w *WL) Log(recs ...[]byte) error {`
   - `tsdb/wlog/wlog.go:560-800`: `if err := w.log(r, i == len(recs)-1); err != nil {`
   - `tsdb/wlog/wlog.go:460-580`: `n, err := w.segment.Write(p.buf[p.flushed:p.alloc])`

10. **Only after the WAL write does Commit append the samples to the in-memory head chunks** (and log out-of-order samples to the WBL).
    - `tsdb/head_append.go:1400-1650`: `a.commitFloats(b, acc)`
    - `tsdb/head_append.go:1400-1650`: `h.logger.Error("Failed to log out of order samples into the WAL", "err", err)`

11. **A crash boundary:** the WAL segment is fsynced when the next segment is created and at `Close`, not on every record.
    - `tsdb/wlog/wlog.go:400-500`: `if err := w.fsync(prev); err != nil {`
    - `tsdb/wlog/wlog.go:400-500`: `w.logger.Error("sync previous segment", "err", err)`
    - `tsdb/wlog/wlog.go:800-900`: `if err = w.fsync(w.segment); err != nil {`

## 2. Head compaction and checkpointing

**When head compaction runs:** the head is compactable once it spans more than 1.5 × the chunk range. `DB.Compact` then loops while compactable, builds a `RangeHead` for one block range, waits for overlapping appenders, and writes a block.
- `tsdb/head.go:2900-3000`: `return h.MaxTime()-h.MinTime() > h.chunkRange.Load()/2*3`
- `tsdb/db.go:1900-2350`: `func (db *DB) Compact(ctx context.Context) (returnErr error) {`
- `tsdb/db.go:1900-2350`: `rh := NewRangeHeadWithIsolationDisabled(db.head, mint, maxt-1)`
- `tsdb/db.go:1900-2350`: `if err := db.compactHead(rh); err != nil {`

**Writing the block and truncating memory:** the compactor writes the head range as a block, reloads blocks, then truncates the head below the block's max time.
- `tsdb/db.go:2200-2300`: `uids, err := db.compactor.Write(db.dir, head, head.MinTime(), head.BlockMaxTime(), nil)`
- `tsdb/db.go:2200-2300`: `if err = db.head.truncateMemory(head.BlockMaxTime()); err != nil {`
- `tsdb/head.go:1650-1850`: `h.minTime.Store(mint)`
- `tsdb/head.go:1650-1850`: `h.minValidTime.Store(mint)`

**Checkpoint creation:** `truncateWAL` cuts a new segment, picks the lower two thirds of the remaining segments, and writes a checkpoint that replaces them.
- `tsdb/head.go:2250-2400`: `if _, err := h.wal.NextSegment(); err != nil {`
- `tsdb/head.go:2250-2400`: `last = first + (last-first)*2/3`
- `tsdb/head.go:2250-2400`: `if _, err = wlog.Checkpoint(h.logger, h.wal, first, last, h.keepSeriesInWALCheckpointFn(mint), mint, h.opts.EnableSTStorage.Load()); err != nil {`
- `tsdb/head.go:2250-2400`: `if err := h.wal.Truncate(last + 1); err != nil {`

**What the checkpoint contains:** it is a compacted WAL. It begins with the highest min-valid-time ever persisted, followed by retained series records, tombstones, exemplars, samples/histograms at or above `mint`, and the latest metadata per series.
- `tsdb/wlog/checkpoint.go:130-470`: `func Checkpoint(logger *slog.Logger, w *WL, from, to int, keep func(id chunks.HeadSeriesRef) bool, mint int64, enableSTStorage bool) (*CheckpointStats, error) {`
- `tsdb/wlog/checkpoint.go:130-470`: `if err := cp.Log(minValidTimeEnc.MinValidTime(persistedMinValidTime, nil)); err != nil {`
- `tsdb/wlog/checkpoint.go:260-420`: `if s.T >= mint {`
- `tsdb/wlog/checkpoint.go:260-420`: `if e.T >= mint {`
- `tsdb/wlog/checkpoint.go:260-420`: `if !keep(chunks.HeadSeriesRef(s.Ref)) {`
- `tsdb/wlog/checkpoint.go:260-420`: `latestMetadataMap[m.Ref] = m`

**Which series survive:** a series record is kept if the series is still in the head, if the WBL pins its reference, or if its WAL expiry is at or after `mint`.
- `tsdb/head.go:2200-2300`: `keepUntil, ok := h.getWALExpiry(id)`
- `tsdb/head.go:2200-2300`: `return ok && keepUntil >= mint`

**Effect:** segments `[first, last]` are superseded by `checkpoint.N`; after truncation, replay starts from the checkpoint and only reads later segments. Old checkpoints are then deleted.
- `tsdb/wlog/checkpoint.go:470-581`: `func CheckpointDir(dir string, i int) string {`
- `tsdb/wlog/checkpoint.go:470-581`: `func DeleteCheckpoints(dir string, maxIndex int) error {`
- `tsdb/head.go:2250-2400`: `if err := wlog.DeleteCheckpoints(h.wal.Dir(), last); err != nil {`

## 3. Restart: what is replayed, what is dropped, where duplicates can appear

**Startup order:** load the chunk snapshot (if enabled), load memory-mapped chunks, replay the last checkpoint, replay later WAL segments, then replay the WBL.
- `tsdb/head.go:1050-1350`: `snapIdx, snapOffset, refSeries, err = h.loadChunkSnapshot()`
- `tsdb/head.go:1050-1350`: `mmappedChunks, oooMmappedChunks, lastMmapRef, err = h.loadMmappedChunks(refSeries)`
- `tsdb/head.go:1050-1350`: `if err := h.loadWAL(wlog.NewReader(sr), syms, multiRef, mmappedChunks, oooMmappedChunks, lastMmapRef); err != nil {`
- `tsdb/head.go:1050-1350`: `err = h.loadWBL(wlog.NewReader(sr), syms, multiRef, lastMmapRef)`

**The replay cutoff:** `minValidTime` is the higher of the max time of in-order blocks and the min valid time stored in the newest checkpoint.
- `tsdb/db.go:1600-1800`: `if storedMinValidTime, ok, err := wlog.ReadMinValidTime(wal.Dir()); err != nil {`
- `tsdb/db.go:1600-1800`: `if storedMinValidTime > minValidTime {`
- `tsdb/db.go:1600-1800`: `if initErr := db.head.Init(minValidTime); initErr != nil {`

**Replayed:** series records (creating series), metadata, float/histogram samples at or above `minValidTime`, exemplars, tombstones, and out-of-order samples from the WBL.
- `tsdb/head_wal.go:90-560`: `if sam.T < minValidTime {`
- `tsdb/head_wal.go:90-560`: `continue // Before minValidTime: discard.`
- `tsdb/head_wal.go:90-560`: `mSeries, created, err := h.getOrCreateWithOptionalID(walSeries.Ref, walSeries.Labels.Hash(), walSeries.Labels, false)`

**Dropped:**
- Samples before `minValidTime` (above).
- In-order samples already covered by memory-mapped chunks: replay compares against the last mapped chunk time.
  - `tsdb/head_wal.go:1000-1300`: `if s.T <= ms.mmMaxTime {`
  - `tsdb/head_wal.go:1000-1300`: `continue`
- In-order mmapped chunks with `maxt < minValidTime` are not loaded at all.
  - `tsdb/head.go:1300-1500`: `if !isOOO && maxt < h.minValidTime.Load() {`
  - `tsdb/head.go:1300-1500`: `return nil`
- Records after a WAL corruption point: the WAL is repaired, discarding the tail.
  - `tsdb/db.go:1600-1750`: `db.logger.Warn("Encountered WAL read error, attempting repair", "err", initErr)`
  - `tsdb/head.go:3000-3100`: `h.metrics.walCorruptionsTotal.Inc()`
- Samples, exemplars, metadata and tombstones whose series record is unknown: they are skipped and counted.
  - `tsdb/head_wal.go:90-560`: `missingSeries[sam.Ref] = struct{}{}`
  - `tsdb/head_wal.go:90-560`: `"Unknown series references",`
- A series fully deleted by a full-range tombstone is removed during replay.
  - `tsdb/head_wal.go:90-560`: `if len(s.Intervals) == 1 && s.Intervals[0].Mint == math.MinInt64 && s.Intervals[0].Maxt == math.MaxInt64 {`
  - `tsdb/head_wal.go:90-560`: `h.series.unlinkHash(series.lset.Hash(), ref)`
- A checkpoint that cannot be replayed is discarded (error metric) and the head is reset before replaying the WAL.
  - `tsdb/head.go:1050-1350`: `h.metrics.snapshotReplayErrorTotal.Inc()`
  - `tsdb/head.go:1050-1350`: `snapshotLoaded = true`

**Where the same sample can be appended twice:**
- **Duplicate series records with different refs.** WAL replay maps a later ref onto the existing series (`multiRef`). If samples for the same series were logged under both refs, both are replayed into the one in-memory series. Exact duplicates are then accepted by `appendable` and dropped by the chunk appender, but the WAL still contains both.
  - `tsdb/head_wal.go:90-560`: `if r, ok := multiRef[sam.Ref]; ok {`
  - `tsdb/head_wal.go:90-560`: `sam.Ref = r`
  - `tsdb/head_append.go:900-1150`: `if math.Float64bits(lastValue) != math.Float64bits(v) {`
- **WAL and memory-mapped chunks.** Loading a chunk file and replaying the WAL would duplicate its samples; this is why `mmMaxTime` samples are skipped (above).
- **OOO WBL versus already m-mapped OOO chunks.** WBL m-map markers tell replay which in-memory OOO head chunk is already on disk, and that chunk is discarded, so it is not queried twice.
  - `tsdb/head_wal.go:1250-1500`: `in.mmappedSeries.ooo.oooHeadChunk = nil`
  - `tsdb/head_wal.go:1250-1500`: `h.pinWBLSeriesRefs(pinnedSeries)`
- **Not found:** a normal path where a checkpoint and a still-present older segment are both replayed. Replay begins after the checkpoint index (`startFrom++` after loading it), so older segments are skipped even if truncation failed.
  - `tsdb/head.go:1050-1350`: `h.updateWALReplayStatusRead(startFrom)`
  - `tsdb/head.go:1050-1350`: `startFrom++`

## 4. Where errors are swallowed, retried, or turned into metrics

**Scrape loop (per-sample storage errors are classified, counted, and do not fail the scrape):**
- `scrape/scrape.go:2700-2950`: `case errors.Is(err, storage.ErrOutOfOrderSample):`
- `scrape/scrape.go:2700-2950`: `appErrs.numOutOfOrder++`
- `scrape/scrape.go:2700-2950`: `sl.metrics.targetScrapeSampleOutOfOrder.Inc()`
- `scrape/scrape.go:2700-2950`: `case errors.Is(err, storage.ErrDuplicateSampleForTimestamp):`
- `scrape/scrape.go:2700-2950`: `case errors.Is(err, storage.ErrOutOfBounds):`
- `scrape/scrape.go:2700-2950`: `if pErr, ok := errors.AsType[*storage.AppendPartialError](err); ok {`
- Partial exemplar failures are returned as `AppendPartialError` and counted here rather than failing the scrape.
- Sample and bucket limits are deferred errors, and each increments one metric once per scrape.
  - `scrape/scrape.go:2700-2950`: `*sampleLimitErr = err`
  - `scrape/scrape.go:2700-2950`: `sl.metrics.targetScrapeSampleLimit.Inc()`
  - `scrape/scrape.go:2700-2950`: `sl.metrics.targetScrapeNativeHistogramBucketLimit.Inc()`

**Stale markers (expected storage errors are silently ignored):**
- `scrape/scrape.go:2150-2250`: `case errors.Is(err, storage.ErrOutOfOrderSample), errors.Is(err, storage.ErrDuplicateSampleForTimestamp):`
- V2 uses the same pattern with `RejectOutOfOrder: true`:
  - `scrape/scrape_append_v2.go:90-130`: `storage.AOptions{RejectOutOfOrder: true}`

**Failed scrapes still report and emit staleness markers:**
- `scrape/scrape.go:2030-2180`: `if scrapeErr == nil {`
- `scrape/scrape.go:2030-2180`: `sl.l.Error("Scrape commit failed", "err", err)`
- `scrape/scrape.go:2030-2180`: `err = sl.report(app, appendTime, time.Since(start), total, added, seriesAdded, bytesRead, scrapeErr)`
- `scrape/scrape.go:2030-2180`: `if _, _, _, err := app.append([]byte{}, "", appendTime); err != nil {`

**WAL write path:**
- A WAL write error fails the append: rollback and propagate.
  - `tsdb/head_append.go:1400-1650`: `return fmt.Errorf("write to WAL: %w", err)`
- Page flush errors are returned (`flushPage` propagates the segment write error).
  - `tsdb/wlog/wlog.go:460-580`: `p.flushed += n`
- Fsync errors on segment rotation are only logged, not returned.
  - `tsdb/wlog/wlog.go:400-500`: `w.logger.Error("sync previous segment", "err", err)`
- With WAL disabled, logging is a no-op.
  - `tsdb/head_append.go:1200-1400`: `if a.head.wal == nil {`
- Out-of-order samples are written to the WBL, but a WBL write failure is only logged: the append still reports success.
  - `tsdb/head_append.go:1400-1650`: `h.logger.Error("Failed to log out of order samples into the WAL", "err", err)`
- Chunk writes to disk panic on error (except a closed mapper).
  - `tsdb/head_append.go:2350-2500`: `func handleChunkWriteError(err error) {`
  - `tsdb/head_append.go:2350-2500`: `panic(err)`
- A pending-commit accounting underflow is logged and counted instead of panicking.
  - `tsdb/head_append.go:1300-1400`: `a.head.metrics.pendingCommitUnderflow.Inc()`

**Replay/repair:**
- WAL corruption is repaired by discarding the tail, and counted.
  - `tsdb/db.go:1600-1750`: `if err := wal.Repair(initErr); err != nil {`
  - `tsdb/head.go:3000-3100`: `h.metrics.walCorruptionsTotal.Inc()`
- Unknown references are warnings plus metrics, not fatal.
  - `tsdb/head_wal.go:90-560`: `counterAddNonZero(h.metrics.walReplayUnknownRefsTotal, float64(unknownSampleRefs.Load()), "samples")`
- Corrupted m-mapped chunks are deleted and the rest reloaded.
  - `tsdb/head.go:1500-1650`: `mmappedChunks, oooMmappedChunks, lastRef, err = h.removeCorruptedMmappedChunks(err)`
- A checkpoint creation failure is returned and counted; checkpoint deletion failures are only logged.
  - `tsdb/head.go:2250-2400`: `h.metrics.checkpointCreationFail.Inc()`
  - `tsdb/head.go:2250-2400`: `h.logger.Error("delete old checkpoints", "err", err)`

**Durability implications (inference):** because the WAL is not fsynced per append, a `Commit()` guarantees the record reached the OS, not stable media. A process crash keeps the data; a power loss or kernel crash can lose the tail of the current segment (or more, if fsync on rotation failed and was only logged). OOO samples are weaker still: their WBL write error is logged and discarded, so `Append` can succeed with no durable copy of an OOO sample. Head chunk files are a second, non-authoritative copy until a block is written and the WAL is truncated.

## What I could not verify

- Exact line numbers: the attached snapshot is plain unnumbered text and the request disallows tools, so ranges above are inferred from file structure and may be off. The file paths and verbatim quotes are exact.
- I did not find a code path where a checkpoint and an older WAL segment are both replayed in normal operation; the replay loop starts after the checkpoint index. The duplicate-append cases I could substantiate are the multi-ref series merge, WAL vs m-mapped chunks, and OOO head vs WBL markers.