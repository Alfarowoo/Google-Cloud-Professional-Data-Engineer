# Coding Challenges — 10 Python Data Engineering Problems

> Real-world coding problems with solutions, complexity analysis, and follow-up questions.

---

## Challenge 1: Efficient Data Pipeline with Error Handling

Implement a data pipeline processor that reads records, validates them, applies transformations, and handles errors gracefully.

### Problem Statement

Write a function `process_pipeline(input_records: list[dict]) -> dict` that:
1. Validates each record (required fields: `id`, `timestamp`, `value`)
2. Converts `timestamp` string to datetime
3. Filters out records where `value` is negative
4. Groups by date (YYYY-MM-DD)
5. Computes daily aggregates: count, sum, avg, min, max
6. Records errors (invalid records) for debugging

### Example

```python
input_records = [
    {"id": "1", "timestamp": "2024-01-01 10:00:00", "value": 100},
    {"id": "2", "timestamp": "2024-01-01 11:00:00", "value": 200},
    {"id": "3", "timestamp": "2024-01-02 10:00:00", "value": 150},
    {"id": "4", "timestamp": "invalid", "value": 50},      # Error: bad timestamp
    {"id": "5", "timestamp": "2024-01-01 12:00:00", "value": -10},  # Filtered: negative
    {"id": "6", "value": 75},  # Error: missing timestamp
]

result = process_pipeline(input_records)
# {
#     "aggregates": {
#         "2024-01-01": {"count": 2, "sum": 300, "avg": 150.0, "min": 100, "max": 200},
#         "2024-01-02": {"count": 1, "sum": 150, "avg": 150.0, "min": 150, "max": 150},
#     },
#     "errors": [
#         {"record": {"id": "4", "timestamp": "invalid", ...}, "reason": "Invalid timestamp"},
#         {"record": {"id": "6", "value": 75}, "reason": "Missing field: timestamp"},
#     ],
#     "filtered_count": 1,
# }
```

### Solution

```python
from datetime import datetime
from collections import defaultdict
import logging

logger = logging.getLogger(__name__)

def process_pipeline(input_records: list[dict]) -> dict:
    """Process records through validate → transform → aggregate pipeline."""
    
    errors = []
    valid_records = []
    filtered_count = 0
    
    REQUIRED_FIELDS = {'id', 'timestamp', 'value'}
    
    for record in input_records:
        # Step 1: Validate
        missing = REQUIRED_FIELDS - set(record.keys())
        if missing:
            errors.append({
                "record": record,
                "reason": f"Missing field(s): {', '.join(sorted(missing))}"
            })
            continue
        
        # Step 2: Transform timestamp
        try:
            parsed_dt = datetime.strptime(record['timestamp'], '%Y-%m-%d %H:%M:%S')
        except (ValueError, TypeError):
            errors.append({
                "record": record,
                "reason": f"Invalid timestamp: {record.get('timestamp')}"
            })
            continue
        
        # Step 3: Filter negative values
        value = record['value']
        if not isinstance(value, (int, float)) or value < 0:
            filtered_count += 1
            continue
        
        # Record is valid
        valid_records.append({
            'id': record['id'],
            'date': parsed_dt.strftime('%Y-%m-%d'),
            'value': float(value),
            'parsed_timestamp': parsed_dt,
        })
    
    # Step 4: Aggregate by date
    aggregates = defaultdict(lambda: {
        'count': 0, 'sum': 0.0, 'min': float('inf'), 'max': float('-inf')
    })
    
    for rec in valid_records:
        date = rec['date']
        agg = aggregates[date]
        agg['count'] += 1
        agg['sum'] += rec['value']
        agg['min'] = min(agg['min'], rec['value'])
        agg['max'] = max(agg['max'], rec['value'])
    
    # Compute averages and clean up
    result_aggregates = {}
    for date, agg in aggregates.items():
        result_aggregates[date] = {
            'count': agg['count'],
            'sum': round(agg['sum'], 2),
            'avg': round(agg['sum'] / agg['count'], 2),
            'min': agg['min'],
            'max': agg['max'],
        }
    
    return {
        'aggregates': result_aggregates,
        'errors': errors,
        'filtered_count': filtered_count,
    }
```

### Complexity Analysis
- **Time**: O(N) — single pass through records, O(1) per record
- **Space**: O(N) for valid records + O(D) for daily aggregates (D = number of distinct dates)

### Follow-up Questions
1. How would you handle 100M records? (Streaming processing, chunking)
2. How would you make this run in parallel? (Partition by date range)
3. How would you handle schema evolution? (Schema registry with versioning)
4. What if the records arrive out of order? (Use windowing and allowed lateness)

---

## Challenge 2: Windowed Aggregation Function

Implement a sliding window aggregation function for calculating moving averages.

### Problem Statement

Write a function `sliding_window_agg(values: list[float], window_size: int, agg_fn: callable) -> list` that:
1. Takes a list of values, window size, and an aggregation function
2. Returns the aggregate for each window
3. Handles edge cases (window at boundaries)
4. Supports stride (step between windows)

### Example

```python
values = [10, 20, 30, 40, 50]

# Moving sum with window 3, stride 1
sliding_window_agg(values, 3, sum)  
# [60, 90, 120]  (10+20+30, 20+30+40, 30+40+50)

# Moving average with window 2, stride 1
sliding_window_agg(values, 2, lambda x: sum(x)/len(x))
# [15.0, 25.0, 35.0, 45.0]

# With stride 2
sliding_window_agg(values, 3, sum, stride=2)
# [60, 120]  (windows: [10,20,30], [30,40,50])
```

### Solution

```python
from typing import Callable, List, TypeVar

T = TypeVar('T')
R = TypeVar('R')

def sliding_window_agg(
    values: List[T],
    window_size: int,
    agg_fn: Callable[[List[T]], R],
    stride: int = 1,
    padding: bool = False,
    pad_value: T = None
) -> List[R]:
    """
    Compute sliding window aggregation.
    
    Args:
        values: Input sequence
        window_size: Size of each window (must be >= 1)
        agg_fn: Aggregation function applied to each window
        stride: Steps between window starts (default 1)
        padding: If True, pad output to match input length
        pad_value: Value to use for padding
    Returns:
        List of aggregation results
    """
    if window_size < 1:
        raise ValueError("window_size must be >= 1")
    if stride < 1:
        raise ValueError("stride must be >= 1")
    if not values:
        return []
    
    n = len(values)
    result = []
    
    # Efficient sliding window approach (O(N))
    for i in range(0, n - window_size + 1, stride):
        window = values[i:i + window_size]
        result.append(agg_fn(window))
    
    # Padding for equal-length output
    if padding:
        expected_len = ((n - 1) // stride) + 1
        while len(result) < expected_len:
            result.append(pad_value)
    
    return result


# Optimized version for sum aggregations (O(N) regardless of window size)
def sliding_window_sum(values: List[float], window_size: int, stride: int = 1) -> List[float]:
    """Specialized O(N) sliding window sum using cumulative sum."""
    if window_size < 1 or not values:
        return []
    
    # Compute prefix sums
    prefix = [0]
    for v in values:
        prefix.append(prefix[-1] + v)
    
    result = []
    n = len(values)
    for i in range(0, n - window_size + 1, stride):
        window_sum = prefix[i + window_size] - prefix[i]
        result.append(window_sum)
    
    return result
```

