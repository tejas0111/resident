# Lifecycle of one scraped sample

**Short answer:** a sample goes from target relabeling, to the scrape loop's HTTP fetch, to bounded body reading, to the exposition parser, to per-series relabeling and validation, through the `storage.AppenderV2` limit wrappers, into the fanout appender, and is finally accepted by the remote-write appender (or the TSDB primary, which is out of scope). The remote-write queue is downstream of the storage interface and has its own drop reasons.

Line numbers below are positions within the files as supplied in this working set.

## 1. Every hop in order

### Hop 1: target construction and target relabeling
- `scrape/target.go:654` `func PopulateLabels(lb *labels.Builder, cfg *config.ScrapeConfig, tLabels, tgLabels model.LabelSet) (res labels.Labels, err error) {`
- `scrape/target.go:656` `keep := relabel.ProcessBuilder(lb, cfg.RelabelConfigs...)`
- `scrape/target.go:660` `return labels.EmptyLabels(), nil`
- `scrape/target.go:739` `lset, err := PopulateLabels(lb, cfg, tLabels, tg.Labels)`

A target that survives relabeling gets its final label set here. An empty label set with no error means the target was dropped, so no sample is ever scraped for it.

### Hop 2: scrape pool scheduling and scrape-loop construction
- `scrape/scrape.go:2009` `func newScrapeLoop(opts scrapeLoopOptions) *scrapeLoop {`
- `scrape/scrape.go:2114` `func (sl *scrapeLoop) run(errc chan<- error) {`
- `scrape/scrape.go:2175` `last = sl.scrapeAndReport(last, scrapeTime, errc)`
- `scrape/scrape.go:2187` `return &scrapeLoopAppenderV2{scrapeLoop: sl, AppenderV2: sl.appendableV2.AppenderV2(sl.appenderCtx)}`

The loop is the driver: `run` fires on the interval ticker and calls `scrapeAndReport`, which uses the V2 appender when the storage provides `AppendableV2`.

### Hop 3: HTTP fetch
- `scrape/scrape.go:2224` `scrapeCtx, cancel := context.WithTimeout(trace.ContextWithSpan(sl.parentCtx, span), sl.timeout)`
- `scrape/scrape.go:2225` `resp, scrapeErr = sl.scraper.scrape(scrapeCtx)`
- `scrape/scrape.go:870` `return s.client.Do(s.req.WithContext(ctx))`

The scrape timeout is applied as a context deadline around the request, not as a separate HTTP-client timeout here.

### Hop 4: body read, decompression and size limiting
- `scrape/scrape.go:2233` `contentType, scrapeErr = sl.scraper.readResponse(scrapeCtx, resp, buf)`
- `scrape/scrape.go:879` `if resp.StatusCode != http.StatusOK {`
- `scrape/scrape.go:928` `n, err := io.Copy(w, io.LimitReader(reader, s.bodySizeLimit))`
- `scrape/scrape.go:932` `if n >= s.bodySizeLimit {`

`readResponse` checks the HTTP status, optionally wraps the body in gzip or zstd, and copies at most `body_size_limit` bytes.

### Hop 5: parser selection
- `model/textparse/interface.go:197` `func New(b []byte, contentType string, st *labels.SymbolTable, opts ParserOptions) (Parser, error) {`
- `model/textparse/interface.go:202` `mediaType, version, err := extractMediaType(contentType, opts.FallbackContentType, opts.EnableOpenMetrics2)`
- `model/textparse/interface.go:225` `baseParser = NewPromParser(b, st, opts.EnableTypeAndUnitLabels)`
- `model/textparse/interface.go:216` `return NewProtobufParser(`
- `scrape/scrape_append_v2.go:104` `p, err := textparse.New(b, contentType, sl.symbolTable, textparse.ParserOptions{`

The content type from the target selects Prometheus protobuf, OpenMetrics (1.0 or 2.0), or Prometheus text, with `fallback_scrape_protocol` used when negotiation fails.

### Hop 6: pulling one entry out of the parser
- `scrape/scrape_append_v2.go:192` `if et, err = p.Next(); err != nil {`
- `scrape/scrape_append_v2.go:245` `met, parsedTimestamp, val = p.Series()`
- `scrape/scrape_append_v2.go:243` `met, parsedTimestamp, h, fh = p.Histogram()`

