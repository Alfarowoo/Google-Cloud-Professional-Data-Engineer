# Streaming & Real-Time — 25+ Interview Questions

> Event-driven architectures, Pub/Sub, Dataflow, exactly-once, state management.

---

## Event-Driven Architecture

### Q1: What is event-driven architecture? How does it differ from request-driven?

**Answer**: In event-driven architecture (EDA), components communicate by producing and consuming events asynchronously. In request-driven architecture, components make synchronous calls (HTTP/RPC) and wait for responses.

| Aspect | Request-Driven | Event-Driven |
|--------|----------------|--------------|
| Coupling | Tight (caller knows callee) | Loose (producer doesn't know consumers) |
| Latency | Synchronous (blocking) | Asynchronous (non-blocking) |
| Resilience | Cascading failures | Isolated (consumer failure doesn't affect producer) |
| Scaling | Vertical + load balancer | Horizontal (each consumer independently) |
| Observability | Request tracing | Event tracing |

**GCP example**: A user signs up → publishes `UserCreated` event to Pub/Sub → Email service, Analytics service, and CRM service each consume independently.

---

### Q2: What are the key patterns in event-driven architecture?

**Answer**:

1. **Event Notification**: Simple event telling consumers something happened
   ```
   OrderPlaced → {order_id, customer_id, timestamp}
   ```

2. **Event-Carried State Transfer**: Event contains enough data for consumers to process without additional lookups
   ```
   OrderPlaced → {order_id, customer_id, items[], total, shipping_address, timestamp}
   ```

3. **Event Sourcing**: Events are the source of truth. Current state is derived by replaying events.
   ```
   AccountCreated → MoneyDeposited → MoneyWithdrawn → MoneyDeposited
   ```

4. **CQRS** (Command Query Responsibility Segregation): Separate write (command) and read (query) models.
   ```
   Commands → Write model (event store)
   Queries → Read model (materialized view from events)
   ```

5. **Saga**: Distributed transaction pattern using events for compensation.
   ```
   OrderCreated → PaymentProcessed → InventoryReserved → ShipmentCreated
                                               ↓ (on failure)
                                     InventoryReleased → PaymentRefunded → OrderCancelled
   ```

---

## Pub/Sub Deep Dive

### Q3: Explain Pub/Sub push vs pull in detail. When would you use StreamingPull?

**Answer**:

| Mode | Mechanism | Use Case | Pros | Cons |
|------|-----------|----------|------|------|
| **Push** | Server POSTs to HTTPS endpoint | Webhooks, Cloud Functions triggers | Simple setup, no polling | Need public endpoint, less backpressure control |
| **Pull** | Client calls `Pull()` | Batch processing, custom subscribers | Full control, backpressure, private endpoints | More complex, needs polling logic |
| **StreamingPull** | Bidirectional gRPC stream | Dataflow (default), high-throughput | Low latency, efficient, flow control | Requires gRPC support, resource-heavy |

**Dataflow always uses StreamingPull** — it's the most efficient way to consume Pub/Sub messages at scale.

---

### Q4: How does Pub/Sub achieve high throughput and low latency?

**Answer**:

- **Global infrastructure**: Pub/Sub runs on Google's global network with regional endpoints
- **Horizontal scaling**: Each topic is partitioned across many backend servers
- **StreamingPull**: Persistent gRPC connection eliminates per-request overhead
- **Batching**: Client libraries batch publish/subscribe operations
- **Flow control**: Adaptive batching based on system load
- **At-least-once with dedup**: Simple delivery model, deduplication via message IDs

**Performance numbers**:
- Publish latency: < 100ms P99 for regional topics
- Throughput: Millions of messages/second per topic (no hard limit)
- Subscription latency: < 200ms P99 for push (with configured endpoint)

---

### Q5: Explain Pub/Sub message lifecycle.

**Answer**:

1. **Publisher sends message** to topic
2. **Topic stores message** in regional persistent storage (multiple replicas)
3. **Message is retained** for configurable duration (up to 31 days)
4. **Subscription delivers message** to subscriber(s):
   - **Pull**: Subscriber calls `Pull()` → receives message → calls `Acknowledge()`
   - **Push**: Pub/Sub POSTs to subscriber endpoint → waits for 200/204/102 response
   - **StreamingPull**: Server pushes via gRPC stream → subscriber sends ack via stream
5. **Ack deadline**: Subscriber has configurable time (10–600s) to ack
6. **Redelivery**: Unacknowledged/nacked messages are redelivered (eventually — no max)
7. **Dead letter**: After `max_delivery_attempts` (5–100), message forwarded to DLQ
8. **Expiration**: After retention period, message is deleted

---

### Q6: How does Pub/Sub's exactly-once delivery work at the publisher side?

**Answer**:

**Publish-side exactly-once**:
1. Publisher assigns a unique `message_id` (or lets Pub/Sub generate one)
2. On connection failure, publisher retries with the same `message_id`
3. Pub/Sub deduplicates using the `message_id` within a configurable dedup window

**Client code**:
```python
from google.cloud import pubsub_v1

publisher = pubsub_v1.PublisherClient()
topic_path = publisher.topic_path(project_id, topic_id)

# Exactly-once publishing with unique message ID
future = publisher.publish(
    topic_path,
    data=b"Hello!",
    ordering_key="key1",
    message_id="unique-id-123"  # Client-generated unique ID
)
```

**Limitations**:
- Dedup window: approximately 10 minutes
- Only within the same region
- Requires `enable_exactly_once_delivery=True` on subscription

---

### Q7: Compare Pub/Sub ordering with Kafka partitioning.

| Aspect | Pub/Sub (ordering keys) | Kafka (partitions) |
|--------|------------------------|-------------------|
| Order guarantee | Per ordering key | Per partition (key → partition) |
| Max throughput per ordered stream | Limited (1 message at a time) | Configurable (more partitions = more throughput) |
| Scaling ordered streams | Add more ordering keys | Add more partitions (requires repartitioning) |
| Rebalancing | Automatic (no consumer groups) | Consumer group rebalancing |
| Best for | Simple ordering needs | High-throughput ordered processing |

**Key difference**: Pub/Sub ordering is simpler but throughput-limited per key. Kafka partitions are more configurable but require partition management.

---

## Dataflow / Beam

### Q8: Explain the Beam model: What problem does it solve?

**Answer**: The Beam model (also called the "Dataflow Model" paper) solves the problem of **unbounded data processing with correct, consistent results**.

**The four questions** of Beam:

| Question | Beam Concept | Example |
|----------|-------------|---------|
| **What** results are computed? | ParDo, Combine, aggregation | Sum of revenue |
| **Where** in event time? | Windowing | Per hour window |
| **When** to emit results? | Triggers + Watermark | On watermark, with early firings |
| **How** to refine results? | Accumulation mode | Discard or accumulate panes |

**Why it matters**: Previous streaming systems (Storm, early Spark) either couldn't handle event-time processing or had complex workarounds. Beam unified batch and streaming into one model.

---

### Q9: Explain the difference between event time and processing time.

| Concept | Definition | Example |
|---------|------------|---------|
| **Event time** | When the event actually happened (embedded timestamp) | User clicked button at 10:05 AM |
| **Processing time** | When the system processed the event | System processed at 10:07 AM (2 min delay) |
| **Ingestion time** | When the system received the event | Pub/Sub received at 10:06 AM |

**Why the distinction matters**:
- In perfect conditions, all three are equal
- In real systems: network delays, retries, batch processing, mobile offline, etc.
- Event-time-based processing gives correct results regardless of arrival order

---

### Q10: How does Dataflow handle late data? What is allowed lateness?

**Answer**:

**Late data** = data that arrives after the watermark has passed the window's end.

**Handling**:
1. **`withAllowedLateness(duration)`**: Configures how long Dataflow waits for late data after the window closes
2. **Late firing triggers**: Windows can fire again when late data arrives
3. **Side inputs for late data**: Route late data to a separate processing path

**Code example**:
```java
PCollection<KV<String, Long>> counts = words.apply(
    Window.<String>into(FixedWindows.of(Duration.standardMinutes(10)))
        .triggering(
            AfterWatermark.pastEndOfWindow()
                .withEarlyFirings(AfterProcessingTime.pastFirstElementInPane()
                    .plusDelayOf(Duration.standardMinutes(1)))
                .withLateFirings(AfterPane.elementCountAtLeast(1)))
        .withAllowedLateness(Duration.standardDays(2))
        .discardingFiredPanes());
```

**Tradeoffs**:
- Longer allowed lateness → more accurate results → more resource usage (state maintenance)
- Shorter allowed lateness → lower cost → less accurate for late-arriving data

---

### Q11: What are triggers and panes in Dataflow?

**Answer**:

**Trigger**: Defines when a window emits its aggregated results.

**Pane**: Each emission of a window's result.

**Trigger types**:
```python
import apache_beam as beam
from apache_beam.transforms import trigger

# Watermark trigger (on-time, default)
trigger.AfterWatermark()

# Processing time trigger
trigger.AfterProcessingTime(60)  # Every 60 seconds of processing time

# Element count trigger
trigger.AfterCount(1000)  # After 1000 elements

# Composite triggers
trigger.Repeatedly(
    trigger.AfterAny(
        trigger.AfterWatermark(),
        trigger.AfterProcessingTime(60)
    )
)
```

**Panes example** (1 hour window, early + on-time + late):
- 10:05 AM → Early pane: [5 elements]
- 10:06 AM → Early pane: [12 elements]
- 10:15 AM → Window closes (watermark passes) → On-time pane: [50 elements]
- 11:30 AM → Late data arrives → Late pane: [3 elements]

---

### Q12: How does Dataflow handle state? What is stateful processing?

**Answer**: Stateful processing allows a DoFn to maintain state across multiple elements.

**State types**:

| State Type | Description | Example |
|------------|-------------|---------|
| ValueState | Single value | Running count |
| ListState | Ordered list | Recent events |
| MapState | Key-value pairs | Lookup table |
| BagState | Unordered collection | Accumulated elements |
| SetState | Unique collection | Distinct values |
| CombiningState | Aggregated value with combiner | Sum, min, max |
| ReadModifyWriteState | Atomic read-modify-write | Increment counter |

**Stateful DoFn example**:
```python
import apache_beam as beam
from apache_beam.transforms import userstate as us

class StatefulCount(beam.DoFn):
    """Count elements per key with state."""
    
    COUNTER = us.CombiningValueStateSpec('counter', beam.coders.VarIntCoder(), sum)
    
    def process(self, element, counter=beam.DoFn.StateParam(COUNTER)):
        key, value = element
        current_count = counter.read() + 1
        counter.add(1)  # This is actually wrong for CombiningValueState - it auto-combines
        yield (key, current_count)
```

**Note**: CombiningValueState auto-combines (adds) on each write, so the above is illustrative. Use `ReadModifyWriteStateSpec` for manual control.

---

### Q13: Explain Dataflow timers.

**Answer**: Timers allow a DoFn to schedule work at a future event time or processing time.

**Use cases**:
- Flush buffered data after a timeout
- Expire stale state
- Schedule periodic heartbeats

**Timer types**:

```python
import apache_beam as beam
from apache_beam.transforms import timer
from apache_beam.transforms import userstate as us

class TimerExample(beam.DoFn):
    BUFFER = us.BagStateSpec('buffer', beam.coders.StrUtf8Coder())
    EXPIRY = timer.TimerSpec('expiry', timer.TimeDomain.EVENT_TIME)
    
    def process(self, element, buffer=beam.DoFn.StateParam(BUFFER),
                expiry=beam.DoFn.TimerParam(EXPIRY)):
        key, value = element
        buffer.add(value)
        # Set timer for 1 minute in event time
        expiry.set(key, timestamp=60)  # Not real API - illustrative
    
    @timer.OnTimer('expiry')
    def expiry_callback(self, buffer=beam.DoFn.StateParam(BUFFER)):
        # Flush buffered data
        values = list(buffer.read())
        buffer.clear()
        yield (key, values)
```

---

## Exactly-Once Semantics

### Q14: What is exactly-once processing and how does Dataflow achieve it?

**Answer**: Exactly-once processing ensures each input record contributes to the output exactly once, even in the presence of failures and retries.

**Dataflow's approach**:

1. **Checkpointing** (source-side): Dataflow tracks what data has been processed using source-side checkpoints (e.g., Pub/Sub snapshot positions)

2. **Deterministic processing**: Each transform produces the same output for the same input, even after failures

3. **Idempotent sinks**: BigQuery sink uses `insertId` for dedup; GCS sink uses unique file names

4. **State + commit protocol**: Uses commit-and-barrier pattern with distributed snapshots

5. **Runner v2 unified model**: Both batch and streaming use the same exactly-once mechanism

**Limitations**:
- Exactly-once to external systems requires idempotent writes
- Not all sinks support exactly-once (some require at-least-once + dedup on read)

---

### Q15: Compare at-least-once vs exactly-once semantics. When is each appropriate?

| Aspect | At-Least-Once | Exactly-Once |
|--------|---------------|--------------|
| Guarantee | Every message processed ≥ 1 time | Every message processed exactly 1 time |
| Duplicates | Possible | None |
| Performance | Faster (less overhead) | Slower (dedup state, coordination) |
| Complexity | Simple | Complex |
| Use cases | Metrics, monitoring, logging | Financial transactions, inventory |

**When to use at-least-once**:
- Idempotent consumers (e.g., upsert into DB)
- Metrics/lossy data where duplicates are acceptable
- High-throughput, low-latency requirements

**When to use exactly-once**:
- Financial transactions
- Inventory management
- Any operation that can't tolerate duplicates

---

## Backpressure

### Q16: Explain backpressure in streaming systems. How does Dataflow implement it?

**Answer**: Backpressure is a mechanism that prevents a fast producer from overwhelming a slow consumer.

**Dataflow implementation**:

1. **Pipeline stages are push-based**: Each stage pushes data to the next
2. **Bounded buffers**: Between stages, bounded buffers limit buffering
3. **Backpressure propagation**:
   - Downstream slow → buffer fills → upstream can't push → upstream slows down
   - This cascades all the way to the source
4. **Autoscaling**: Dataflow adds workers when backpressure is detected

**Signs of backpressure**:
- System lag increases
- Worker CPU/memory high
- Pipeline remains behind watermark

**Mitigation**:
- Increase `maxNumWorkers`
- Optimize transforms (esp. `GroupByKey`)
- Use Streaming Engine to move state off-worker

---

### Q17: What is system lag and data freshness in Dataflow monitoring?

**Answer**:

| Metric | Definition | Healthy Value |
|--------|------------|---------------|
| **System Lag** | Time between when data is received and when it starts processing | < 10 seconds |
| **Data Freshness** | Time since the most recent element was processed | Depends on watermark |
| **Watermark Age** | Gap between current time and watermark | Minutes (streaming) |
| **Backlog Bytes** | Unprocessed data size | Stable or decreasing |

**Monitoring recommendations**:
- Alert on system lag > 5 min
- Alert on data freshness increasing over 3 consecutive periods
- Watch backlog bytes: decreasing → healthy; increasing → problem

---

## State Management

### Q18: How does Dataflow manage pipeline state? What is the role of Streaming Engine?

**Answer**:

**Without Streaming Engine**:
- State stored on worker's local persistent disk
- When workers scale up/down, state must be shuffled (expensive)
- Disk failures cause state loss

**With Streaming Engine**:
- State and shuffle are managed by backend services (not on worker VMs)
- Workers are stateless — can be scaled rapidly
- State is persistent and backed by Colossus
- Checkpointing is faster (no disk snapshot)

**Best practice**: Enable Streaming Engine for all streaming pipelines with stateful operations.

---

### Q19: How do you handle large state in Dataflow streaming?

**Answer**:

**Challenges**:
- State growth over time (especially session windows)
- Hot keys with disproportionate state
- Memory pressure on workers

**Strategies**:

1. **State eviction with timers**: Set timers to expire old state
   ```python
   # Expire state after 24 hours of inactivity
   timer.set(86400)  # Processing-time timer
   ```

2. **Compaction**: Periodically merge/compact state

3. **State partitioning**: Use key salting for hot keys

4. **Side inputs**: Move reference data out of state

5. **Enable Streaming Engine**: Offloads state management

6. **Monitor state metrics**:
   - `MeanByteSize` per-key state
   - `Count` per-key state entries
   - Worker memory utilization

---

## Kafka vs Pub/Sub

### Q20: Compare Kafka and Pub/Sub for data engineering workloads.

| Aspect | Apache Kafka | Google Pub/Sub |
|--------|-------------|----------------|
| **Managed** | Self-managed or Confluent Cloud | Fully managed |
| **Scaling** | Add partitions (manual) | Automatic (no partitions exposed) |
| **Retention** | Configurable (time + size) | Up to 31 days (time only) |
| **Replay** | Offset-based (any point) | Snapshot-based (7-day retention) |
| **Exactly-once** | Transaction API | Per-region (2024+) |
| **Ordering** | Per partition | Per ordering key (slower, simpler) |
| **Throughput** | Up to millions/s (bottleneck = partitions) | Millions/s (no hard limit) |
| **Latency** | < 10ms (tuned) | < 100ms P99 |
| **Cross-region** | MirrorMaker 2.0 | Built-in (regional topics) |
| **Ops overhead** | High (ZooKeeper/KRaft, broker management) | None |
| **Schema registry** | Confluent Schema Registry | Built-in |
| **Client ecosystem** | Massive (Kafka Connect, Streams, ksqlDB) | Pub/Sub + Dataflow |

**When to choose Kafka**:
- You need offset-based replay
- Very high throughput with strict ordering per partition
- You already have Kafka expertise/infrastructure
- Need Kafka Connect ecosystem

**When to choose Pub/Sub**:
- You want zero ops (fully managed)
- GCP-native stack
- Simple ordering needs
- Variable throughput (auto-scales)

---

### Q21: How would you migrate from Kafka to Pub/Sub?

**Answer**:

**Strategy**:

1. **Parallel run**:
   - Run both Kafka and Pub/Sub in parallel
   - Publish to both (dual-write)
   - Validate data consistency

2. **Mirror connector**:
   - Deploy Kafka Connect Pub/Sub connector
   - Kafka source → Pub/Sub sink (real-time mirror)
   - Consumers switch to Pub/Sub one by one

3. **Switch consumers**:
   - Use Pub/Sub snapshots to catch up
   - Validate consumer output parity
   - Decommission old Kafka consumers

4. **Cut-over**:
   - Stop dual-write
   - Decommission Kafka

**Key considerations**:
- Ordering: Kafka partition → Pub/Sub ordering key
- Exactly-once: Kafka transaction → Pub/Sub exactly-once subscription
- Schema: Confluent Schema Registry → Pub/Sub schema

---

## Stream-Table Joins

### Q22: How do you implement stream-table joins in Dataflow?

**Answer**: Joining a stream (unbounded) with a table (bounded or slowly-changing) is a common pattern.

**Approach**:

1. **Side input** (for slowly-changing reference data):
```python
import apache_beam as beam

# Read reference data as side input
with beam.Pipeline() as pipeline:
    reference = (pipeline
        | 'ReadRef' >> beam.io.ReadFromBigQuery(
            query='SELECT customer_id, segment FROM dim_customer'))
    
    stream = (pipeline
        | 'ReadStream' >> beam.io.ReadFromPubSub(...)
        | 'ParseJson' >> beam.Map(json.loads))
    
    enriched = (stream
        | 'Enrich' >> beam.Map(
            lambda event, ref: {
                **event,
                'segment': ref.get(event['customer_id']),
            },
            ref=beam.pvalue.AsDict(reference)))
```

2. **SideInput with periodic refresh**:
```python
# Use GenerateSequence to periodically refresh side input
class PeriodicallyUpdatedSideInput(beam.DoFn):
    """Reload reference data every 5 minutes."""
    def process(self, ts, side_input):
        # side_input is auto-refreshed by pipeline
        yield process_with_ref(ts, side_input)
```

3. **CoGroupByKey** (for joining two streams):
```python
# Join two streams by key
enriched = ({
    'stream_a': stream_a,
    'stream_b': stream_b,
} | beam.CoGroupByKey()
  | beam.ParDo(JoinFn()))
```

---

### Q23: What is a streaming join? How do you handle late data in joins?

**Answer**: Streaming join combines two or more unbounded streams by a common key.

**Challenges**:
- One stream may be ahead/behind the other
- Late data on either side breaks the join
- State management (how long to wait for the other side?)

**Handling late data in joins**:

1. **Bounded join (windowing)**:
   ```python
   # Both streams in the same window
   windowed_a = stream_a | beam.WindowInto(FixedWindows(5 * 60))
   windowed_b = stream_b | beam.WindowInto(FixedWindows(5 * 60))
   
   joined = ({'a': windowed_a, 'b': windowed_b} | beam.CoGroupByKey())
   ```

2. **Interval join** (Flink has this natively; Dataflow uses state + timers):
   - Join records with keys that fall within a time interval

3. **Stateful join with timers**:
   - Buffer one side for a configurable interval
   - Flush unmatched records as "left/right only" after timeout

4. **Side input with lookup cache**:
   - Maintain a sliding window cache
   - New events look up the other side's cache

---

## CQRS and Event Sourcing

### Q24: Explain CQRS and Event Sourcing. When would you use them in a data platform?

**Answer**:

**CQRS** (Command Query Responsibility Segregation) separates read and write models.

```
Commands (writes) → Write model → Event store
Queries (reads)   → Read model  ← Materialized from events
```

**Event Sourcing**: Stores all state changes as events. Current state is the result of replaying events.

**When to use in a data platform**:
- **CQRS**: When read and write workloads have different requirements (e.g., writes need strict validation, reads need denormalization)
- **Event Sourcing**: When audit trail is critical (financial, compliance), when you need to reconstruct state at any point in time

**GCP implementation**:
```
Command → Cloud Run → Event → Pub/Sub → Dataflow → BigQuery (read model)
                    Event → Event Store (Cloud Storage, BigQuery)
```

**Tradeoffs**:
- + Full audit history
- + Temporal queries (state at any point)
- - Event schema evolution is hard
- - CQRS adds complexity (two code paths)
- - Event store can grow very large

---

### Q25: Design a streaming pipeline for real-time user activity analytics.

**Answer**:

**Requirements**:
- Track user actions (click, view, purchase) in real-time
- Dashboard with < 1 minute latency
- Hourly aggregated reports
- Historical data for ML models

**Architecture**:
```
User devices → Pub/Sub topic ('user_events')
    ↓
Dataflow streaming pipeline
    ├── Parse + validate
    ├── Dedup by event_id
    ├── Enrich with user segment (side input from BQ)
    ├── Window (1 min + 1 hour)
    └── Write to BigQuery
        ├── raw_events (bronze)
        ├── minutely_agg (silver)
        └── hourly_agg (gold)
            ↓
        Looker Studio dashboard
```

**Dataflow pipeline**:
```python
import apache_beam as beam
from apache_beam.options.pipeline_options import PipelineOptions
from apache_beam.transforms.window import FixedWindows, TimestampCombiner

def run_pipeline():
    options = PipelineOptions(
        streaming=True,
        project='my-project',
        region='us-central1',
    )
    
    with beam.Pipeline(options=options) as p:
        # Read from Pub/Sub
        events = (p
            | 'ReadFromPubSub' >> beam.io.ReadFromPubSub(
                subscription='projects/my-project/subscriptions/events-sub',
                with_attributes=True))
        
        # Parse JSON
        parsed = events | 'ParseJSON' >> beam.Map(lambda msg: json.loads(msg.data))
        
        # Dedup by event_id
        deduped = parsed | 'Dedup' >> beam.Distinct(key=lambda e: e['event_id'])
        
        # Side input: customer segments
        segments = (p
            | 'ReadSegments' >> beam.io.ReadFromBigQuery(
                query='SELECT customer_id, segment FROM dim_customer'))
        
        # Enrich
        enriched = (deduped
            | 'Enrich' >> beam.Map(
                lambda e, seg: {**e, 'segment': seg.get(e['customer_id'], 'unknown')},
                seg=beam.pvalue.AsDict(segments)))
        
        # Write raw to BQ
        enriched | 'WriteRaw' >> beam.io.WriteToBigQuery(
            table='raw_events',
            write_disposition='WRITE_APPEND',
            create_disposition='CREATE_IF_NEEDED')
        
        # Windowed aggregations
        windowed = (enriched
            | 'Window1Min' >> beam.WindowInto(FixedWindows(60))
            | 'CountByAction' >> beam.CombinePerKey(
                lambda events: {'count': len(events), 'users': len(set(e['user_id'] for e in events))}))
        
        windowed | 'WriteMinutelyAgg' >> beam.io.WriteToBigQuery('minutely_agg')
        
        # Hourly aggregations
        hourly = (enriched
            | 'Window1Hour' >> beam.WindowInto(FixedWindows(3600))
            | 'HourlyMetrics' >> beam.CombinePerKey(lambda events: compute_hourly(events)))
        
        hourly | 'WriteHourlyAgg' >> beam.io.WriteToBigQuery('hourly_agg')
```

**Key decisions**:
- Use Pub/Sub for ingestion (auto-scaling, durable)
- Dataflow for processing (unified batch/streaming, exactly-once)
- Side input for reference data (low-volume, slowly-changing)
- Multiple window durations for different time granularities
- BigQuery as serving layer (dashboards + ad-hoc queries)

**Scaling**:
- Pub/Sub auto-scales to any throughput
- Dataflow autoscaling (1 to N workers)
- BigQuery scales storage and compute independently