### Complexity Analysis
- **Naive**: O(N × K) where K = window_size
- **Prefix sum optimization**: O(N + M) where M = number of windows
- **Space**: O(N) for prefix sum

### Follow-up Questions
1. How would you handle very large datasets that don't fit in memory? (Use generator/iterator)
2. How would you implement this in Beam/Dataflow? (`SlidingWindows` + `Combine`)
3. How would you handle time-based windows instead of count-based? (Event-time windows)

---

## Challenge 3: SCD Type 2 Merge Logic

Implement SCD Type 2 (slowly changing dimension) merge logic.

### Problem Statement

Write a function `merge_scd2(existing: list[dict], incoming: list[dict]) -> list[dict]` that:
1. Takes existing dimension records and incoming (updated) records
2. Implements SCD Type 2: expire old records, insert new versions
3. Each record has: `customer_id`, `name`, `city`, `effective_date`, `end_date`, `is_current`, `version`
4. An existing record expires when its attributes change (its `end_date` is set, `is_current` = False)
5. A new version is created with the new attributes

### Example

```python
existing = [
    {"customer_id": 1, "name": "Alice", "city": "SF", 
     "effective_date": "2023-01-01", "end_date": None, "is_current": True, "version": 1},
    {"customer_id": 2, "name": "Bob", "city": "NYC",
     "effective_date": "2023-01-01", "end_date": None, "is_current": True, "version": 1},
]

incoming = [
    {"customer_id": 1, "name": "Alice", "city": "LA", "effective_date": "2024-06-01"},
    {"customer_id": 3, "name": "Carol", "city": "CHI", "effective_date": "2024-06-01"},
]

result = merge_scd2(existing, incoming)
# Expected:
# Customer 1: old version expired (end_date=2024-06-01), new version inserted
# Customer 2: unchanged
# Customer 3: new record inserted
```

### Solution

```python
from copy import deepcopy
from datetime import date

def merge_scd2(existing: list[dict], incoming: list[dict]) -> list[dict]:
    """
    Merge incoming records into existing SCD Type 2 dimension.
    
    Args:
        existing: Current dimension records
        incoming: New/updated records with customer_id, effective_date, and attributes
        
    Returns:
        Updated dimension records
    """
    # Index existing by customer_id (only current records)
    current_by_id = {}
    expired_records = []
    
    for rec in existing:
        if rec['is_current']:
            current_by_id[rec['customer_id']] = rec
        else:
            expired_records.append(rec)
    
    result = expired_records  # Keep all expired records
    
    for new_rec in incoming:
        cid = new_rec['customer_id']
        effective_date = new_rec['effective_date']
        
        if cid in current_by_id:
            current = current_by_id[cid]
            
            # Check if attributes changed
            changed = any(
                current.get(k) != new_rec.get(k)
                for k in ['name', 'city']  # Tracked attributes
            )
            
            if changed:
                # Expire old record
                current['end_date'] = effective_date
                current['is_current'] = False
                result.append(current)
                
                # Insert new version
                new_version = {
                    'customer_id': cid,
                    'name': new_rec['name'],
                    'city': new_rec['city'],
                    'effective_date': effective_date,
                    'end_date': None,
                    'is_current': True,
                    'version': current['version'] + 1,
                }
                result.append(new_version)
                
                # Update lookup
                current_by_id[cid] = new_version
            else:
                # No change — keep existing
                result.append(current)
        else:
            # New customer
            new_record = {
                'customer_id': cid,
                'name': new_rec['name'],
                'city': new_rec['city'],
                'effective_date': effective_date,
                'end_date': None,
                'is_current': True,
                'version': 1,
            }
            result.append(new_record)
            current_by_id[cid] = new_record
    
    return result
```

### Complexity Analysis
- **Time**: O(E + I) — single pass over existing and incoming records
- **Space**: O(E + I) — may be O(1) additional if done in-place

### Follow-up Questions
1. How would you handle deletes? (Add `is_deleted` flag, SCD Type 2 for deletes too)
2. How would you optimize for high-frequency updates? (Batch updates, use MERGE in SQL)
3. How would you implement this in BigQuery SQL? (Use MERGE statement with multiple WHEN clauses)

---

## Challenge 4: Data Quality Validation Framework

Implement a data quality validation framework.

### Problem Statement

Write a class `DataQualityValidator` that:
1. Supports multiple check types: `not_null`, `unique`, `min`, `max`, `regex`, `in_range`, `custom`
2. Each check applies to a specific column
3. Validator returns a report with: total rows, passed, failed, error details
4. Supports cross-column validation (e.g., field A > field B)

### Example

```python
validator = DataQualityValidator()

validator.add_check(NotNullCheck('customer_id'))
validator.add_check(UniqueCheck('order_id'))
validator.add_check(RangeCheck('amount', min=0, max=10000))
validator.add_check(RegexCheck('email', r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'))
validator.add_check(CrossFieldCheck('end_date', '>', 'start_date'))

data = [
    {"customer_id": 1, "order_id": "A1", "amount": 100, "email": "a@b.com", 
     "start_date": "2024-01-01", "end_date": "2024-01-05"},
    {"customer_id": 2, "order_id": "A2", "amount": -5, "email": "invalid",
     "start_date": "2024-01-01", "end_date": "2024-01-05"},
    {"customer_id": None, "order_id": "A1", "amount": 15000, "email": "c@d.com",
     "start_date": "2024-01-10", "end_date": "2024-01-05"},  # end before start!
]

report = validator.validate(data)
```

### Solution