`met` is the raw series bytes used as the cache key, `parsedTimestamp` is the optional timestamp from the exposition, and `val`, `h`, `fh` are the sample values.

### Hop 7: labels and series identity
- `scrape/scrape_append_v2.go:262` `metHash, ce, seriesCached, seriesAlreadyScraped := sl.cache.get(met)`
- `scrape/scrape_append_v2.go:283` `if !lset.Has(model.MetricNameLabel) {`
- `scrape/scrape_append_v2.go:287` `if !lset.IsValid(sl.validationScheme) {`

The cache is keyed by the metric bytes; on a miss the parser's labels are materialized, relabeled, and checked.

### Hop 8: timestamp selection
- `scrape/scrape_append_v2.go:247` `if !sl.honorTimestamps {`
- `scrape/scrape_append_v2.go:248` `parsedTimestamp = nil`
- `scrape/scrape_append_v2.go:250` `if parsedTimestamp != nil {`
- `scrape/scrape_append_v2.go:251` `t = *parsedTimestamp`
- `scrape/scrape.go:2161` `if AlignScrapeTimestamps {`

If the target supplied a timestamp and `honor_timestamps` is true, it is used verbatim. Otherwise the scrape's own append time is used, aligned within the timestamp tolerance.

### Hop 9: target and metric relabeling
- `scrape/scrape_append_v2.go:275` `lset = sl.sampleMutator(lset)`
- `scrape/scrape_append_v2.go:343` `lset, sampleMetaHandle, sampleMFNameHandle = sl.mutateSample(lset, origMetaHandle, origMFNameHandle)`
- `scrape/scrape.go:661` `if keep := relabel.ProcessBuilder(lb, rc...); !keep {`
- `scrape/scrape.go:673` `keep, meta := relabel.ProcessBuilderWithMetadata(lb, meta, rc...)`

The target's labels are applied first (honoring `honor_labels` collisions), then metric relabel rules run; a rule may drop the series or rename labels.

### Hop 10: limit wrapper around the storage appender
- `scrape/scrape_append_v2.go:158` `app := appenderV2WithLimits(sl.AppenderV2, sl.sampleLimit, sl.bucketLimit, sl.maxSchema)`
- `scrape/scrape_append_v2.go:43` `maxTime:    timestamp.FromTime(time.Now().Add(maxAheadTime)),`
- `scrape/scrape.go:134` `const maxAheadTime = 10 * time.Minute`
- `scrape/target.go:534` `if t > app.maxTime {`

The appender is wrapped in a future-time guard, then the sample-limit and bucket-limit guards, then the max-schema reducer.

### Hop 11: the storage interface accepts the sample
- `scrape/scrape_append_v2.go:499` `ref, err = app.Append(ref, lset, st, t, val, h, fh, appOpts)`
- `storage/interface_append.go:218` `Append(ref SeriesRef, ls labels.Labels, st, t int64, v float64, h *histogram.Histogram, fh *histogram.FloatHistogram, opts AppendV2Options) (SeriesRef, error)`
- `storage/fanout.go:349` `func (f *fanoutAppenderV2) Append(ref SeriesRef, l labels.Labels, st, t int64, v float64, h *histogram.Histogram, fh *histogram.FloatHistogram, opts AOptions) (SeriesRef, error) {`
- `storage/fanout.go:358` `for _, appender := range f.secondaries {`
- `storage/remote/write.go:632` `func (t *timestampTrackerV2) Append(ref storage.SeriesRef, _ labels.Labels, _, ts int64, _ float64, h *histogram.Histogram, fh *histogram.FloatHistogram, opts storage.AOptions) (storage.SeriesRef, error) {`

This is the endpoint: the interface call, the fanout that forwards to the primary and every secondary, and the remote-write appender that accepts the sample.

### Hop 12: transaction commit
- `scrape/scrape.go:2275` `err = app.Commit()`
- `storage/fanout.go:431` `err = f.primary.Commit()`

The sample only becomes durable when the scrape's appender commits.

## 2. Metric names, label values and timestamps trusted without validation

- **Explicit exposition timestamps are taken as-is.** The scrape only enforces an upper bound (`maxAheadTime`); it has no lower-bound check. Inference: a very old timestamp reaches storage, where the TSDB (out of scope) is the first component that can reject it.
  - `scrape/scrape_append_v2.go:250-252` `if parsedTimestamp != nil {` … `t = *parsedTimestamp`
  - `scrape/target.go:533-536` `func (app *timeLimitAppenderV2) Append(...)` … `if t > app.maxTime {`
