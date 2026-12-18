# Answer

**Direct answer.** One scraped sample travels this path: the target's scrape loop performs an HTTP GET and copies the response body through a size limiter (`scrape/scrape.go:855-873`, `875-939`, checkpoint); `textparse.New` negotiates the Content-Type and constructs a parser (`model/textparse/interface.go:104-145`, `195-236`); the parser (base parser, optionally wrapped by `NHCBParser`) yields the sample tuple and label set (`model/textparse/nhcbparse.go:193-265`); the scrape loop obtains an `AppenderV2` (`scrape/scrape.go:2218-2223`, checkpoint), applies metric relabeling and limits, and calls `Append` (`scrape/scrape_append_v2.go:496`, checkpoint); the storage interface accepts it (`storage/interface_append.go:184-219`, checkpoint) and the fanout forwards it to primary storage (`storage/fanout.go:337-357`, checkpoint); the TSDB head is out of scope. Validation is thin on this path: text parsers only check UTF-8 for label values, protobuf only validates the metric-family name, relabeling validates a target label name but silently skips if it is invalid, and timestamps are converted without range checks.

**What I could read.** The current working set is truncated (444 declared files, 412 omitted by `--max-total-tokens`). `scrape/`, `storage/`, `util/convertnhcb/` are not present inline, so every citation to them below is marked *(checkpoint)* and comes from CHECKPOINT.md, whose own line numbers are described there as best-effort. Inline-file line numbers were counted by hand from the attachment; I could not run a line counter (tools forbidden). For `model/textparse/promparse.go`, `model/textparse/openmetricsparse.go`, `model/relabel/relabel.go` and `model/labels/labels_common.go` my count exactly matched the declared file lengths, so those anchors are high-confidence; others are ±a few lines.

---

## 1. Hop chain, in order

1. **HTTP fetch from the target.** `scrape/scrape.go:855-873` `return s.client.Do(s.req.WithContext(ctx))` *(checkpoint)*. The request carries the negotiated Accept headers and the scrape context/deadline (header construction itself is in the omitted region).
2. **Body copy under the size limit.** `scrape/scrape.go:875-939` `n, err := io.Copy(w, io.LimitReader(reader, s.bodySizeLimit))` *(checkpoint)*. This is the first point where a sample can be lost (oversized body or read error).
3. **Content-Type negotiation.** `model/textparse/interface.go:104-145` `mediaType, params, err := mime.ParseMediaType(contentType)` (counted). An unsupported media type with no fallback yields a nil parser, which the scrape must treat as failure.
4. **Parser construction.** `model/textparse/interface.go:195-236` `func New(b []byte, contentType string, st *labels.SymbolTable, opts ParserOptions) (Parser, error) {` (counted). It selects `openMetrics2Parser`, `OpenMetricsParser`, `ProtobufParser` or `PromParser`, and may wrap the base parser in `NHCBParser`.
5. **Parser iteration (outermost parser, NHCB case).** `model/textparse/nhcbparse.go:193-265` `p.entry, p.err = p.parser.Next()` (counted). `NHCBParser` sits between the base parser and the scrape loop, collating classic-histogram lines into one native histogram.
6. **Base parser iteration.** `model/textparse/promparse.go:355-457` `switch t := p.nextToken(); t {` (counted, exact anchor) for Prometheus text; `model/textparse/openmetricsparse.go:445-577` `func (p *OpenMetricsParser) Next() (Entry, error) {` (counted, exact anchor) for OpenMetrics text.
7. **Sample tuple returned to the loop.** `model/textparse/promparse.go:238-249` `if p.hasTS {` … `return p.series, nil, p.val` (counted) for floats; `model/textparse/protobufparse.go:186-280` `func (p *ProtobufParser) Histogram() ([]byte, *int64, *histogram.Histogram, *histogram.FloatHistogram) {` (counted) for native histograms.
8. **Label set materialized.** `model/textparse/promparse.go:287-323` `*l = p.builder.Labels()` (counted); the OpenMetrics equivalent is `model/textparse/openmetricsparse.go:215-249` `*l = p.builder.Labels()` (counted).
9. **Exemplar attached to the sample.** `model/textparse/openmetricsparse.go:255-286` `e.Labels = p.builder.Labels()` (counted); protobuf: `model/textparse/protobufparse.go:332-398` `p.exemplarReturned = true` (counted).
10. **Start timestamp (optional).** `model/textparse/openmetricsparse.go:290-370` `eType, err := p.Next()` (counted) — for OpenMetrics this re-runs the parser over the remaining scrape to find the `_created` line.
11. **AppenderV2 acquisition by the scrape loop.** `scrape/scrape.go:2218-2223` `return &scrapeLoopAppenderV2{scrapeLoop: sl, AppenderV2: sl.appendableV2.AppenderV2(sl.appenderCtx)}` *(checkpoint)*.
12. **Relabel, limit checks, and Append.** `scrape/scrape_append_v2.go:496` `ref, err = app.Append(ref, lset, st, t, val, h, fh, appOpts)` *(checkpoint)*. The checkpoint records that target labels and metric relabeling run before this call at `scrape/scrape_append_v2.go:272-290` *(checkpoint, no verbatim quote available)*.
13. **Storage interface accepts the sample.** `storage/interface_append.go:184-219` `Append(ref SeriesRef, ls labels.Labels, st, t int64, v float64, h *histogram.Histogram, fh *histogram.FloatHistogram, opts AppendV2Options) (SeriesRef, error)` *(checkpoint)*.
14. **Fanout to the primary (local) storage.** `storage/fanout.go:337-357` `ref, err := f.primary.Append(ref, l, st, t, v, h, fh, opts)` *(checkpoint)*.
15. **TSDB head.** Out of scope by mission instruction. The checkpoint also records that a committed appender is single-use (`storage/interface_append.go:254-267`, checkpoint invariant (e), no verbatim quote).