```python
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Callable
import re
from dataclasses import dataclass, field


@dataclass
class ValidationResult:
    """Result of a single validation check."""
    check_name: str
    column: str
    total: int
    passed: int
    failed: int
    errors: List[Dict] = field(default_factory=list)


@dataclass
class ValidationReport:
    """Complete validation report."""
    total_rows: int
    results: List[ValidationResult]
    
    @property
    def overall_passed(self) -> bool:
        """True if all checks passed."""
        return all(r.failed == 0 for r in self.results)
    
    @property
    def pass_rate(self) -> float:
        """Overall pass rate across all checks."""
        if not self.results:
            return 1.0
        total_passed = sum(r.passed for r in self.results)
        total_checks = sum(r.total for r in self.results)
        return total_passed / total_checks if total_checks > 0 else 1.0


class ValidationCheck(ABC):
    """Base class for validation checks."""
    
    def __init__(self, column: str, name: Optional[str] = None):
        self.column = column
        self.name = name or f"{self.__class__.__name__}({column})"
    
    @abstractmethod
    def validate_row(self, row: Dict, row_idx: int) -> Optional[str]:
        """Return error message if invalid, None if valid."""
        pass


class NotNullCheck(ValidationCheck):
    def validate_row(self, row: Dict, row_idx: int) -> Optional[str]:
        value = row.get(self.column)
        if value is None:
            return f"Row {row_idx}: {self.column} is null"
        return None


class UniqueCheck(ValidationCheck):
    def __init__(self, column: str):
        super().__init__(column)
        self.seen = set()
    
    def validate_row(self, row: Dict, row_idx: int) -> Optional[str]:
        value = row.get(self.column)
        if value in self.seen:
            return f"Row {row_idx}: Duplicate {self.column} = {value}"
        self.seen.add(value)
        return None


class RangeCheck(ValidationCheck):
    def __init__(self, column: str, min_val: Optional[float] = None, 
                 max_val: Optional[float] = None):
        super().__init__(column)
        self.min_val = min_val
        self.max_val = max_val
    
    def validate_row(self, row: Dict, row_idx: int) -> Optional[str]:
        value = row.get(self.column)
        if value is None:
            return None  # Null handled by NotNullCheck
        
        if self.min_val is not None and value < self.min_val:
            return f"Row {row_idx}: {self.column} = {value} < min {self.min_val}"
        if self.max_val is not None and value > self.max_val:
            return f"Row {row_idx}: {self.column} = {value} > max {self.max_val}"
        return None


class RegexCheck(ValidationCheck):
    def __init__(self, column: str, pattern: str):
        super().__init__(column)
        self.pattern = re.compile(pattern)
    
    def validate_row(self, row: Dict, row_idx: int) -> Optional[str]:
        value = row.get(self.column)
        if value is None:
            return None
        if not self.pattern.match(str(value)):
            return f"Row {row_idx}: {self.column} = '{value}' doesn't match pattern"
        return None


class CrossFieldCheck(ValidationCheck):
    def __init__(self, column_a: str, operator: str, column_b: str):
        super().__init__(f"{column_a} {operator} {column_b}")
        self.column_a = column_a
        self.operator = operator
        self.column_b = column_b
    
    def validate_row(self, row: Dict, row_idx: int) -> Optional[str]:
        val_a = row.get(self.column_a)
        val_b = row.get(self.column_b)
        
        if val_a is None or val_b is None:
            return None
        
        ops = {
            '>': lambda a, b: a > b,
            '<': lambda a, b: a < b,
            '>=': lambda a, b: a >= b,
            '<=': lambda a, b: a <= b,
            '==': lambda a, b: a == b,
            '!=': lambda a, b: a != b,
        }
        
        check = ops.get(self.operator)
        if check and not check(val_a, val_b):
            return (f"Row {row_idx}: {self.column_a} = {val_a} "
                    f"is not {self.operator} {self.column_b} = {val_b}")
        return None


class DataQualityValidator:
    """Data quality validation framework."""
    
    def __init__(self):
        self.checks: List[ValidationCheck] = []
    
    def add_check(self, check: ValidationCheck):
        self.checks.append(check)
    
    def validate(self, data: List[Dict]) -> ValidationReport:
        results = []
        
        for check in self.checks:
            check_result = ValidationResult(
                check_name=check.name,
                column=check.column,
                total=len(data),
                passed=0,
                failed=0,
            )
            
            for idx, row in enumerate(data):
                error = check.validate_row(row, idx)
                if error:
                    check_result.failed += 1
                    check_result.errors.append({
                        'row_idx': idx,
                        'message': error,
                        'row': row,
                    })
                else:
                    check_result.passed += 1
            
            results.append(check_result)
        
        return ValidationReport(total_rows=len(data), results=results)
```

### Complexity Analysis
- **Time**: O(C × R) where C = number of checks, R = number of rows
- **Space**: O(E) where E = number of errors (worst case O(C × R))

### Follow-up Questions
1. How would you make this work with streaming data? (Per-event validation, accumulation)
2. How would you handle schema evolution? (Dynamic check generation from schema)
3. How would you implement threshold-based alerts? (Pass rate below threshold → alert)

---

## Challenge 5: Exponential Backoff Retry

Implement an exponential backoff retry decorator for API calls.

### Problem Statement

Write a decorator `@retry` that:
1. Retries a function up to `max_retries` times on specified exceptions
2. Uses exponential backoff (wait time doubles each retry)
3. Adds jitter (random variation in wait time)
4. Respects `max_delay` cap
5. Logs retry attempts

### Example

```python
@retry(max_retries=3, backoff_factor=2, exceptions=(ConnectionError, TimeoutError), 
       max_delay=60, jitter=True)
def fetch_data(url):
    response = api_call(url)
    return response.json()
```

### Solution

