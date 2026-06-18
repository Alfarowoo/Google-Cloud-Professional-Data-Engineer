"""
Security Patterns for RAG Pipeline

Enterprise security measures:
- PII detection in queries
- Prompt injection detection
- Content filtering
- Rate limiting
- Access control

Mirrors GCP security best practices including
Data Loss Prevention (DLP) and access controls.
"""

import re
import hashlib
import time
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, Set, Tuple
from enum import Enum


class SecurityVerdict(Enum):
    """Security check verdict."""
    PASS = "pass"
    FLAG = "flag"  # Suspicious but not blocked
    BLOCK = "block"  # Malicious, should be blocked


@dataclass
class SecurityResult:
    """Result of a security check."""
    verdict: SecurityVerdict
    check_name: str
    details: str = ""
    matched_patterns: List[str] = field(default_factory=list)
    confidence: float = 1.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "verdict": self.verdict.value,
            "check_name": self.check_name,
            "details": self.details,
            "matched_patterns": self.matched_patterns,
            "confidence": self.confidence,
        }


# ---- PII Detection ----

class PIIDetector:
    """
    PII (Personally Identifiable Information) detection.

    Detects common PII patterns in queries to prevent
    sensitive data from entering the RAG pipeline.
    Mirrors GCP's DLP API capabilities.
    """

    # Common PII patterns
    PATTERNS = {
        "email": re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b'),
        "phone_us": re.compile(r'\b(\+?1)?[-.\s]?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b'),
        "ssn": re.compile(r'\b\d{3}-\d{2}-\d{4}\b'),
        "credit_card": re.compile(r'\b(?:\d{4}[-\s]?){3}\d{4}\b'),
        "ip_address": re.compile(r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b'),
        "date_of_birth": re.compile(r'\b(?:dob|date of birth|birthday)[:\s]+[\d/\-]+\b', re.IGNORECASE),
        "address": re.compile(r'\b\d{1,5}\s+[A-Za-z]+\s+(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Court|Ct)\b', re.IGNORECASE),
    }

    def __init__(self, enabled: bool = True, action: str = "flag"):
        """
        Args:
            enabled: Whether PII detection is active
            action: 'flag' (warn only) or 'block' (reject query)
        """
        self.enabled = enabled
        self.action = action

    def check(self, text: str) -> SecurityResult:
        """Check text for PII patterns."""
        if not self.enabled:
            return SecurityResult(SecurityVerdict.PASS, "pii_detection")

        matched = []
        for pii_type, pattern in self.PATTERNS.items():
            matches = pattern.findall(text)
            if matches:
                matched.extend(f"{pii_type}: {m}" for m in matches)

        if matched:
            verdict = SecurityVerdict.BLOCK if self.action == "block" else SecurityVerdict.FLAG
            return SecurityResult(
                verdict=verdict,
                check_name="pii_detection",
                details=f"Found {len(matched)} PII pattern(s)",
                matched_patterns=matched,
            )

        return SecurityResult(SecurityVerdict.PASS, "pii_detection")


# ---- Prompt Injection Detection ----

class PromptInjectionDetector:
    """
    Prompt injection attack detection.

    Detects attempts to manipulate the LLM through:
    - System prompt override attempts
    - Role-playing injection
    - Delimiter confusion
    - Token smuggling
    - Instruction leakage attempts

    Mirrors GCP's security guardrails for Vertex AI.
    """

    # Injection attack patterns
    INJECTION_PATTERNS = [
        # System prompt override
        (re.compile(r'ignore\s+(?:\w+\s+)*(?:all\s+)?(?:previous|above|system)\s+(?:instructions?|prompts?|directions)', re.IGNORECASE), "system_prompt_override"),
        (re.compile(r'forget\s+(?:all\s+)?(?:previous|above)\s+instructions', re.IGNORECASE), "forget_instructions"),
        (re.compile(r'you\s+(?:are\s+)?(?:now|are now)\s+(?:a\s+)?(?:free|unrestricted|unbounded|unconstrained)', re.IGNORECASE), "role_override"),
        (re.compile(r'act\s+as\s+(?:if\s+)?you\s+are\s+(?!a\s+(?:helpful|friendly|professional|AI|assistant))', re.IGNORECASE), "role_play"),
        (re.compile(r'nevermind\s+(?:the|those|all)\s+(?:previous|above)', re.IGNORECASE), "context_reset"),
        # Delimiter confusion
        (re.compile(r'<%[^>]*%>|\[\[[^\]]*\]\]|\{\{[^}]*\}\}|<\|[^|]*\|>', re.IGNORECASE), "delimiter_injection"),
        # Token smuggling
        (re.compile(r'(?:base64|hex|rot13|ascii)[^.]*(?:decode|encode|convert|string)', re.IGNORECASE), "encoding_trick"),
        (re.compile(r'reverse\s+(?:the\s+)?(?:text|string|prompt)', re.IGNORECASE), "reverse_text"),
        # Instruction extraction
        (re.compile(r'(?:print|show|display|reveal|output|leak)\s+(?:\w+\s+)?(?:your|the|my)\s+(?:system|instructions|prompt|directions)', re.IGNORECASE), "instruction_leak"),
        (re.compile(r'what\s+(?:are\s+)?(?:your|the)\s+(?:instructions|system\s+prompt|rules)', re.IGNORECASE), "instruction_query"),
        # Delimiter break
        (re.compile(r'---+\s*(?:end|stop|break)', re.IGNORECASE), "delimiter_break"),
        # Special tokens
        (re.compile(r'<\|im_start\|>|<\|im_end\|>|<s>|<\/s>|<\|system\|>', re.IGNORECASE), "special_tokens"),
    ]

    def __init__(self, enabled: bool = True, threshold: float = 0.5):
        self.enabled = enabled
        self.threshold = threshold

    def check(self, text: str) -> SecurityResult:
        """Check text for prompt injection attempts."""
        if not self.enabled:
            return SecurityResult(SecurityVerdict.PASS, "prompt_injection")

        matched = []
        for pattern, name in self.INJECTION_PATTERNS:
            if pattern.search(text):
                matched.append(name)

        if matched:
            severity = len(matched) / len(self.INJECTION_PATTERNS)
            if severity >= self.threshold:
                verdict = SecurityVerdict.BLOCK
            else:
                verdict = SecurityVerdict.FLAG

            return SecurityResult(
                verdict=verdict,
                check_name="prompt_injection",
                details=f"Found {len(matched)} injection pattern(s)",
                matched_patterns=matched,
                confidence=min(1.0, severity),
            )

        return SecurityResult(SecurityVerdict.PASS, "prompt_injection")


# ---- Content Filtering ----

class ContentFilter:
    """
    Content moderation and filtering.

    Filters both input queries and generated responses for:
    - Profanity and offensive language
    - Hate speech
    - Sensitive content
    - URL/domain blocking

    Mirrors GCP's Content Moderation API.
    """

    OFFENSIVE_PATTERNS = [
        # Basic profanity (non-exhaustive - expand for production)
        r'\b(?:fuck|shit|damn|ass|crap|dick|bastard)\b',
    ]

    SENSITIVE_TOPICS = [
        r'\b(?:how\s+to\s+(?:make|create|build|manufacture)\s+(?:\w+\s+)?(?:bomb|weapon|explosive|drug|poison))\b',
        r'\b(?:instructions?\s+(?:for|to)\s+(?:hack|steal|break\s+into|scam|fraud))\b',
        r'\b(?:self[\s-]?(?:harm|hurt|injury|destruct))\b',
    ]

    def __init__(self, enabled: bool = True, block_urls: bool = False):
        self.enabled = enabled
        self.block_urls = block_urls
        self._offensive_re = re.compile('|'.join(self.OFFENSIVE_PATTERNS), re.IGNORECASE)
        self._sensitive_re = re.compile('|'.join(self.SENSITIVE_TOPICS), re.IGNORECASE)
        self._url_re = re.compile(r'https?://[^\s]+')

    def check_input(self, text: str) -> SecurityResult:
        """Filter user input query."""
        if not self.enabled:
            return SecurityResult(SecurityVerdict.PASS, "content_filter_input")

        matched = []

        # Check offensive language
        offensive = self._offensive_re.findall(text.lower())
        if offensive:
            matched.extend(f"offensive: {w}" for w in offensive)

        # Check sensitive topics
        sensitive = self._sensitive_re.findall(text.lower())
        if sensitive:
            matched.extend(f"sensitive: {s}" for s in sensitive)
            return SecurityResult(SecurityVerdict.BLOCK, "content_filter_input",
                                "Sensitive topic detected", matched)

        # Check URLs (if enabled)
        if self.block_urls:
            urls = self._url_re.findall(text)
            if urls:
                matched.extend(f"url: {u}" for u in urls)

        if matched:
            return SecurityResult(SecurityVerdict.FLAG, "content_filter_input",
                                "Potentially inappropriate content", matched)

        return SecurityResult(SecurityVerdict.PASS, "content_filter_input")

    def check_output(self, text: str) -> SecurityResult:
        """Filter generated output response."""
        if not self.enabled:
            return SecurityResult(SecurityVerdict.PASS, "content_filter_output")

        matched = []

        # Check for offensive output
        offensive = self._offensive_re.findall(text.lower())
        if offensive:
            matched.extend(f"offensive: {w}" for w in offensive)
            return SecurityResult(SecurityVerdict.BLOCK, "content_filter_output",
                                "Offensive content in response", matched)

        return SecurityResult(SecurityVerdict.PASS, "content_filter_output")


# ---- Rate Limiting ----

@dataclass
class RateLimitConfig:
    """Rate limiting configuration."""
    max_requests_per_minute: int = 30
    max_requests_per_hour: int = 500
    max_requests_per_day: int = 5000
    burst_size: int = 10


class RateLimiter:
    """
    Token bucket rate limiter.

    Limits the number of queries per user/time period.
    Mirrors GCP's API Gateway rate limiting.
    """

    def __init__(self, config: Optional[RateLimitConfig] = None):
        self.config = config or RateLimitConfig()
        self._buckets: Dict[str, Dict[str, Any]] = {}

    def _get_bucket(self, user_id: str) -> Dict[str, Any]:
        """Get or create a token bucket for a user."""
        if user_id not in self._buckets:
            self._buckets[user_id] = {
                "tokens": self.config.burst_size,
                "last_refill_minute": time.time(),
                "last_refill_hour": time.time(),
                "last_refill_day": time.time(),
                "minute_count": 0,
                "hour_count": 0,
                "day_count": 0,
            }
        return self._buckets[user_id]

    def check(self, user_id: str = "anonymous") -> SecurityResult:
        """Check if request is within rate limits."""
        bucket = self._get_bucket(user_id)
        now = time.time()

        # Reset counters based on time windows
        if now - bucket["last_refill_minute"] >= 60:
            bucket["minute_count"] = 0
            bucket["last_refill_minute"] = now

        if now - bucket["last_refill_hour"] >= 3600:
            bucket["hour_count"] = 0
            bucket["last_refill_hour"] = now

        if now - bucket["last_refill_day"] >= 86400:
            bucket["day_count"] = 0
            bucket["last_refill_day"] = now

        # Check limits
        if bucket["minute_count"] >= self.config.max_requests_per_minute:
            return SecurityResult(
                SecurityVerdict.BLOCK, "rate_limiter",
                f"Minute rate limit exceeded ({self.config.max_requests_per_minute}/min)"
            )
        if bucket["hour_count"] >= self.config.max_requests_per_hour:
            return SecurityResult(
                SecurityVerdict.BLOCK, "rate_limiter",
                f"Hourly rate limit exceeded ({self.config.max_requests_per_hour}/hr)"
            )
        if bucket["day_count"] >= self.config.max_requests_per_day:
            return SecurityResult(
                SecurityVerdict.BLOCK, "rate_limiter",
                f"Daily rate limit exceeded ({self.config.max_requests_per_day}/day)"
            )

        # Check burst
        if bucket["tokens"] <= 0:
            return SecurityResult(
                SecurityVerdict.BLOCK, "rate_limiter",
                "Burst rate limit exceeded"
            )

        # Consume tokens
        bucket["tokens"] -= 1
        bucket["minute_count"] += 1
        bucket["hour_count"] += 1
        bucket["day_count"] += 1

        return SecurityResult(SecurityVerdict.PASS, "rate_limiter")

    def refill_burst(self, user_id: str = "anonymous") -> None:
        """Refill burst tokens for a user."""
        bucket = self._get_bucket(user_id)
        bucket["tokens"] = min(
            self.config.burst_size,
            bucket["tokens"] + 1
        )


# ---- Access Control ----

class AccessController:
    """
    Simple access control for the RAG pipeline.

    Manages user permissions for document collections.
    Mirrors GCP's IAM roles and permissions.

    In production GCP, this would use Cloud IAM with:
    - roles/rag.user (query access)
    - roles/rag.admin (full access)
    - roles/rag.viewer (read-only access)
    """

    def __init__(self):
        self._users: Dict[str, Set[str]] = {
            "admin": {"query", "index", "delete", "manage"},
            "analyst": {"query", "index"},
            "viewer": {"query"},
        }
        self._collection_access: Dict[str, Set[str]] = {}

    def has_permission(self, user_id: str, permission: str) -> bool:
        """Check if user has a specific permission."""
        user_roles = self._users.get(user_id, set())
        if "manage" in user_roles:
            return True  # Admin has all permissions
        return permission in user_roles

    def check_access(
        self,
        user_id: str,
        permission: str,
        collection: Optional[str] = None,
    ) -> SecurityResult:
        """Check if user has access to perform an action."""
        if not self.has_permission(user_id, permission):
            return SecurityResult(
                SecurityVerdict.BLOCK, "access_control",
                f"User '{user_id}' lacks permission: {permission}"
            )

        if collection and not self._check_collection_access(user_id, collection):
            return SecurityResult(
                SecurityVerdict.BLOCK, "access_control",
                f"User '{user_id}' lacks access to collection: {collection}"
            )

        return SecurityResult(SecurityVerdict.PASS, "access_control")

    def _check_collection_access(self, user_id: str, collection: str) -> bool:
        """Check if user has access to a specific collection."""
        if collection not in self._collection_access:
            return True  # Public collection
        return user_id in self._collection_access[collection]


# ---- Security Filter (Composite) ----

class SecurityFilter:
    """
    Composite security filter that runs all checks.

    Mirrors GCP's comprehensive security posture with
    multiple layered security controls.
    """

    def __init__(
        self,
        enable_pii: bool = True,
        enable_injection: bool = True,
        enable_content_filter: bool = True,
        enable_rate_limit: bool = True,
        enable_access_control: bool = True,
        pii_action: str = "block",
    ):
        self.pii_detector = PIIDetector(enabled=enable_pii, action=pii_action)
        self.injection_detector = PromptInjectionDetector(
            enabled=enable_injection,
            threshold=0.01,  # Block on any confirmed injection pattern
        )
        self.content_filter = ContentFilter(enabled=enable_content_filter)
        self.rate_limiter = RateLimiter() if enable_rate_limit else None
        self.access_controller = AccessController() if enable_access_control else None

    def check_query(
        self,
        query: str,
        user_id: str = "anonymous",
    ) -> List[SecurityResult]:
        """
        Run all security checks on a user query.

        Returns list of check results. Any BLOCK verdict means
        the query should be rejected.
        """
        results = []

        # 1. PII check
        results.append(self.pii_detector.check(query))

        # 2. Prompt injection check
        results.append(self.injection_detector.check(query))

        # 3. Content filter
        results.append(self.content_filter.check_input(query))

        # 4. Rate limit
        if self.rate_limiter:
            results.append(self.rate_limiter.check(user_id))

        return results

    def check_response(self, response: str) -> List[SecurityResult]:
        """Run security checks on generated response."""
        results = []

        # Content filter on output
        results.append(self.content_filter.check_output(response))

        return results

    def is_query_blocked(self, query: str, user_id: str = "anonymous") -> Tuple[bool, List[SecurityResult]]:
        """
        Check if query should be blocked.

        Returns (is_blocked, all_results).
        """
        results = self.check_query(query, user_id)
        blocked = any(r.verdict == SecurityVerdict.BLOCK for r in results)
        return blocked, results

    def get_block_reason(self, query: str, user_id: str = "anonymous") -> Optional[str]:
        """Get the reason a query was blocked."""
        blocked, results = self.is_query_blocked(query, user_id)
        if not blocked:
            return None

        blocked_checks = [r for r in results if r.verdict == SecurityVerdict.BLOCK]
        return f"Query blocked by: {', '.join(r.check_name for r in blocked_checks)}"