- **The metric name is checked only for presence and generic label validity, not against metadata/family semantics.**
  - `scrape/scrape_append_v2.go:283-290` `if !lset.Has(model.MetricNameLabel) {` … `if !lset.IsValid(sl.validationScheme) {`
  - `model/labels/labels_common.go:118` `func (ls Labels) IsValid(validationScheme model.ValidationScheme) bool {`
  - `model/labels/labels_common.go:127` `if !validationScheme.IsValidLabelName(l.Name) || !model.LabelValue(l.Value).IsValid() {`
- **Metric family membership is a heuristic.** The code itself documents that broken OpenMetrics text can defeat it.
  - `scrape/scrape_append_v2.go:482` `if !isSeriesPartOfFamily(lset.Get(model.MetricNameLabel), lastMFName, lastMetaMD.Type) {`
  - `scrape/scrape_append_v2.go:483` `lastMeta = nil // Don't pass knowingly broken metadata, now, nor on the next line.`
- **Relabel output is trusted until the later label check.** Runtime replacement values are not semantically validated by relabeling; only target label names are checked when the config is validated.
  - `scrape/target.go:696-703` `target.LabelsRange(func(l labels.Label) {` … `lb.Set(l.Name, l.Value)`
  - `scrape/scrape_append_v2.go:343` `lset, sampleMetaHandle, sampleMFNameHandle = sl.mutateSample(lset, origMetaHandle, origMFNameHandle)`
- **Target label values are checked, but target label names are only checked later at sample level.**
  - `scrape/target.go:719-726` `res = lb.Labels()` … `if !model.LabelValue(l.Value).IsValid() {`
- **Target address validation is minimal: it only rejects a value containing `/`.**
  - `scrape/target.go:668` `if err := config.CheckTargetAddress(model.LabelValue(addr)); err != nil {`
- **The series identity is a 64-bit xxhash, with no collision comparison against the original metric bytes.** Inference: a hash collision would make the cache reuse another series' labels/reference.
  - `scrape/scrape.go:1232-1244` `h := xxhash.Sum64(met)` … `e, ok := c.series[h]`
- **The storage's `GetRef` labels are trusted over the parsed labels.** The primary storage is responsible for hash correctness.
  - `scrape/scrape_append_v2.go:392-394` `if r, l := getRef.GetRef(lset, lset.Hash()); r != 0 {`
- **The fanout does no validation of its own.** It forwards the same labels and timestamp to the primary and every secondary.
  - `storage/fanout.go:349-366` `func (f *fanoutAppenderV2) Append(...)` … `return ref, partialErr.ToError()`
- **The remote-write appender accepts any labels and timestamp**, recording only the highest timestamp.
  - `storage/remote/write.go:632-645` `func (t *timestampTrackerV2) Append(...)` … `t.highestTimestamp = ts`
- **Exemplar timestamps are trusted or synthesized from the sample time.**
  - `scrape/scrape_append_v2.go:437-452` `for hasExemplar := p.Exemplar(&e); ...` … `exemplars = append(exemplars, e)`
- **The parser interface exposes the timestamp pointer and labels without promising semantic validation**, leaving it to the scrape loop.
  - `model/textparse/interface.go:35` `Series() ([]byte, *int64, float64)`
  - `model/textparse/interface.go:44` `Histogram() ([]byte, *int64, *histogram.Histogram, *histogram.FloatHistogram)`

## 3. Every reason a sample can be dropped, rejected or delayed

### Before the scrape (target level)
- **Target dropped by target relabeling.**
  - `scrape/target.go:656-661` `keep := relabel.ProcessBuilder(lb, cfg.RelabelConfigs...)` … `return labels.EmptyLabels(), nil`
- **Target rejected: no address / invalid address.**
  - `scrape/target.go:662-670` `if v := lb.Get(model.AddressLabel); v == "" {` … `return labels.EmptyLabels(), err`
- **Target rejected: invalid interval or timeout label, zero interval/timeout, timeout greater than interval.**
  - `scrape/target.go:672-692` `interval, err := model.ParseDuration(intervalLabel)` … `if timeoutDuration > intervalDuration {`
- **Target rejected: invalid boolean scrape-option label.**
  - `scrape/target.go:694-704` `if v := lb.Get(l.name); v != "" {` … `return labels.EmptyLabels(), fmt.Errorf("error parsing %s: %w", l.desc, err)`