```python
import functools
import random
import time
import logging
from typing import Callable, Tuple, Type, Optional, Union

logger = logging.getLogger(__name__)


def retry(
    max_retries: int = 3,
    backoff_factor: Union[int, float] = 2,
    exceptions: Tuple[Type[Exception], ...] = (Exception,),
    max_delay: Union[int, float] = 60,
    jitter: bool = True,
    jitter_max: Union[int, float] = 1.0,
    on_retry: Optional[Callable] = None,
):
    """
    Decorator that retries a function with exponential backoff.
    
    Args:
        max_retries: Maximum number of retry attempts
        backoff_factor: Multiplier for delay (doubles each retry)
        exceptions: Tuple of exception types to catch and retry
        max_delay: Maximum delay between retries (in seconds)
        jitter: Add random jitter to delay
        on_retry: Optional callback (attempt, delay, exception)
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            
            for attempt in range(max_retries + 1):  # Initial attempt + retries
                try:
                    return func(*args, **kwargs)
                    
                except exceptions as e:
                    last_exception = e
                    
                    if attempt < max_retries:
                        # Calculate delay with exponential backoff
                        delay = backoff_factor ** attempt  # 1, 2, 4, 8, 16...
                        
                        # Apply jitter
                        if jitter:
                            delay += random.uniform(0, jitter_max)
                        
                        # Apply max delay cap
                        delay = min(delay, max_delay)
                        
                        logger.warning(
                            f"Attempt {attempt + 1}/{max_retries + 1} failed: {e}. "
                            f"Retrying in {delay:.2f}s..."
                        )
                        
                        if on_retry:
                            on_retry(attempt + 1, delay, e)
                        
                        time.sleep(delay)
                    else:
                        logger.error(
                            f"All {max_retries + 1} attempts failed. "
                            f"Last error: {e}"
                        )
            
            # All retries exhausted
            raise last_exception
        
        return wrapper
    
    return decorator


# Usage with configurable exceptions
@retry(
    max_retries=5,
    backoff_factor=2,
    exceptions=(ConnectionError, TimeoutError, HTTPError),
    max_delay=30,
    jitter=True,
    on_retry=lambda attempt, delay, err: print(
        f"Retry {attempt} in {delay:.1f}s due to {err}"
    )
)
def fetch_bigquery_data(query):
    from google.cloud import bigquery
    client = bigquery.Client()
    return client.query(query).to_dataframe()


# Explicit usage without decorator
def retry_with_backoff(func, max_retries=3, backoff_factor=2, jitter=True):
    """Retry a callable with exponential backoff."""
    last_exception = None
    
    for attempt in range(max_retries + 1):
        try:
            return func()
        except Exception as e:
            last_exception = e
            if attempt < max_retries:
                delay = min(backoff_factor ** attempt + 
                          (random.uniform(0, 1) if jitter else 0), 60)
                logger.warning(f"Retrying in {delay:.2f}s...")
                time.sleep(delay)
    
    raise last_exception


# Context manager version
class retryable:
    """Context manager for retryable operations."""
    
    def __init__(self, max_retries=3, backoff_factor=2, exceptions=(Exception,)):
        self.max_retries = max_retries
        self.backoff_factor = backoff_factor
        self.exceptions = exceptions
        self.attempt = 0
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None:
            return False
        
        if not issubclass(exc_type, self.exceptions):
            return False  # Don't retry unexpected exceptions
        
        self.attempt += 1
        if self.attempt <= self.max_retries:
            delay = min(2 ** self.attempt + random.uniform(0, 1), 60)
            logger.warning(f"Retry {self.attempt}/{self.max_retries} in {delay:.2f}s...")
            time.sleep(delay)
            return True  # Suppress exception (retries)
        
        return False  # Don't suppress on last attempt
```

### Complexity Analysis
- **Time**: O(max_retries × original function time) — each retry runs the function
- **Space**: O(1)

### Follow-up Questions
1. How would you handle rate limiting (429 responses)? (Check Retry-After header)
2. How would you implement circuit breaker pattern? (Fail fast after threshold failures)
3. How would you handle retries across a distributed system? (Store retry state in Redis)

---

## Challenge 6: Simple Feature Store

Implement a lightweight feature store with point-in-time correctness.

### Problem Statement

Write a class `FeatureStore` that:
1. Stores features by entity (e.g., customer_id) and timestamp
2. Supports point-in-time query: get features as of a specific timestamp
3. Supports batch registration of new features
4. Warns if querying future data

### Example

```python
store = FeatureStore()

store.register_features([
    {"customer_id": 1, "timestamp": "2024-01-01", "total_spend_7d": 500, "order_count_7d": 3},
    {"customer_id": 1, "timestamp": "2024-01-08", "total_spend_7d": 750, "order_count_7d": 5},
    {"customer_id": 2, "timestamp": "2024-01-01", "total_spend_7d": 200, "order_count_7d": 1},
])

# Get features as of a specific time
result = store.get_features(customer_id=1, as_of="2024-01-05")
# {"total_spend_7d": 500, "order_count_7d": 3}  (most recent before Jan 5)

result = store.get_features(customer_id=1, as_of="2024-01-10")
# {"total_spend_7d": 750, "order_count_7d": 5}  (most recent before Jan 10)

# Future query warning
result = store.get_features(customer_id=1, as_of="2099-01-01")
# Warning: as_of timestamp is in the future relative to registered features
```

### Solution

```python
from datetime import datetime
from typing import Any, Dict, List, Optional
from collections import defaultdict
import bisect
import logging

logger = logging.getLogger(__name__)


class FeatureStore:
    """
    Lightweight feature store with point-in-time correctness.
    
    Features are stored per-entity with timestamps. Queries return
    the most recent feature values before the query timestamp.
    """
    
    def __init__(self):
        # {entity_id: [(timestamp, features_dict), ...]}
        self._features: Dict[Any, List] = defaultdict(list)
    
    def _parse_date(self, date_str: str) -> datetime:
        """Parse date string to datetime."""
        if isinstance(date_str, datetime):
            return date_str
        if isinstance(date_str, str):
            if ' ' in date_str:
                return datetime.strptime(date_str, '%Y-%m-%d %H:%M:%S')
            return datetime.strptime(date_str, '%Y-%m-%d')
        if isinstance(date_str, (int, float)):
            return datetime.fromtimestamp(date_str)
        return date_str
    
    def register_features(self, feature_records: List[Dict]):
        """
        Register (or update) features for entities.
        
        Args:
            feature_records: List of dicts with 'customer_id', 'timestamp', 
                           and feature key-value pairs
        """
        for record in feature_records:
            entity_id = record.get('customer_id')
            timestamp = self._parse_date(record['timestamp'])
            
            # Extract feature values (everything except entity_id and timestamp)
            features = {
                k: v for k, v in record.items() 
                if k not in ('customer_id', 'timestamp')
            }
            
            # Insert sorted by timestamp
            lst = self._features[entity_id]
            entry = (timestamp, features)
            
            # Maintain sort order (insertion in sorted position)
            pos = bisect.bisect_left(lst, entry, key=lambda x: x[0])
            lst.insert(pos, entry)
    
    def get_features(self, customer_id: Any, as_of: str) -> Dict[str, Any]:
        """
        Get the most recent feature values as of the given timestamp.
        
        Returns the feature values that were valid as of `as_of`.
        This prevents data leakage (future data) in training.
        
        Args:
            customer_id: Entity identifier
            as_of: Timestamp string (point-in-time query)
            
        Returns:
            Dict of feature values, or empty dict if no features found
        """
        as_of_dt = self._parse_date(as_of)
        entries = self._features.get(customer_id, [])
        
        if not entries:
            return {}
        
        # Check for future queries (data leakage risk)
        latest_entry_time = max(t for t, _ in entries)
        if as_of_dt > latest_entry_time:
            logger.warning(
                f"Query time {as_of_dt} is later than latest feature time "
                f"{latest_entry_time} for customer {customer_id}. "
                f"Features may be stale."
            )
        
        # Find the most recent entry <= as_of
        # Binary search for insertion point
        pos = bisect.bisect_right(entries, as_of_dt, key=lambda x: x[0])
        
        if pos == 0:
            # All entries are after as_of — no valid features
            return {}
        
        # pos is the first entry > as_of, so pos-1 is the last entry <= as_of
        return dict(entries[pos - 1][1])
    
    def get_feature_history(self, customer_id: Any, as_of: str, 
                           window_days: int = 7) -> List[Dict]:
        """Get feature history within a time window."""
        as_of_dt = self._parse_date(as_of)
        entries = self._features.get(customer_id, [])
        
        results = []
        for timestamp, features in entries:
            days_diff = (as_of_dt - timestamp).days
            if 0 <= days_diff <= window_days:
                results.append({
                    'timestamp': timestamp.isoformat(),
                    'features': features,
                })
        
        return results
```