The scrape loop passes a cached `SeriesRef` (`ref`) into `Append` when it already knows the series; the cache itself lives in the omitted `scrape/` files (inference from the quoted call signature).

---

## 2. Where metric name, label value or timestamp is trusted without validation

### Metric name

- `model/textparse/promparse.go:287-323` `p.builder.Add(labels.MetricName, metricName)` (counted) — the Prometheus text parser copies the exposed metric name into the label set without validating it.
- `model/textparse/protobufparse.go:446-451` `if !model.UTF8Validation.IsValidMetricName(name) {` (counted) — the protobuf path validates only the metric-family name, not individual label names/values.
- `model/relabel/relabel.go:406-411` `if !cfg.NameValidationScheme.IsValidLabelName(target) {` (counted) — a regex-expanded target label name is checked, but on failure the code just `break`s: the replacement is silently skipped, the sample is neither dropped nor reported.
- `model/labels/labels_common.go:117-133` `func (ls Labels) IsValid(validationScheme model.ValidationScheme) bool {` (counted) — validation is an opt-in method; its call sites in `scrape/` are not in this working set (not found here).
- `model/labels/labels_common.go:187-202` `if v == "" {` (counted) — `Builder.Set` treats an empty value as deletion, so a relabel rule with empty replacement silently deletes a label, including `__name__`.

### Label values

- `model/textparse/promparse.go:503-505` `if !utf8.Valid(p.l.buf()) {` (counted) — Prometheus text: only UTF-8 validity is enforced.
- `model/textparse/openmetricsparse.go:681-683` `if !utf8.Valid(p.l.buf()) {` (counted) — same for OpenMetrics.
- `model/relabel/relabel.go:410-411` `res := cfg.Regex.ExpandString([]byte{}, cfg.Replacement, val, indexes)` (counted) followed by `setLabel`; replacement values are not validated at all, only target names were checked at config time.
- `model/textparse/openmetricsparse.go:775-782` `f, err := strconv.ParseFloat(v, 64)` … `return v` (counted) — `le`/`quantile` values that fail to parse are kept verbatim.
- `model/textparse/nhcbparse.go:315-321` `le, err := strconv.ParseFloat(lset.Get(labels.BucketLabel), 64)` / `if err == nil && !math.IsNaN(le) {` (counted) — an unparseable or NaN bucket boundary is silently ignored.
- `model/exemplar/exemplar.go:18-22` `const ExemplarMaxLabelSetLength = 128` (counted) — the OpenMetrics limit is defined, but I did not find it enforced in the parsers present in this working set; enforcement may live in the omitted scrape code (not found here).

### Timestamps

- `model/textparse/promparse.go:541-545` `if p.ts, err = strconv.ParseInt(yoloString(p.l.buf()), 10, 64); err != nil {` (counted) — any int64 is accepted, no range/ordering check.
- `model/textparse/openmetricsparse.go:740-743` `if math.IsNaN(ts) || math.IsInf(ts, 0) {` … `p.ts = int64(ts * 1000)` (counted) — NaN/Inf rejected, but seconds→milliseconds conversion is unchecked.
- `model/textparse/openmetricsparse.go:618-621` `if math.IsNaN(ts) || math.IsInf(ts, 0) {` … `p.exemplarTs = int64(ts * 1000)` (counted) — same for exemplar timestamps.
- `model/textparse/protobufparse.go:163-175` `// TODO(beorn7): We assume here that ts==0 means no timestamp.` (counted) — timestamp 0 is ambiguous in protobuf.
- `model/textparse/protobufparse.go:415-418` `return st.GetSeconds()*1e3 + int64(st.GetNanos())/1e6` (counted), with the comment “without validation” immediately above it.
- `model/timestamp/timestamp.go:31-34` `return int64(math.Round(ts * 1000))` (counted) — the shared float-seconds→milliseconds conversion has no bounds check.
- `model/value/value.go:31-34` `return math.Float64bits(v) == StaleNaN` (counted) — staleness is encoded as a trusted sentinel NaN in the sample value.