- **Target rejected: invalid label value.**
  - `scrape/target.go:720-728` `if !model.LabelValue(l.Value).IsValid() {` … `return labels.EmptyLabels(), err`
- **All targets in a pool get a forced error when `target_limit` is exceeded.**
  - `scrape/scrape.go:602-610` `if l := len(sp.activeTargets); l > int(sp.config.TargetLimit) {` … `return fmt.Errorf("target_limit exceeded (number of targets: %d, limit: %d)", l, sp.config.TargetLimit)`
  - `scrape/scrape.go:2218-2220` `forcedErr := sl.getForcedError()` … `scrapeErr = forcedErr`
- **Target updates are delayed by discovery reload throttling.**
  - `scrape/manager.go:252-256` `reloadIntervalDuration := time.Duration(m.opts.DiscoveryReloadInterval)` … `reloadIntervalDuration = 5 * time.Second`

### During fetch and body read
- **Scrape timeout.**
  - `scrape/scrape.go:2224` `scrapeCtx, cancel := context.WithTimeout(trace.ContextWithSpan(sl.parentCtx, span), sl.timeout)`
- **HTTP non-200 status.**
  - `scrape/scrape.go:879-881` `if resp.StatusCode != http.StatusOK {` … `return "", fmt.Errorf("server returned HTTP status %s", resp.Status)`
- **Read/decompression error.**
  - `scrape/scrape.go:929-931` `if err != nil {` … `return "", err`
- **Body size limit exceeded.**
  - `scrape/scrape.go:932-935` `if n >= s.bodySizeLimit {` … `return "", errBodySizeLimit`
- **zstd response while zstd-scrape is disabled.**
  - `scrape/scrape.go:904-909` `if !s.enableZstd {` … `return "", errZstdNotEnabled`
- **Blank or unsupported Content-Type with no fallback, or OpenMetrics 2.0 while the feature is disabled.**
  - `model/textparse/interface.go:108-113` `if contentType == "" {` … `return fallbackType, "", fmt.Errorf("non-compliant scrape target sending blank Content-Type, using fallback_scrape_protocol %q", fallbackType)`
  - `model/textparse/interface.go:129-134` `if mediaType == "application/openmetrics-text" && isOpenMetrics2Version(version) && !enableOpenMetrics2 {` … `return fallbackType, "", fmt.Errorf("received OpenMetrics 2.0 Content-Type %q, but the openmetrics2 feature flag is not enabled, using fallback_scrape_protocol %q", contentType, fallbackType)`
  - `model/textparse/interface.go:143-147` `if fallbackType == "" {` … `return fallbackType, "", fmt.Errorf("received unsupported Content-Type %q, using fallback_scrape_protocol %q", contentType, fallbackType)`
- **A nil parser fails the scrape.**
  - `scrape/scrape_append_v2.go:113-121` `if p == nil {` … `return total, added, seriesAdded, err`

### During parsing
- **Any parser error ends the scrape loop early; samples appended before it are rolled back and stale markers are written.**
  - `scrape/scrape_append_v2.go:192-197` `if et, err = p.Next(); err != nil {` … `break`
  - `scrape/scrape.go:2324-2341` `total, added, seriesAdded, appErr = app.append(b, contentType, appendTime)` … `if _, _, _, err := app.append([]byte{}, "", appendTime); err != nil {`
- **A scrape failure (timeout, HTTP error, read error, body limit) produces no samples, only stale markers.**
  - `scrape/scrape.go:2306-2310` `if _, _, _, err := app.append([]byte{}, "", appendTime); err != nil {` … `_ = app.Rollback()`
- **Native histograms are ignored when native scraping is disabled.**
  - `scrape/scrape_append_v2.go:106` `IgnoreNativeHistograms:                  !sl.enableNativeHistogramScraping,`
  - `model/textparse/interface.go:154-163` `IgnoreNativeHistograms causes the parser to completely ignore all` … `IgnoreNativeHistograms bool`