### Complexity Analysis
- **Register**: O(log E) per record (bisect insert)
- **Get features**: O(log E) for binary search
- **Space**: O(E × F) where E = entries per entity, F = features per entry

### Follow-up Questions
1. How would you implement this for real-time serving? (Use Redis for online store)
2. How would you handle feature backfill? (Recompute features for historical dates)
3. How would you handle feature versioning? (Add feature version metadata)

---

## Challenge 7: Partition Pruning Logic

Implement a partition pruning optimizer for query planning.

### Problem Statement

Write a function `prune_partitions(query: str, partitions: list) -> list` that:
1. Parses a SQL query (simplified) to extract WHERE clause conditions
2. Matches conditions against partition boundaries
3. Returns only the partitions that could contain relevant data

### Example

```python
partitions = [
    {"name": "p20240101", "min_date": "2024-01-01", "max_date": "2024-01-01"},
    {"name": "p20240102", "min_date": "2024-01-02", "max_date": "2024-01-02"},
    {"name": "p20240103", "min_date": "2024-01-03", "max_date": "2024-01-03"},
]

query = "SELECT * FROM sales WHERE order_date >= '2024-01-02'"
pruned = prune_partitions(query, partitions)
# Returns: [partitions[1], partitions[2]] (p20240102, p20240103)
```

### Solution

```python
import re
from datetime import datetime, date
from typing import Dict, List, Optional, Tuple


def parse_where_conditions(query: str) -> List[Dict]:
    """
    Parse simplified SQL WHERE clause into structured conditions.
    Handles: column >, >=, <, <=, =, BETWEEN, IN
    """
    conditions = []
    
    # Extract WHERE clause
    where_match = re.search(
        r'WHERE\s+(.*?)(?:GROUP BY|ORDER BY|LIMIT|HAVING|$)', 
        query, re.IGNORECASE | re.DOTALL
    )
    
    if not where_match:
        return conditions
    
    where_clause = where_match.group(1).strip()
    
    # Parse BETWEEN conditions
    for match in re.finditer(
        r"(\w+)\s+BETWEEN\s+'([^']+)'\s+AND\s+'([^']+)'",
        where_clause, re.IGNORECASE
    ):
        conditions.append({
            'column': match.group(1),
            'op': 'BETWEEN',
            'value_low': match.group(2),
            'value_high': match.group(3),
        })
    
    # Remove BETWEEN clauses to avoid double matching
    where_clause = re.sub(
        r"\w+\s+BETWEEN\s+'[^']+'\s+AND\s+'[^']+'", 
        '', where_clause, flags=re.IGNORECASE
    )
    
    # Parse IN clauses
    for match in re.finditer(
        r"(\w+)\s+IN\s+\(([^)]+)\)",
        where_clause, re.IGNORECASE
    ):
        values = [
            v.strip().strip("'\"") 
            for v in match.group(2).split(',')
        ]
        conditions.append({
            'column': match.group(1),
            'op': 'IN',
            'values': values,
        })
    
    # Remove IN clauses
    where_clause = re.sub(
        r"\w+\s+IN\s+\([^)]+\)", '', where_clause, flags=re.IGNORECASE
    )
    
    # Parse simple comparisons
    for match in re.finditer(
        r"(\w+)\s*(>=|<=|!=|<>|=|>|<)\s*'([^']+)'",
        where_clause, re.IGNORECASE
    ):
        conditions.append({
            'column': match.group(1),
            'op': match.group(2),
            'value': match.group(3),
        })
    
    # Parse AND/OR (simplified — treat as AND list)
    # Full OR logic is complex; this handles basic AND conditions
    
    return conditions


def condition_matches_partition(
    condition: Dict, 
    partition_min: str, 
    partition_max: str
) -> bool:
    """Check if a partition could contain data matching the condition."""
    
    col = condition['column']
    op = condition['op']
    
    # For date comparisons
    try:
        cond_val = datetime.strptime(condition.get('value', ''), '%Y-%m-%d').date()
    except (ValueError, KeyError):
        # Try other formats or treat as string comparison
        return True  # Can't prune — assume matches
    
    p_min = datetime.strptime(partition_min, '%Y-%m-%d').date()
    p_max = datetime.strptime(partition_max, '%Y-%m-%d').date()
    
    if op == '=':
        return p_min <= cond_val <= p_max
    elif op == '>':
        return p_max > cond_val
    elif op == '>=':
        return p_max >= cond_val
    elif op == '<':
        return p_min < cond_val
    elif op == '<=':
        return p_min <= cond_val
    elif op == 'BETWEEN':
        low = datetime.strptime(condition['value_low'], '%Y-%m-%d').date()
        high = datetime.strptime(condition['value_high'], '%Y-%m-%d').date()
        return not (p_min > high or p_max < low)
    elif op == 'IN':
        values = condition.get('values', [])
        for v in values:
            try:
                v_date = datetime.strptime(v.strip("'\""), '%Y-%m-%d').date()
                if p_min <= v_date <= p_max:
                    return True
            except ValueError:
                return True  # Can't parse, assume match
        return False
    
    return True  # Unknown condition — assume match


def prune_partitions(query: str, partitions: List[Dict], 
                    partition_column: str = 'order_date') -> List[Dict]:
    """
    Prune partitions based on query WHERE conditions.
    
    Args:
        query: SQL query string
        partitions: List of partition metadata dicts with 'name', 
                   'min_date', 'max_date'
        partition_column: Name of the partition column
        
    Returns:
        List of partitions that could contain relevant data
    """
    conditions = parse_where_conditions(query)
    
    # Filter conditions relevant to the partition column
    relevant_conds = [
        c for c in conditions if c['column'].lower() == partition_column.lower()
    ]
    
    print(f"Found {len(relevant_conds)} relevant conditions on {partition_column}")
    
    if not relevant_conds:
        return partitions  # Can't prune — return all partitions
    
    # Prune partitions
    pruned = []
    for partition in partitions:
        matches_all = all(
            condition_matches_partition(
                cond, 
                partition['min_date'], 
                partition['max_date']
            )
            for cond in relevant_conds
        )
        
        if matches_all:
            pruned.append(partition)
    
    return pruned
```