### Histogram structure

- `model/histogram/convert.go:123-127` `if h.Validate() != nil {` (counted) — NHCB conversion is one of the few paths that validates a histogram before using it.
- `model/textparse/nhcbparse.go:383-409` `h, fh, err := p.tempNHCB.Convert()` (counted) — conversion errors are handled by falling back to the classic series, not by surfacing an error to the scrape.

---

## 3. Every reason a sample can be dropped, rejected or delayed

### A. Whole-scrape failure (all samples of that scrape lost; checkpoint invariant (b) says rollback + stale markers)

- HTTP/transport error or non-2xx status: `scrape/scrape.go:855-873` *(checkpoint)*.
- Body read error or body-size limit: `scrape/scrape.go:875-939` *(checkpoint)*.
- Blank/unsupported Content-Type and no `fallback_scrape_protocol`: `model/textparse/interface.go:139-144` `received unsupported Content-Type %q and no fallback_scrape_protocol specified for target` (counted).
- OpenMetrics 2.0 Content-Type without the `openmetrics2` feature flag and no fallback: `model/textparse/interface.go:124-131` `but the openmetrics2 feature flag is not enabled` (counted).
- Parser syntax error (e.g. missing value): `model/textparse/promparse.go:526-528` `return EntryInvalid, p.parseError("expected value after metric", t)` (counted).
- Missing `# EOF` in OpenMetrics: `model/textparse/openmetricsparse.go:464-465` `return EntryInvalid, errors.New("data does not end with # EOF")` (counted).
- Invalid UTF-8 label value: `model/textparse/promparse.go:503-505` (counted).
- Invalid timestamp (NaN/Inf) in text formats: `model/textparse/openmetricsparse.go:740-742` (counted).
- Invalid metric-family name, help text or metric type in protobuf: `model/textparse/protobufparse.go:446-451` (counted).
- Bad exemplar timestamp: `model/textparse/openmetricsparse.go:618-620` (counted).
- Exceeded sample limit / label limits / native-histogram bucket limit: limits exist at `config/config.go:844-867` (counted); the rollback and stale-marker handling is recorded by the checkpoint at `scrape/scrape.go:2301-2321` and `scrape/scrape.go:2362-2373` *(checkpoint, no verbatim quote available)*.
- Scrape timeout: the per-job timeout is the `ScrapeTimeout` field, `config/config.go:812-814` `ScrapeTimeout model.Duration` (counted); the context cancellation itself is in the omitted scrape code (inference).

### B. Per-sample rejection (scrape continues; the checkpoint records this at `scrape/scrape.go:574-585` (checkpoint invariant (c), no quote))

- Metric relabel `drop` or failed `keep`: `model/relabel/relabel.go:376-384` `case Drop:` / `return false` (counted).
- Out-of-bounds timestamp: `scrape/target.go:534-540` `return 0, storage.ErrOutOfBounds` *(checkpoint)*.
- Out-of-order or duplicate-timestamp samples: the checkpoint names these as per-sample errors that do not fail the scrape (`scrape/scrape.go:574-585`, checkpoint invariant (c)); the concrete error values are in the omitted storage/scrape files.
- Exemplar out of order and start-timestamp-zero-sample errors: checkpoint invariant (d) says these never fail the scrape *(checkpoint)*.
- Invalid relabel target name: `model/relabel/relabel.go:406-409` (counted) — the mutation is skipped, not the sample.
- NHCB conversion failure: `model/textparse/nhcbparse.go:401-403` `p.state = stateStart` (counted) — the collated classic series are passed through only if classic histograms are kept, otherwise they are effectively dropped.
- NHCB bucket with a bad `le`: `model/textparse/nhcbparse.go:315-321` (counted).
- Empty label value deletes the label: `model/labels/labels_common.go:187-202` (counted).
- Appender not ready (storage still opening): `notReadyAppenderV2` returns `tsdb.ErrNotReady` in `cmd/prometheus/main.go` (inline; exact line not counted here).

### C. Delay

- Start-timestamp discovery re-parses the rest of the scrape for every sample: `model/textparse/openmetricsparse.go:314-333` `resetLexer := &openMetricsLexer{` / `p.ignoreExemplar = true` (counted).
- Scrape scheduling/alignment and timestamp adjustment: `--scrape.adjust-timestamps` / `--scrape.timestamp-tolerance` flags in `cmd/prometheus/main.go` (inline; line not counted).
- Discovery target updates are throttled by `--scrape.discovery-reload-interval` (`cmd/prometheus/main.go`, inline; line not counted).
- Remote-write queueing/backoff can hold samples: default queue knobs at `config/config.go:237-254` (counted). Whether enqueueing blocks the scrape loop is an inference (the `storage/remote` files are omitted).
- Exemplar buffer eviction: `config/config.go:271-278` `MaxExemplars: 100000` (counted) — oldest exemplars are displaced.