- **Classic histogram series can be suppressed or converted to NHCB.**
  - `scrape/scrape_append_v2.go:107-108` `ConvertClassicHistogramsToNHCB:          sl.convertClassicHistToNHCB,` … `KeepClassicOnClassicAndNativeHistograms: sl.alwaysScrapeClassicHist,`
  - `scrape/scrape.go:2070-2072` `enableNativeHistogramScraping: opts.target.boolLabel(scrapeNativeHistogramsLabel, opts.sp.config.ScrapeNativeHistogramsEnabled()),` … `convertClassicHistToNHCB:      opts.target.boolLabel(convertClassicHistogramsToNHCBLabel, opts.sp.config.ConvertClassicHistogramsToNHCBEnabled()),`

### Per sample
- **Series already dropped on an earlier scrape is skipped.**
  - `scrape/scrape_append_v2.go:265-266` `if !seriesCached && sl.cache.getDropped(metHash) {` … `continue`
  - `scrape/scrape_append_v2.go:323-324` `if !seriesCached && sl.cache.getDroppedWithMeta(metHash, origMFNameHandle, origMetaHandle) {` … `continue`
- **Metric relabeling dropped the series.**
  - `scrape/scrape_append_v2.go:278-281` `if lset.IsEmpty() {` … `continue`
  - `scrape/scrape_append_v2.go:348-354` `if lset.IsEmpty() {` … `continue`
- **Invalid metric name or label names after relabeling aborts the scrape.**
  - `scrape/scrape_append_v2.go:283-290` `if !lset.Has(model.MetricNameLabel) {` … `break loop`
  - `scrape/scrape_append_v2.go:356-363` `if !lset.Has(model.MetricNameLabel) {` … `break loop`
- **Label limits exceeded abort the scrape.**
  - `scrape/scrape_append_v2.go:293-296` `if err = verifyLabelLimits(lset, sl.labelLimits); err != nil {` … `break loop`
  - `scrape/scrape_append_v2.go:366-369` same for the metadata path.
- **Sample limit exceeded.** Already-appended samples are rolled back; the scrape reports the error and writes stale markers.
  - `scrape/scrape_append_v2.go:564-570` `if sampleLimitErr != nil {` … `sl.metrics.targetScrapeSampleLimit.Inc()`
  - `scrape/target.go:515-525` `if ref == 0 || !value.IsStaleNaN(v) {` … `if app.i > app.limit {`
- **Native histogram bucket limit exceeded** (after attempting resolution reduction). Same rollback behavior.
  - `scrape/scrape_append_v2.go:571-577` `if bucketLimitErr != nil {` … `sl.metrics.targetScrapeNativeHistogramBucketLimit.Inc()`
  - `scrape/target.go:548-580` `if len(h.PositiveBuckets)+len(h.NegativeBuckets) > app.limit && !histogram.IsExponentialSchema(h.Schema) {` … `return app.AppenderV2.Append(ref, ls, st, t, v, h, fh, opts)`
- **Timestamp too far in the future.**
  - `scrape/target.go:533-536` `func (app *timeLimitAppenderV2) Append(...)` … `if t > app.maxTime {`
- **Duplicate timestamp for the same series within one scrape.**
  - `scrape/scrape_append_v2.go:399-400` `if seriesAlreadyScraped && parsedTimestamp == nil {` … `err = storage.ErrDuplicateSampleForTimestamp`
- **Malformed histogram from the parser** (defensive check).
  - `scrape/scrape_append_v2.go:405-408` `if isHistogram && h == nil && fh == nil {` … `break loop`
- **Storage rejects the sample as out of order, out of bounds or duplicate.** These are counted and the sample is dropped, but the scrape continues.
  - `scrape/scrape_append_v2.go:509-515` `sampleAdded, err = sl.checkAddError(...)` … `break loop`
  - `scrape/scrape_append_v2.go:578-586` `if appErrs.numOutOfOrder > 0 {` … `if appErrs.numOutOfBounds > 0 {`
- **Start-timestamp synthesis deliberately skips the first sample** to anchor the start time.
  - `scrape/scrape_append_v2.go:418-433` `if sl.synthesizeST && st == 0 {` … `appOpts.RejectOutOfOrder = true`
- **Native histogram exemplars without a timestamp are dropped.** Out-of-order exemplars are only logged/counted, not fatal.
  - `scrape/scrape_append_v2.go:437-449` `if !e.HasTs {` … `continue`
  - `scrape/scrape_append_v2.go:587-589` `if appErrs.numExemplarOutOfOrder > 0 {` … `sl.l.Warn("Error on ingesting out-of-order exemplars", ...)`