### Complexity Analysis
- **Parsing**: O(P + terms) — regex-based parsing
- **Pruning**: O(C × N) where C = conditions, N = partitions
- **Space**: O(1) additional

### Follow-up Questions
1. How would you handle OR conditions? (Union of individual prunings)
2. How would you handle subqueries? (Recursive parsing)
3. How would you optimize for 10,000+ partitions? (Use interval tree)

---

## Challenge 8: Streaming Word Count with Windowing

Implement a streaming word count with event-time windowing.

### Problem Statement

Write a function `streaming_word_count(events: list[dict]) -> dict` that:
1. Takes list of events with `word`, `timestamp`, `event_time`
2. Uses fixed 5-minute windows based on event_time
3. Returns windowed word counts
4. Handles late events (events after window close)

### Example

```python
events = [
    {"word": "hello", "event_time": "2024-01-01 10:00:00", "arrival_time": "10:00:01"},
    {"word": "world", "event_time": "2024-01-01 10:01:00", "arrival_time": "10:01:01"},
    {"word": "hello", "event_time": "2024-01-01 10:03:00", "arrival_time": "10:03:01"},
    {"word": "hello", "event_time": "2024-01-01 09:58:00", "arrival_time": "10:05:00"},  # Late
    {"word": "data", "event_time": "2024-01-01 10:07:00", "arrival_time": "10:07:01"},
]

result = streaming_word_count(events, window_size_minutes=5, allowed_lateness_minutes=10)
```

### Solution

```python
from datetime import datetime, timedelta
from collections import defaultdict
from typing import Dict, List, Tuple


class StreamingWordCount:
    """
    Streaming word count with event-time windowing.
    Simulates the Dataflow Beam model.
    """
    
    def __init__(self, window_size_minutes: int = 5, 
                 allowed_lateness_minutes: int = 10):
        self.window_size = timedelta(minutes=window_size_minutes)
        self.allowed_lateness = timedelta(minutes=allowed_lateness_minutes)
        
        # State: {window_key: {word: count}}
        self._windows: Dict[str, Dict[str, int]] = defaultdict(
            lambda: defaultdict(int)
        )
        self._closed_windows: Dict[str, Dict[str, int]] = defaultdict(
            lambda: defaultdict(int)
        )
        self._late_events: List[Dict] = []
        
        # Track watermark (simulated)
        self._watermark: Optional[datetime] = None
    
    def _get_window_start(self, event_time: datetime) -> str:
        """Calculate window start for a given event time."""
        # Align to nearest lower window boundary
        minutes_since_midnight = event_time.hour * 60 + event_time.minute
        window_minutes = self.window_size.total_seconds() / 60
        
        aligned_minutes = (minutes_since_midnight // window_minutes) * window_minutes
        window_start = event_time.replace(
            hour=int(aligned_minutes // 60),
            minute=int(aligned_minutes % 60),
            second=0, microsecond=0
        )
        return window_start.strftime('%Y-%m-%d %H:%M:%S')
    
    def _get_window_end(self, window_start: str) -> str:
        """Calculate window end."""
        start_dt = datetime.strptime(window_start, '%Y-%m-%d %H:%M:%S')
        end_dt = start_dt + self.window_size
        return end_dt.strftime('%Y-%m-%d %H:%M:%S')
    
    def process_event(self, event: Dict):
        """Process a single event."""
        event_time = datetime.strptime(event['event_time'], '%Y-%m-%d %H:%M:%S')
        arrival_time = datetime.strptime(
            event['arrival_time'], '%H:%M:%S'
        ).time()
        
        # Update watermark (simulated: latest arrival seen)
        current_arrival = datetime.combine(datetime.today(), arrival_time)
        if self._watermark is None:
            self._watermark = current_arrival - self.allowed_lateness
        else:
            # Watermark advances but never goes backward
            self._watermark = max(self._watermark, current_arrival - self.allowed_lateness)
        
        window_start = self._get_window_start(event_time)
        window_end_str = self._get_window_end(window_start)
        window_end = datetime.strptime(window_end_str, '%Y-%m-%d %H:%M:%S')
        
        # Check if event is late (watermark has passed window end)
        if self._watermark and window_end <= self._watermark:
            # Check allowed lateness
            time_since_window = current_arrival - window_end
            if time_since_window <= self.allowed_lateness:
                # Late but within allowed lateness → update
                self._windows[window_start][event['word']] += 1
                self._late_events.append({
                    **event, 'reason': 'late_within_lateness'
                })
            else:
                # Too late — late data (would use side output in Dataflow)
                self._late_events.append({
                    **event, 'reason': 'late_beyond_lateness'
                })
        else:
            # Normal on-time event
            self._windows[window_start][event['word']] += 1
    
    def close_window(self, window_start: str) -> Dict:
        """Close a window and return final counts."""
        if window_start in self._windows:
            counts = dict(self._windows.pop(window_start))
            self._closed_windows[window_start] = counts
            return counts
        return {}
    
    def process_batch(self, events: List[Dict]) -> Dict:
        """Process a batch of events and return all windowed results."""
        for event in events:
            self.process_event(event)
        
        # Return current state
        result = {}
        for window_start in sorted(self._windows.keys()):
            window_end = self._get_window_end(window_start)
            key = f"{window_start} / {window_end}"
            result[key] = dict(self._windows[window_start])
        
        return result
    
    def get_late_events(self) -> List[Dict]:
        """Return events that arrived late."""
        return self._late_events


# Simpler function-based version
def streaming_word_count(
    events: List[Dict], 
    window_size_minutes: int = 5,
    allowed_lateness_minutes: int = 10
) -> Dict:
    """
    Simplified streaming word count with windowing.
    
    Returns dict of {window: {word: count}}.
    """
    counter = StreamingWordCount(window_size_minutes, allowed_lateness_minutes)
    return counter.process_batch(events)
```

### Complexity Analysis
- **Time**: O(E) per event
- **Space**: O(W × D) where W = active windows, D = distinct words

### Follow-up Questions
1. How would you handle state persistence across restarts? (Checkpoint window state)
2. How would you implement session windows? (Merge adjacent windows based on gap)
3. How would you handle 1M+ distinct keys? (Use combiners, external storage)

---

## Challenge 9: Anomaly Detection (Z-Score)

Implement streaming anomaly detection using z-score.

### Problem Statement