---

## 4. Limits and timeouts configured separately from the scrape loop

- `config/config.go:174-193` `ScrapeInterval: model.Duration(1 * time.Minute),` (counted) — global defaults: scrape interval 1m, scrape timeout 10s, evaluation interval 1m, plus native-histogram/classic-histogram/extra-metrics defaults.
- `config/config.go:517-534` `BodySizeLimit units.Base2Bytes` (counted, inside `GlobalConfig`) — global body size, sample, target, label, label-name-length and label-value-length limits; 0 means no limit.
- `config/config.go:535-537` `KeepDroppedTargets uint` (counted) — cap on retained dropped targets.
- `config/config.go:800-814` `type ScrapeConfig struct {` (counted) — per-job scrape interval and timeout, capped by the global timeout.
- `config/config.go:844-867` `SampleLimit uint` (counted) — per-job body size, sample, target, label, label-name/value length, native-histogram bucket limit and minimum bucket factor.
- `config/config.go:587-606` `PrometheusProto: "application/vnd.google.protobuf;proto=io.prometheus.client.MetricFamily;encoding=delimited",` (counted) — protocol/Content-Type table used for negotiation.
- `config/config.go:629-645` `return errors.New("scrape_protocols cannot be empty")` (counted) — scrape protocol list validation (empty, duplicate, unknown).
- `config/config.go:215-221` `Timeout: model.Duration(10 * time.Second),` (counted) — Alertmanager notification timeout.
- `config/config.go:228-235` `RemoteTimeout: model.Duration(30 * time.Second),` (counted) — remote write timeout.
- `config/config.go:237-254` `BatchSendDeadline: model.Duration(5 * time.Second),` (counted) — remote write queue: 50 max shards, 1 min shard, 2000 samples/send, 10000 capacity, 5s batch deadline, 30ms/5s backoff.
- `config/config.go:256-261` `SendInterval: model.Duration(1 * time.Minute),` (counted) — metadata send interval and batch size.
- `config/config.go:263-269` `RemoteTimeout: model.Duration(1 * time.Minute),` (counted) — remote read timeout and 50 MB chunked read limit default.
- `config/config.go:271-278` `MaxExemplars: 100000,` (counted) — exemplar storage capacity.
- `config/config.go:289-290` `DefaultTSDBRetentionConfig TSDBRetentionConfig` (counted) — TSDB retention is configured separately too (storage is out of scope).
- Command-line knobs in `cmd/prometheus/main.go` (inline, lines not counted): `--web.read-timeout=5m`, `--storage.remote.flush-deadline=1m`, `--query.timeout=2m`, `--query.lookback-delta=5m`, `--query.max-concurrency=20`, `--query.max-samples=50000000`, `--rules.alert.resend-delay=1m`, `--alertmanager.notification-queue-capacity=10000`, `--alertmanager.notification-batch-size=256`, `--scrape.timestamp-tolerance=2ms`, `--scrape.adjust-timestamps`, `--scrape.discovery-reload-interval=5s`, `--web.max-connections=512`, `--web.max-notifications-subscribers=16`, `--storage.remote.read-concurrent-limit=10`, `--storage.remote.read-sample-limit=50000000`, `--storage.remote.read-max-bytes-in-frame=1048576`.

---

## 5. Gaps and inferences

- **Could not read:** `scrape/scrape.go`, `scrape/scrape_append_v2.go`, `scrape/target.go`, `scrape/manager.go`, `storage/interface_append.go`, `storage/fanout.go`, `storage/remote/`, `util/convertnhcb/` are omitted from this working set; they are known only through CHECKPOINT.md, whose line anchors are self-described as best-effort.
- **Could not anchor:** `cmd/prometheus/main.go` (2,433 lines) and `config/config.go` beyond the counted regions (`config/config.go` was counted only up to `ScrapeConfig` at ~line 894); CLI flags are therefore named without `path:line`.
- **No verbatim quote available** in the checkpoint for invariants (a)–(e) and for `scrape/scrape.go:574-585`, `2301-2321`, `2362-2373`; I recorded them as checkpoint claims rather than fabricating quotes.
- **Inferences** are explicitly labeled where they occur (cached `SeriesRef`; remote-write enqueue blocking; scrape-timeout cancellation).
- **Not found here:** enforcement of `ExemplarMaxLabelSetLength`; call sites of `labels.IsValid` in the scrape path; TSDB-side validation (out of scope).
- **Change needed:** none. The mission is read-only; no patch plan is required.