- **Staleness tracking is skipped for series with explicit timestamps**, so they will not get a stale marker from this loop.
  - `scrape/scrape_append_v2.go:553-556` `shouldTrackStaleness := parsedTimestamp == nil || sl.trackTimestampsStaleness || stCache != nil` … `sl.cache.trackStaleness(metHash)`
- **Disappeared series get stale markers appended instead of samples.**
  - `scrape/scrape_append_v2.go:71-84` `sl.cache.forEachStale(func(ref storage.SeriesRef, lset labels.Labels) bool {` … `_, err = app.Append(ref, lset, 0, defTime, math.Float64frombits(value.StaleNaN), nil, nil, storage.AOptions{RejectOutOfOrder: true})`
  - `scrape/scrape.go:2406-2408` `if sl.disabledEndOfRunStalenessMarkers.Load() {` … `return`
- **Stale markers bypass the sample limit for known series.**
  - `scrape/target.go:516-518` `// Bypass sample_limit checks only if we have a staleness marker for a known series (ref value is non-zero).` … `if ref == 0 || !value.IsStaleNaN(v) {`

### Delays
- **Per-target initial offset and jitter delay the first scrape.**
  - `scrape/scrape.go:2134-2145` `offset := sl.getScrapeOffset()` … `ticker.Reset(sl.interval)`
  - `scrape/target.go:179-193` `offset = (t.hash() ^ offsetSeed) % uint64(interval)` … `return time.Duration(next)`
- **Additional fixed startup offset when configured.**
  - `scrape/manager.go:191` `InitialScrapeOffset time.Duration`
  - `scrape/scrape.go:2093` `initialScrapeOffset:     opts.sp.options.InitialScrapeOffset,`
- **The scrape interval itself, plus alignment tolerance.**
  - `scrape/scrape.go:2117` `ticker = time.NewTicker(sl.interval)`
  - `scrape/scrape.go:2162-2163` `// Tolerance is clamped to maximum 1% of the scrape interval.` … `tolerance := min(sl.interval/100, ScrapeTimestampTolerance)`

### Downstream of the interface (brief)
- The remote-write queue has its own drop reasons, including too-old samples and detached exemplars.
  - `storage/remote/queue_manager.go:58-76` `"unintentionally_dropped_series"` … `"missing_start_timestamp"`
- Queue resharing runs on its own period.
  - `storage/remote/queue_manager.go:61-62` `ewmaWeight          = 0.2` … `shardUpdateDuration = 10 * time.Second`

## 4. Limits and timeouts configured separately from the scrape loop

- **Scrape interval and timeout (per target, overridable by discovered labels).**
  - `scrape/target.go:325-341` `func (t *Target) intervalAndTimeout(defaultInterval, defaultDuration time.Duration) (time.Duration, time.Duration, error) {` … `return time.Duration(interval), time.Duration(timeout), nil`
  - `scrape/target.go:629-630` `{Name: model.ScrapeIntervalLabel, Value: cfg.ScrapeInterval.String()},` … `{Name: model.ScrapeTimeoutLabel, Value: timeout.String()},`
- **Body size limit.**
  - `scrape/scrape.go:390` `bodySizeLimit:        int64(sp.config.BodySizeLimit),`
  - `scrape/scrape.go:883-884` `if s.bodySizeLimit <= 0 {` … `s.bodySizeLimit = math.MaxInt64`
- **Sample limit.**
  - `scrape/scrape.go:2059` `sampleLimit: int(opts.sp.config.SampleLimit),`
  - `scrape/scrape_append_v2.go:47-51` `if sampleLimit > 0 {` … `limit:      sampleLimit,`
- **Native histogram bucket limit.**
  - `scrape/scrape.go:2060` `bucketLimit: int(opts.sp.config.NativeHistogramBucketLimit),`
  - `scrape/scrape_append_v2.go:54-58` `if bucketLimit > 0 {` … `limit:      bucketLimit,`
- **Native histogram minimum bucket factor, applied as a maximum schema.**
  - `scrape/scrape.go:2061` `maxSchema:   pickSchema(opts.sp.config.NativeHistogramMinBucketFactor),`
  - `scrape/scrape_append_v2.go:61-65` `if maxSchema < histogram.ExponentialSchemaMax {` … `maxSchema:  maxSchema,`
  - `scrape/target.go:588-591` `if histogram.IsExponentialSchemaReserved(h.Schema) && h.Schema > app.maxSchema {` … `if err = h.ReduceResolution(app.maxSchema); err != nil {`