Write a class `ZScoreAnomalyDetector` that:
1. Maintains a running mean and standard deviation
2. Computes z-score for each new value: `z = (x - μ) / σ`
3. Flags values with |z| > threshold as anomalies
4. Updates statistics incrementally (Welford's algorithm)
5. Supports both batch and streaming modes

### Example

```python
detector = ZScoreAnomalyDetector(threshold=3.0)

values = [10, 12, 11, 13, 10, 12, 11, 50, 10, 12]  # 50 is anomaly

results = []
for v in values:
    result = detector.detect(v)
    results.append(result)
    detector.update(v)

# results:
# [{'value': 10, 'z_score': None, 'is_anomaly': False, 'reason': 'initializing'},
#  {'value': 12, 'z_score': None, 'is_anomaly': False, 'reason': 'initializing'},
#  ...
#  {'value': 50, 'z_score': 5.2, 'is_anomaly': True, 'reason': 'z_score=5.2 > 3.0'},
#  {'value': 10, 'z_score': 0.1, 'is_anomaly': False}]
```

### Solution

```python
import math
from typing import Dict, List, Optional, Union


class ZScoreAnomalyDetector:
    """
    Incremental z-score anomaly detector using Welford's online algorithm.
    
    Welford's algorithm computes mean and variance incrementally without
    storing all values, making it suitable for streaming data.
    """
    
    def __init__(self, threshold: float = 3.0, min_samples: int = 10):
        """
        Args:
            threshold: Z-score threshold for anomaly flagging
            min_samples: Minimum samples before computing z-score
        """
        self.threshold = threshold
        self.min_samples = min_samples
        
        # Welford's algorithm state
        self.count = 0
        self.mean = 0.0
        self.M2 = 0.0  # Sum of squares of differences from current mean
    
    def update(self, value: float):
        """
        Update running statistics using Welford's algorithm.
        
        M_{k} = M_{k-1} + (x_k - μ_{k-1}) * (x_k - μ_k)
        """
        self.count += 1
        
        # Welford's update
        delta = value - self.mean
        self.mean += delta / self.count
        delta2 = value - self.mean
        self.M2 += delta * delta2
    
    @property
    def variance(self) -> Optional[float]:
        """Population variance (use sample variance for unbiased)."""
        if self.count < 2:
            return None
        return self.M2 / self.count
    
    @property
    def sample_variance(self) -> Optional[float]:
        """Unbiased sample variance."""
        if self.count < 2:
            return None
        return self.M2 / (self.count - 1)
    
    @property
    def std(self) -> Optional[float]:
        """Standard deviation."""
        var = self.variance
        if var is None:
            return None
        return math.sqrt(var)
    
    def z_score(self, value: float) -> Optional[float]:
        """Compute z-score for a value."""
        s = self.std
        if s is None or s == 0:
            return None
        return (value - self.mean) / s
    
    def detect(self, value: float) -> Dict:
        """
        Detect if a value is anomalous.
        
        Returns dict with: value, z_score, is_anomaly, reason
        and updates statistics after detection.
        """
        z = self.z_score(value) if self.count >= self.min_samples else None
        
        result = {
            'value': value,
            'z_score': round(z, 4) if z is not None else None,
            'is_anomaly': False,
        }
        
        if z is None:
            result['reason'] = f'initializing ({self.count}/{self.min_samples})'
            result['is_anomaly'] = False
        elif abs(z) > self.threshold:
            result['is_anomaly'] = True
            result['reason'] = f'z_score={z:.2f} > {self.threshold}'
        else:
            result['reason'] = 'normal'
        
        # Update statistics after detection
        self.update(value)
        
        return result
    
    def detect_batch(self, values: List[float]) -> List[Dict]:
        """Detect anomalies in batch mode (updates after each detection)."""
        return [self.detect(v) for v in values]


# IQR-based detector (alternative, robust to outliers)
class IQROutlierDetector:
    """
    Interquartile range (IQR) based outlier detector.
    Maintains a sliding window of values for robust detection.
    """
    
    def __init__(self, window_size: int = 100, multiplier: float = 1.5):
        self.window_size = window_size
        self.multiplier = multiplier
        self.values = []
    
    def detect(self, value: float) -> Dict:
        """Detect outlier using IQR method."""
        self.values.append(value)
        if len(self.values) > self.window_size:
            self.values.pop(0)
        
        if len(self.values) < 10:
            return {
                'value': value,
                'is_outlier': False,
                'reason': 'initializing',
            }
        
        # Compute quartiles
        sorted_vals = sorted(self.values)
        n = len(sorted_vals)
        q1 = sorted_vals[n // 4]
        q3 = sorted_vals[3 * n // 4]
        iqr = q3 - q1
        
        lower_bound = q1 - self.multiplier * iqr
        upper_bound = q3 + self.multiplier * iqr
        
        is_outlier = value < lower_bound or value > upper_bound
        
        return {
            'value': value,
            'is_outlier': is_outlier,
            'bounds': {'lower': lower_bound, 'upper': upper_bound},
            'q1': q1,
            'q3': q3,
            'iqr': iqr,
            'reason': 'outlier' if is_outlier else 'normal',
        }
```

### Complexity Analysis
- **Welford's update**: O(1) per value
- **IQR**: O(K log K) for sorting window (use deque for O(1) push/pop, but sorting remains O(K log K))
- **Space**: O(1) for Welford, O(W) for IQR sliding window

### Follow-up Questions
1. How would you handle seasonal data (e.g., higher traffic on weekends)? (Use seasonal decomposition)
2. How would you implement multi-dimensional anomaly detection? (Mahalanobis distance)
3. How would you handle concept drift in the threshold? (Adaptive threshold)

---

## Challenge 10: Simple Columnar Data Reader

Implement a simple columnar data reader for Parquet-like format.

### Problem Statement

Write a class `ColumnarReader` that:
1. Reads a file and exposes data by column (not row)
2. Supports projection (select only some columns)
3. Supports filtering (row selection)
4. Supports compression (run-length encoding for consecutive identical values)

### Example

```python
# File content (simulated):
# CustomerID,Name,City
# 1,Alice,NYC
# 2,Bob,LA
# 3,Carol,NYC
# 3,Carol,NYC  (duplicate)

reader = ColumnarReader('data.csv')
reader.load()

# Columnar access
print(reader.get_column('Name'))
# ['Alice', 'Bob', 'Carol', 'Carol']

# Projection
result = reader.select_columns(['CustomerID', 'City'])
# [{'CustomerID': '1', 'City': 'NYC'}, ...]

# Filtering
result = reader.filter(lambda row: row['City'] == 'NYC')
# [{'CustomerID': '1', 'Name': 'Alice', 'City': 'NYC'}, 
#  {'CustomerID': '3', 'Name': 'Carol', 'City': 'NYC'},
#  {'CustomerID': '3', 'Name': 'Carol', 'City': 'NYC'}]

# With RLE compression
print(reader.get_column_rle('City'))
# [('NYC', 1), ('LA', 1), ('NYC', 2)]
```

### Solution

```python
import csv
from typing import Any, Callable, Dict, List, Optional, Tuple
from collections import defaultdict


class ColumnarReader:
    """
    Simple columnar data reader.
    Stores data as columns (not rows) for efficient projection.
    """
    
    def __init__(self, filepath: str, delimiter: str = ','):
        self.filepath = filepath
        self.delimiter = delimiter
        self.columns: Dict[str, List] = {}
        self.column_order: List[str] = []
        self.num_rows = 0
    
    def load(self):
        """Load file into columnar storage."""
        self.columns = {}
        self.column_order = []
        self.num_rows = 0
        
        with open(self.filepath, 'r', newline='') as f:
            reader = csv.reader(f, delimiter=self.delimiter)
            
            # Read header
            headers = next(reader)
            self.column_order = headers
            self.columns = {h: [] for h in headers}
            
            # Read data column by column
            for row in reader:
                for header, value in zip(headers, row):
                    self.columns[header].append(value)
                self.num_rows += 1
    
    def get_column(self, column_name: str) -> List:
        """Get all values for a column."""
        if column_name not in self.columns:
            raise KeyError(f"Column '{column_name}' not found. "
                          f"Available: {list(self.columns.keys())}")
        return list(self.columns[column_name])
    
    def select_columns(self, column_names: List[str]) -> List[Dict]:
        """Select specific columns and return as list of dicts."""
        for col in column_names:
            if col not in self.columns:
                raise KeyError(f"Column '{col}' not found")
        
        result = []
        for i in range(self.num_rows):
            row = {col: self.columns[col][i] for col in column_names}
            result.append(row)
        return result
    
    def filter(self, predicate: Callable[[Dict], bool]) -> List[Dict]:
        """Filter rows by predicate function."""
        result = []
        for i in range(self.num_rows):
            row = {col: self.columns[col][i] for col in self.column_order}
            if predicate(row):
                result.append(row)
        return result
    
    def get_column_rle(self, column_name: str) -> List[Tuple[Any, int]]:
        """
        Run-length encoded column representation.
        Returns [(value, count), ...] for consecutive identical values.
        """
        values = self.get_column(column_name)
        if not values:
            return []
        
        rle = []
        current_val = values[0]
        current_count = 1
        
        for val in values[1:]:
            if val == current_val:
                current_count += 1
            else:
                rle.append((current_val, current_count))
                current_val = val
                current_count = 1
        
        rle.append((current_val, current_count))
        return rle
    
    def get_statistics(self, column_name: str) -> Dict:
        """Compute basic statistics for a numeric column."""
        values = self.get_column(column_name)
        
        # Try to convert to numeric
        numeric_values = []
        for v in values:
            try:
                numeric_values.append(float(v))
            except (ValueError, TypeError):
                pass
        
        if not numeric_values:
            return {
                'type': 'non_numeric',
                'null_count': sum(1 for v in values if v is None or v == ''),
                'distinct_count': len(set(values)),
            }
        
        sorted_vals = sorted(numeric_values)
        n = len(sorted_vals)
        
        return {
            'type': 'numeric',
            'count': n,
            'min': sorted_vals[0],
            'max': sorted_vals[-1],
            'mean': sum(sorted_vals) / n,
            'median': sorted_vals[n // 2],
            'std': (sum((v - sum(sorted_vals)/n)**2 for v in sorted_vals) / n) ** 0.5,
            'null_count': sum(1 for v in values if v is None or v == ''),
            'distinct_count': len(set(values)),
        }
    
    def project(self, column_names: List[str]) -> 'ColumnarReader':
        """
        Create a new columnar reader with projected columns (lazy).
        Returns a new reader sharing the underlying data.
        """
        new_reader = ColumnarReader.__new__(ColumnarReader)
        new_reader.filepath = self.filepath
        new_reader.columns = {col: self.columns[col] for col in column_names}
        new_reader.column_order = column_names
        new_reader.num_rows = self.num_rows
        return new_reader
    
    def to_dicts(self) -> List[Dict]:
        """Convert columnar storage back to list of dicts."""
        result = []
        for i in range(self.num_rows):
            row = {col: self.columns[col][i] for col in self.column_order}
            result.append(row)
        return result


# In-memory columnar store (for when you already have data)
class InMemoryColumnarStore:
    """In-memory columnar data store with efficient compression."""
    
    def __init__(self):
        self.tables: Dict[str, 'ColumnarTable'] = {}
    
    def create_table(self, name: str, data: List[Dict]):
        """Create a table from list of dicts."""
        self.tables[name] = ColumnarTable.from_dicts(data)
    
    def query(self, table_name: str, columns: Optional[List[str]] = None,
              where: Optional[Callable] = None) -> List[Dict]:
        """Simple columnar query engine."""
        table = self.tables.get(table_name)
        if not table:
            raise KeyError(f"Table '{table_name}' not found")
        return table.query(columns=columns, where=where)


class ColumnarTable:
    """Columnar table storage class."""
    
    def __init__(self, columns: Dict[str, List]):
        self.columns = columns
        self.column_names = list(columns.keys())
        self.num_rows = len(next(iter(columns.values())))
    
    @classmethod
    def from_dicts(cls, data: List[Dict]) -> 'ColumnarTable':
        columns = defaultdict(list)
        for row in data:
            for k, v in row.items():
                columns[k].append(v)
        return cls(dict(columns))
    
    def query(self, columns: Optional[List[str]] = None,
              where: Optional[Callable] = None) -> List[Dict]:
        """Execute a simple query with projection and filter."""
        col_names = columns or self.column_names
        
        # Verify columns exist
        for col in col_names:
            if col not in self.columns:
                raise KeyError(f"Column '{col}' not found")
        
        # Build index mask for filter
        if where:
            indices = []
            for i in range(self.num_rows):
                row = {c: self.columns[c][i] for c in self.column_names}
                if where(row):
                    indices.append(i)
        else:
            indices = range(self.num_rows)
        
        # Project and collect
        result = []
        for i in indices:
            row = {c: self.columns[c][i] for c in col_names}
            result.append(row)
        
        return result
```

### Complexity Analysis
- **Load**: O(R × C) — reads all rows and columns
- **Get column**: O(1) (list reference)
- **Filter**: O(R × C) — scans all rows
- **Project**: O(R × P) where P = projected columns
- **RLE**: O(R)
- **Space**: O(R × C) — columnar storage is same as row storage, but more efficient for compression

### Follow-up Questions
1. How would you implement dictionary encoding? (Map repeated strings to integers)
2. How would you implement lazy loading for large files? (Memory-map the file, load on demand)
3. How would you implement predicate pushdown? (Apply filter during column read, not after)