- **Label count, label-name length and label-value length limits.**
  - `scrape/scrape.go:2062-2066` `labelLimits: &labelLimits{` … `labelValueLengthLimit: int(opts.sp.config.LabelValueLengthLimit),`
  - `scrape/scrape.go:629-632` `if limits.labelLimit > 0 {` … `return fmt.Errorf("label_limit exceeded (metric: %.50s, number of labels: %d, limit: %d)", met, nbLabels, limits.labelLimit)`
- **Target limit.**
  - `scrape/scrape.go:602-610` `if sp.config == nil || sp.config.TargetLimit == 0 {` … `return fmt.Errorf("target_limit exceeded (number of targets: %d, limit: %d)", l, sp.config.TargetLimit)`
- **Future-timestamp horizon (`maxAheadTime`, hard-coded at 10m, not user-configurable).**
  - `scrape/scrape.go:134` `const maxAheadTime = 10 * time.Minute`
  - `scrape/scrape.go:743` `maxTime:  timestamp.FromTime(time.Now().Add(maxAheadTime)),`
  - `scrape/scrape_append_v2.go:43` `maxTime:    timestamp.FromTime(time.Now().Add(maxAheadTime)),`
- **The remote-write receiver has its own separate 10m horizon and body limits.**
  - `storage/remote/write_handler.go:62` `maxAheadTime = 10 * time.Minute`
  - `storage/remote/write_handler.go:66` `maxRemoteWriteDecodedSize = 32 * 1024 * 1024`
  - `storage/remote/write_handler.go:68` `rwZstdMaxWindowSize = 8 << 20`
- **Timestamp alignment tolerance and on/off switch.**
  - `scrape/scrape.go:74` `var ScrapeTimestampTolerance = 2 * time.Millisecond`
  - `scrape/scrape.go:77` `var AlignScrapeTimestamps = true`
  - `scrape/scrape.go:2161-2163` `if AlignScrapeTimestamps {` … `tolerance := min(sl.interval/100, ScrapeTimestampTolerance)`
- **zstd decoder window limit for scrapes.**
  - `scrape/scrape.go:804` `const zstdMaxWindowSize = 8 << 20`
- **Scrape manager options, wired outside the loop's own timing:** metadata appending, ST parsing/synthesis, type-and-unit labels, OpenMetrics 2.0, zstd, metadata in context, jitter skipping, scrape-on-shutdown, initial offset.
  - `scrape/scrape.go:2080-2093` `enableSTZeroIngestion: opts.sp.options.EnableStartTimestampZeroIngestion,` … `initialScrapeOffset:     opts.sp.options.InitialScrapeOffset,`
  - `scrape/manager.go:111-117` `PassMetadataInContext bool` … `DiscoveryReloadInterval model.Duration`
  - `scrape/manager.go:191` `InitialScrapeOffset time.Duration`
- **Discovery reload interval (default 5s).**
  - `scrape/manager.go:252-256` `reloadIntervalDuration := time.Duration(m.opts.DiscoveryReloadInterval)` … `reloadIntervalDuration = 5 * time.Second`

## What I could not find

- **No per-sample series-count limit in the scrape append path.** I looked at the limit chain (`scrape/scrape_append_v2.go:40-69`) and the loop wiring (`scrape/scrape.go:2059-2066`): only sample, bucket, schema and label limits are applied. `target_limit` limits targets, not series per scrape.
- **No lower timestamp bound in the scrape path.** I looked at the V2 time-limit appender (`scrape/target.go:533-539`) and `maxAheadTime` (`scrape/scrape.go:134`); only the future bound is enforced there.
- **No semantic metric-name/metadata cross-check in the scrape path.** I looked at the metric-name checks (`scrape/scrape_append_v2.go:283-290` and `:356-363`) and the family heuristic (`:482-483`).
- **No validation inside the fanout or the remote timestamp tracker.** I looked at `storage/fanout.go:349-366` and `storage/remote/write.go:632-645`.
- **The TSDB implementation is not in this working set** (the mission excludes it), and 4 secret-like files were excluded from the working set, so I could not inspect them.
- **Service discovery implementations are not in this working set**; the lifecycle starts at the target group handed to the scrape pool. I could see only plugin registration stubs such as `plugins/plugin_kubernetes.go:16-20`.